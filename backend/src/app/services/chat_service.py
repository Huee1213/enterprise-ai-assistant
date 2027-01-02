"""Chat QA enhancement service: metadata, runtime overrides, variants, forks, feedback, eval export, context inspection, followups, and personal memory CRUD."""

from __future__ import annotations

import asyncio
import json
import re
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import Request
from langchain_core.messages import HumanMessage, SystemMessage
from sqlalchemy import asc, delete, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.llm_factory import build_chat_model
from app.core.exceptions import BadRequestError, NotFoundError
from app.models.audit import LlmUsageLog
from app.models.chat import (
    Artifact,
    ArtifactVersion,
    Conversation,
    ConversationFolder,
    ConversationSummary,
    MemoryFact,
    Message,
)
from app.models.knowledge import KnowledgeBase
from app.models.platform import AgentProfile, EvalDataset, PromptTemplate
from app.services import (
    attachment_service,
    audit_service,
    config_service,
    folder_service,
    memory_service,
    usage_quota_service,
    workspace_service,
)

FEEDBACK_REASONS: list[dict[str, str]] = [
    {"key": "inaccurate", "label": "事实不准确"},
    {"key": "citation_mismatch", "label": "引用不匹配"},
    {"key": "incomplete", "label": "回答不完整"},
    {"key": "format_error", "label": "格式不符合要求"},
    {"key": "hallucination", "label": "存在幻觉"},
    {"key": "other", "label": "其他"},
]

ARTIFACT_AI_ACTIONS: list[dict[str, str]] = [
    {"key": "polish", "label": "润色表达", "description": "优化语言流畅度与专业性，保留原意"},
    {"key": "expand", "label": "扩写细节", "description": "补充论证要点、执行细节与示例"},
    {"key": "shorten", "label": "精简要点", "description": "压缩冗余描述，提炼核心结论"},
    {"key": "formal", "label": "正式公文风", "description": "改写为严谨规范的企业公文语气"},
    {"key": "fix_grammar", "label": "纠错校对", "description": "修正错别字、标点与语病"},
    {"key": "summarize_table", "label": "提炼行动项表格", "description": "将要点整理为结构化 Markdown 表格"},
    {"key": "custom", "label": "自定义指令", "description": "按你的具体要求改写当前内容"},
]


def _has_live_llm(cfg: dict[str, Any]) -> bool:
    return bool(str(cfg.get("llm_api_key") or "").strip()) or (
        str(cfg.get("llm_provider") or "").lower() == "ollama"
    )


def normalize_runtime_config(raw: dict[str, Any] | None) -> dict[str, Any]:
    """Whitelist and sanitize conversation/request runtime override config."""
    if not isinstance(raw, dict):
        return {}
    out: dict[str, Any] = {}
    if "model" in raw:
        val = raw.get("model")
        clean = str(val or "").strip()[:120]
        if clean:
            out["model"] = clean
        elif val is None or val == "":
            out["model"] = None
    if "temperature" in raw:
        val = raw.get("temperature")
        if val is None or val == "":
            out["temperature"] = None
        else:
            try:
                num = float(val)
                out["temperature"] = round(max(0.0, min(2.0, num)), 2)
            except (TypeError, ValueError):
                pass
    if "max_tokens" in raw:
        val = raw.get("max_tokens")
        if val is None or val == "":
            out["max_tokens"] = None
        else:
            try:
                num_i = int(val)
                out["max_tokens"] = max(64, min(128000, num_i))
            except (TypeError, ValueError):
                pass
    for key in ("enable_web_search", "strict_citation", "enable_memory", "include_canvas_context"):
        if key in raw:
            val = raw.get(key)
            if val is None:
                if key in ("enable_web_search", "strict_citation"):
                    out[key] = None
                else:
                    out[key] = key == "enable_memory"
            else:
                out[key] = bool(val)
    return out


def merge_runtime_config_patch(
    existing: dict[str, Any] | None, patch: dict[str, Any] | None
) -> dict[str, Any]:
    """Merge a partial runtime_config patch into existing persisted conversation config."""
    base = normalize_runtime_config(existing)
    clean_patch = normalize_runtime_config(patch)
    for k, v in clean_patch.items():
        if v is None and k in ("model", "temperature", "max_tokens", "enable_web_search", "strict_citation"):
            base.pop(k, None)
        else:
            base[k] = v
    return base


def apply_runtime_overrides(
    cfg: dict[str, Any],
    conv_runtime_cfg: dict[str, Any] | None,
    request_overrides: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Apply conversation-level and per-turn runtime overrides onto cfg."""
    effective_rc = merge_runtime_config_patch(conv_runtime_cfg, request_overrides)
    out = dict(cfg)
    if effective_rc.get("model"):
        out["llm_model"] = str(effective_rc["model"])
    if effective_rc.get("temperature") is not None:
        out["llm_temperature"] = float(effective_rc["temperature"])
    if effective_rc.get("max_tokens") is not None:
        out["llm_max_tokens"] = int(effective_rc["max_tokens"])
    if effective_rc.get("enable_web_search") is not None:
        out["enable_web_search"] = bool(effective_rc["enable_web_search"])
    if effective_rc.get("strict_citation") is not None:
        out["strict_citation"] = bool(effective_rc["strict_citation"])
    out["enable_memory"] = bool(effective_rc.get("enable_memory", True))
    out["include_canvas_context"] = bool(effective_rc.get("include_canvas_context", False))
    return out, effective_rc


def serialize_conversation_summary(c: Conversation, message_count: int = 0) -> dict[str, Any]:
    raw_rc = c.runtime_config if isinstance(getattr(c, "runtime_config", None), dict) else {}
    return {
        "conversation_id": c.id,
        "folder_id": c.folder_id,
        "agent_id": getattr(c, "agent_id", None),
        "prompt_id": c.prompt_id,
        "title": c.title,
        "mode": c.mode,
        "kb_ids": c.kb_ids if isinstance(c.kb_ids, list) else [],
        "is_pinned": bool(c.is_pinned),
        "is_archived": bool(c.is_archived),
        "archived_at": c.archived_at.isoformat() if c.archived_at else None,
        "runtime_config": raw_rc,
        "forked_from_conversation_id": getattr(c, "forked_from_conversation_id", None),
        "forked_from_message_id": getattr(c, "forked_from_message_id", None),
        "checkpoint_epoch": int(getattr(c, "checkpoint_epoch", 0) or 0),
        "message_count": int(message_count),
        "created_at": c.created_at.isoformat() if c.created_at else "",
        "latest": c.updated_at.isoformat() if c.updated_at else "",
    }


def serialize_message(m: Message) -> dict[str, Any]:
    raw_variants = getattr(m, "variants", None)
    variants = raw_variants if isinstance(raw_variants, list) else []
    raw_followups = getattr(m, "followups", None)
    followups = raw_followups if isinstance(raw_followups, list) else []
    pending = getattr(m, "pending_approval", None)
    fb = getattr(m, "feedback", None)
    edited = getattr(m, "edited_at", None)
    return {
        "id": m.id,
        "role": m.role,
        "agent_id": getattr(m, "agent_id", None),
        "agent_name": getattr(m, "agent_name", "") or "",
        "model": m.model or "",
        "trace_id": getattr(m, "trace_id", None),
        "status": getattr(m, "status", "done") or "done",
        "content": m.content,
        "reasoning": m.reasoning or "",
        "sources": [] if m.role == "user" else (m.sources if isinstance(m.sources, list) else []),
        "attachments": (m.sources if isinstance(m.sources, list) else []) if m.role == "user" else [],
        "steps": m.steps if isinstance(m.steps, list) else [],
        "hitl": m.hitl if isinstance(m.hitl, dict) else None,
        "pending_approval": pending if isinstance(pending, dict) else None,
        "feedback": fb if isinstance(fb, dict) else None,
        "variants": variants,
        "active_variant_index": int(getattr(m, "active_variant_index", 0) or 0),
        "followups": followups,
        "usage": m.usage if isinstance(m.usage, dict) else {},
        "edited_at": edited.isoformat() if edited else None,
        "timestamp": m.created_at.isoformat() if m.created_at else "",
    }


def build_variant_snapshot(
    *,
    content: str,
    model: str = "",
    agent_id: str | None = None,
    agent_name: str = "",
    reasoning: str = "",
    sources: list[Any] | None = None,
    steps: list[Any] | None = None,
    usage: dict[str, Any] | None = None,
    trace_id: str | None = None,
    status: str = "done",
    created_at: str | None = None,
) -> dict[str, Any]:
    return {
        "content": content or "",
        "model": model or "",
        "agent_id": agent_id,
        "agent_name": agent_name or "",
        "reasoning": reasoning or "",
        "sources": list(sources or []),
        "steps": list(steps or []),
        "usage": dict(usage or {}),
        "trace_id": trace_id,
        "status": status or "done",
        "created_at": created_at or datetime.now(UTC).isoformat(),
    }


def _apply_variant_to_message(msg: Message, variant: dict[str, Any]) -> None:
    msg.content = str(variant.get("content") or "")
    msg.model = str(variant.get("model") or "")
    msg.agent_id = variant.get("agent_id")
    msg.agent_name = str(variant.get("agent_name") or "")
    msg.reasoning = str(variant.get("reasoning") or "")
    msg.sources = list(variant.get("sources") or [])
    msg.steps = list(variant.get("steps") or [])
    msg.usage = dict(variant.get("usage") or {})
    msg.trace_id = variant.get("trace_id")
    msg.status = str(variant.get("status") or "done")


def append_message_variant(msg: Message, new_variant: dict[str, Any]) -> list[dict[str, Any]]:
    """Archive existing message content as variant 0 if needed, then append and activate new_variant."""
    existing = list(msg.variants) if isinstance(msg.variants, list) else []
    if not existing:
        existing.append(
            build_variant_snapshot(
                content=msg.content,
                model=msg.model or "",
                agent_id=msg.agent_id,
                agent_name=msg.agent_name or "",
                reasoning=msg.reasoning or "",
                sources=msg.sources if isinstance(msg.sources, list) else [],
                steps=msg.steps if isinstance(msg.steps, list) else [],
                usage=msg.usage if isinstance(msg.usage, dict) else {},
                trace_id=msg.trace_id,
                status=msg.status or "done",
                created_at=msg.created_at.isoformat() if msg.created_at else None,
            )
        )
    existing.append(new_variant)
    msg.variants = existing
    msg.active_variant_index = len(existing) - 1
    _apply_variant_to_message(msg, new_variant)
    return existing


async def switch_message_variant(
    db: AsyncSession,
    *,
    user_id: str,
    conversation_id: str,
    message_id: int,
    variant_index: int,
) -> dict[str, Any]:
    msg = (
        await db.execute(
            select(Message).where(
                Message.id == message_id,
                Message.conversation_id == conversation_id,
                Message.user_id == user_id,
            )
        )
    ).scalar_one_or_none()
    if not msg:
        raise NotFoundError("消息不存在")
    variants = msg.variants if isinstance(msg.variants, list) else []
    if not variants:
        raise BadRequestError("当前消息没有可切换的候选版本")
    if variant_index < 0 or variant_index >= len(variants):
        raise BadRequestError("候选版本索引越界")
    target = variants[variant_index]
    if not isinstance(target, dict):
        raise BadRequestError("候选版本数据异常")
    msg.active_variant_index = variant_index
    _apply_variant_to_message(msg, target)
    await db.commit()
    await db.refresh(msg)
    return serialize_message(msg)


async def get_chat_meta(db: AsyncSession, current_user: dict[str, Any]) -> dict[str, Any]:
    cfg = await config_service.get_effective_config(db)
    provider = str(cfg.get("llm_provider") or "openai").lower()
    default_model = str(cfg.get("llm_model") or "gpt-4.1")
    pricing_data = await usage_quota_service.list_model_pricing(db)
    pricing_items = pricing_data.get("items") or []

    recommended: list[dict[str, Any]] = []
    seen: set[str] = set()

    def _add_model(
        model_id: str,
        display_name: str = "",
        m_provider: str = "",
        in_price: float = 0.0,
        out_price: float = 0.0,
        is_def: bool = False,
    ) -> None:
        clean = str(model_id or "").strip()
        if not clean or clean.lower() in seen:
            return
        seen.add(clean.lower())
        recommended.append(
            {
                "id": clean,
                "display_name": display_name or clean,
                "provider": m_provider or provider,
                "input_price_per_m": float(in_price or 0.0),
                "output_price_per_m": float(out_price or 0.0),
                "is_default": is_def,
            }
        )

    def_pricing = usage_quota_service.resolve_model_pricing(default_model)
    _add_model(
        default_model,
        default_model,
        str(def_pricing.get("provider") or provider),
        float(def_pricing.get("input_price_per_m") or 0.0),
        float(def_pricing.get("output_price_per_m") or 0.0),
        is_def=True,
    )

    # Include active agents' configured models
    agent_models = (
        await db.execute(
            select(AgentProfile.model).where(
                AgentProfile.status != "archived", AgentProfile.model.is_not(None)
            ).distinct()
        )
    ).scalars().all()
    for am in agent_models:
        if am:
            p = usage_quota_service.resolve_model_pricing(str(am))
            _add_model(
                str(am),
                str(am),
                str(p.get("provider") or provider),
                float(p.get("input_price_per_m") or 0.0),
                float(p.get("output_price_per_m") or 0.0),
            )

    for item in pricing_items:
        if item.get("source") == "custom" and item.get("enabled", True):
            _add_model(
                item["model_pattern"],
                item.get("display_name") or item["model_pattern"],
                item.get("provider") or "",
                item.get("input_price_per_m") or 0.0,
                item.get("output_price_per_m") or 0.0,
            )

    for item in pricing_items:
        if item.get("source") == "builtin":
            pat = str(item.get("model_pattern") or "")
            p_prov = str(item.get("provider") or "").lower()
            if (
                (provider == "openrouter" and ("/" in pat or p_prov in ("openai", "google", "anthropic", "deepseek")))
                or p_prov == provider
                or len(recommended) < 12
            ):
                _add_model(
                    pat,
                    item.get("display_name") or pat,
                    p_prov,
                    item.get("input_price_per_m") or 0.0,
                    item.get("output_price_per_m") or 0.0,
                )

    ws = await workspace_service.get_effective_workspace(db, current_user["user_id"])
    return {
        "default_model": default_model,
        "llm_provider": provider,
        "llm_configured": _has_live_llm(cfg),
        "enable_web_search": bool(cfg.get("enable_web_search", True)),
        "enable_hitl": bool(cfg.get("enable_hitl", True) or ws.hitl_enforced),
        "hitl_enforced": bool(ws.hitl_enforced),
        "recommended_models": recommended[:30],
        "feedback_reasons": list(FEEDBACK_REASONS),
        "canvas_ai_actions": list(ARTIFACT_AI_ACTIONS),
    }


async def fork_conversation(
    db: AsyncSession,
    *,
    user: dict[str, Any],
    conversation_id: str,
    up_to_message_id: int | None = None,
    title: str | None = None,
    copy_artifact: bool = False,
) -> dict[str, Any]:
    user_id = user["user_id"]
    src = (
        await db.execute(
            select(Conversation).where(
                Conversation.id == conversation_id, Conversation.user_id == user_id
            )
        )
    ).scalar_one_or_none()
    if not src:
        raise NotFoundError("源对话不存在")

    msg_stmt = select(Message).where(
        Message.conversation_id == conversation_id, Message.user_id == user_id
    )
    if up_to_message_id is not None:
        target_msg = (
            await db.execute(
                select(Message).where(
                    Message.id == up_to_message_id,
                    Message.conversation_id == conversation_id,
                    Message.user_id == user_id,
                )
            )
        ).scalar_one_or_none()
        if not target_msg:
            raise NotFoundError("分支锚点消息不存在")
        msg_stmt = msg_stmt.where(Message.id <= up_to_message_id)
    src_msgs = (await db.execute(msg_stmt.order_by(asc(Message.id)))).scalars().all()

    new_title = (title or f"分支 · {src.title}").strip()[:200] or "分支对话"
    new_conv = Conversation(
        id=str(uuid.uuid4()),
        user_id=user_id,
        folder_id=src.folder_id,
        agent_id=src.agent_id,
        prompt_id=src.prompt_id,
        prompt_version=src.prompt_version,
        title=new_title,
        mode=src.mode,
        kb_ids=list(src.kb_ids) if isinstance(src.kb_ids, list) else [],
        runtime_config=dict(src.runtime_config) if isinstance(src.runtime_config, dict) else {},
        forked_from_conversation_id=src.id,
        forked_from_message_id=up_to_message_id,
        checkpoint_epoch=0,
    )
    db.add(new_conv)
    await db.flush()

    for m in src_msgs:
        db.add(
            Message(
                conversation_id=new_conv.id,
                user_id=user_id,
                role=m.role,
                agent_id=m.agent_id,
                agent_name=m.agent_name or "",
                model=m.model or "",
                trace_id=m.trace_id,
                status="done" if m.status == "waiting_approval" else (m.status or "done"),
                content=m.content,
                reasoning=m.reasoning or "",
                sources=list(m.sources) if isinstance(m.sources, list) else [],
                steps=list(m.steps) if isinstance(m.steps, list) else [],
                hitl=dict(m.hitl) if isinstance(m.hitl, dict) else None,
                pending_approval=None,
                feedback=None,
                variants=list(m.variants) if isinstance(m.variants, list) else [],
                active_variant_index=int(m.active_variant_index or 0),
                followups=list(m.followups) if isinstance(m.followups, list) else [],
                usage=dict(m.usage) if isinstance(m.usage, dict) else {},
                edited_at=m.edited_at,
                created_at=m.created_at,
            )
        )

    if copy_artifact:
        src_art = (
            await db.execute(
                select(Artifact)
                .where(Artifact.user_id == user_id, Artifact.conversation_id == src.id)
                .order_by(desc(Artifact.updated_at))
                .limit(1)
            )
        ).scalar_one_or_none()
        if src_art:
            art_id = str(uuid.uuid4())
            db.add(
                Artifact(
                    id=art_id,
                    user_id=user_id,
                    conversation_id=new_conv.id,
                    title=src_art.title,
                    content_html=src_art.content_html,
                    content_markdown=src_art.content_markdown,
                    active_version=1,
                )
            )
            await db.flush()
            db.add(
                ArtifactVersion(
                    artifact_id=art_id,
                    version=1,
                    label="v1 · 分支拷贝",
                    author=str(user.get("display_name") or user.get("username") or ""),
                    content_html=src_art.content_html,
                    content_markdown=src_art.content_markdown,
                )
            )

    await db.commit()
    await db.refresh(new_conv)
    await audit_service.record_audit(
        db,
        action="chat.fork",
        user=user,
        resource_type="conversation",
        resource_id=new_conv.id,
        detail={
            "source_conversation_id": src.id,
            "up_to_message_id": up_to_message_id,
            "copied_messages": len(src_msgs),
        },
    )
    return serialize_conversation_summary(new_conv, len(src_msgs))


async def update_message_feedback(
    db: AsyncSession,
    *,
    user: dict[str, Any],
    msg_id: int,
    rating: str | None,
    reasons: list[str] | None = None,
    comment: str = "",
    request: Request | None = None,
) -> dict[str, Any]:
    msg = (
        await db.execute(
            select(Message).where(Message.id == msg_id, Message.user_id == user["user_id"])
        )
    ).scalar_one_or_none()
    if not msg:
        raise NotFoundError("消息不存在")
    if rating is None or rating == "":
        msg.feedback = None
    else:
        clean_rating = str(rating).strip().lower()
        if clean_rating not in ("up", "down"):
            raise BadRequestError("反馈类型仅支持 up 或 down")
        valid_reasons = {r["key"] for r in FEEDBACK_REASONS} | {r["label"] for r in FEEDBACK_REASONS}
        clean_reasons = [
            str(r).strip()[:40]
            for r in (reasons or [])
            if str(r).strip() and (str(r).strip() in valid_reasons or len(str(r).strip()) <= 20)
        ][:6]
        msg.feedback = {
            "rating": clean_rating,
            "reasons": clean_reasons,
            "comment": (comment or "").strip()[:500],
            "updated_at": datetime.now(UTC).isoformat(),
        }
    await db.commit()
    await db.refresh(msg)
    await audit_service.record_audit(
        db,
        action="chat.feedback",
        user=user,
        resource_type="message",
        resource_id=str(msg.id),
        detail={"conversation_id": msg.conversation_id, "rating": rating},
        request=request,
    )
    return {"id": msg.id, "feedback": msg.feedback}


async def save_message_to_eval_dataset(
    db: AsyncSession,
    *,
    user: dict[str, Any],
    msg_id: int,
    payload: dict[str, Any],
    request: Request | None = None,
) -> dict[str, Any]:
    msg = (
        await db.execute(
            select(Message).where(Message.id == msg_id, Message.user_id == user["user_id"])
        )
    ).scalar_one_or_none()
    if not msg:
        raise NotFoundError("消息不存在")

    dataset_id = str(payload.get("dataset_id") or "").strip() or None
    new_name = str(payload.get("new_dataset_name") or "").strip()
    if not dataset_id and not new_name:
        raise BadRequestError("请选择目标评测集或填写新建评测集名称")

    case_input = str(payload.get("query") or "").strip()
    if not case_input:
        prev_user = (
            await db.execute(
                select(Message)
                .where(
                    Message.conversation_id == msg.conversation_id,
                    Message.user_id == user["user_id"],
                    Message.role == "user",
                    Message.id < msg.id,
                )
                .order_by(desc(Message.id))
                .limit(1)
            )
        ).scalar_one_or_none()
        case_input = prev_user.content.strip() if prev_user else msg.content[:200].strip()
    if not case_input:
        raise BadRequestError("用例输入不能为空")

    case_expected = str(payload.get("expected") or msg.content or "").strip()
    fb = msg.feedback if isinstance(msg.feedback, dict) else {}
    default_cat = "差评修复" if fb.get("rating") == "down" else "问答回归"
    category = (str(payload.get("category") or default_cat).strip() or default_cat)[:80]

    sources_hint = ", ".join(
        str(s.get("source") or "")
        for s in (msg.sources if isinstance(msg.sources, list) else [])
        if isinstance(s, dict) and s.get("source")
    )
    hint_parts = [f"来源消息 #{msg.id}"]
    if msg.trace_id:
        hint_parts.append(f"Trace {msg.trace_id}")
    if sources_hint:
        hint_parts.append(f"引用：{sources_hint[:240]}")
    if fb.get("rating") == "down" and (fb.get("reasons") or fb.get("comment")):
        hint_parts.append(f"差评反馈：{'、'.join(fb.get('reasons') or [])} {fb.get('comment') or ''}".strip())
    context_hint = str(payload.get("context_hint") or " · ".join(hint_parts)).strip()[:2000]

    raw_tags = payload.get("tags") or ["from-chat"]
    tags = [str(t).strip()[:40] for t in raw_tags if str(t).strip()][:15]
    if "from-chat" not in tags:
        tags.append("from-chat")

    case_id = f"case-{uuid.uuid4().hex[:8]}"
    new_case = {
        "id": case_id,
        "category": category,
        "input": case_input,
        "expected": case_expected,
        "context_hint": context_hint,
        "tags": tags,
    }

    conv = (
        await db.execute(select(Conversation).where(Conversation.id == msg.conversation_id))
    ).scalar_one_or_none()
    kb_ids = (
        list(payload.get("kb_ids"))
        if isinstance(payload.get("kb_ids"), list)
        else (list(conv.kb_ids) if conv and isinstance(conv.kb_ids, list) else [])
    )

    created_ds = False
    if dataset_id:
        ds = (
            await db.execute(select(EvalDataset).where(EvalDataset.id == dataset_id))
        ).scalar_one_or_none()
        if not ds:
            raise NotFoundError("目标评测集不存在")
        existing = list(ds.cases) if isinstance(ds.cases, list) else []
        ds.cases = [*existing, new_case]
        await db.commit()
        await db.refresh(ds)
    else:
        created_ds = True
        ds = EvalDataset(
            id=str(uuid.uuid4()),
            name=new_name[:160],
            description=f"由智能问答对话「{conv.title if conv else msg.conversation_id}」沉淀的回归评测集",
            tags=["from-chat"],
            default_kb_ids=kb_ids,
            cases=[new_case],
            created_by=str(user.get("display_name") or user.get("username") or "成员"),
        )
        db.add(ds)
        await db.commit()
        await db.refresh(ds)

    await audit_service.record_audit(
        db,
        action="chat.to_eval",
        user=user,
        resource_type="eval_dataset",
        resource_id=ds.id,
        detail={"message_id": msg.id, "case_id": case_id, "created_dataset": created_ds},
        request=request,
    )
    return {
        "dataset_id": ds.id,
        "dataset_name": ds.name,
        "created_dataset": created_ds,
        "case_id": case_id,
        "case_count": len(ds.cases) if isinstance(ds.cases, list) else 1,
    }


async def get_conversation_context(
    db: AsyncSession, current_user: dict[str, Any], conv_id: str
) -> dict[str, Any]:
    user_id = current_user["user_id"]
    conv = (
        await db.execute(
            select(Conversation).where(Conversation.id == conv_id, Conversation.user_id == user_id)
        )
    ).scalar_one_or_none()
    if not conv:
        raise NotFoundError("对话不存在")

    ws = await workspace_service.get_effective_workspace(db, user_id)
    folder: ConversationFolder | None = None
    if conv.folder_id:
        folder = await folder_service.get_folder(db, conv.folder_id, user_id=user_id)

    agent: AgentProfile | None = None
    if conv.agent_id:
        agent = (
            await db.execute(select(AgentProfile).where(AgentProfile.id == conv.agent_id))
        ).scalar_one_or_none()

    prompt: PromptTemplate | None = None
    if conv.prompt_id:
        prompt = (
            await db.execute(select(PromptTemplate).where(PromptTemplate.id == conv.prompt_id))
        ).scalar_one_or_none()

    kb_ids = conv.kb_ids if isinstance(conv.kb_ids, list) else []
    kbs_info: list[dict[str, str]] = []
    if kb_ids:
        kb_rows = (
            await db.execute(
                select(KnowledgeBase.id, KnowledgeBase.name, KnowledgeBase.visibility).where(
                    KnowledgeBase.id.in_(kb_ids)
                )
            )
        ).all()
        kbs_info = [{"id": str(kid), "name": str(kname), "visibility": str(kvis)} for kid, kname, kvis in kb_rows]

    active_attachments = await attachment_service.load_conversation_attachments(user_id, conv_id)
    att_meta = attachment_service.to_message_attachment_meta(active_attachments)

    latest_art = (
        await db.execute(
            select(Artifact)
            .where(Artifact.user_id == user_id, Artifact.conversation_id == conv_id)
            .order_by(desc(Artifact.updated_at))
            .limit(1)
        )
    ).scalar_one_or_none()

    summary_row = (
        await db.execute(
            select(ConversationSummary).where(
                ConversationSummary.conversation_id == conv_id,
                ConversationSummary.user_id == user_id,
            )
        )
    ).scalar_one_or_none()

    memories = (
        await db.execute(
            select(MemoryFact)
            .where(MemoryFact.user_id == user_id)
            .order_by(desc(MemoryFact.updated_at))
            .limit(20)
        )
    ).scalars().all()

    msg_count = int(
        (
            await db.execute(
                select(func.count(Message.id)).where(
                    Message.conversation_id == conv_id, Message.user_id == user_id
                )
            )
        ).scalar_one()
        or 0
    )

    usage_rows = (
        await db.execute(
            select(
                func.coalesce(func.sum(LlmUsageLog.total_tokens), 0),
                func.coalesce(func.sum(LlmUsageLog.cost_usd_micros), 0),
                func.count(LlmUsageLog.id),
            ).where(LlmUsageLog.conversation_id == conv_id, LlmUsageLog.user_id == user_id)
        )
    ).one()
    base_cfg = await config_service.get_effective_config(db)
    rc = conv.runtime_config if isinstance(conv.runtime_config, dict) else {}

    return {
        "conversation_id": conv.id,
        "mode": conv.mode,
        "checkpoint_epoch": int(getattr(conv, "checkpoint_epoch", 0) or 0),
        "runtime_config": rc,
        "workspace_policy": {
            "name": ws.name,
            "hitl_enforced": bool(ws.hitl_enforced),
        },
        "global_defaults": {
            "model": str(base_cfg.get("llm_model") or ""),
            "temperature": base_cfg.get("llm_temperature"),
            "max_tokens": base_cfg.get("llm_max_tokens"),
            "enable_web_search": bool(base_cfg.get("enable_web_search", True)),
            "strict_citation": bool(base_cfg.get("strict_citation", False)),
        },
        "agent": {
            "id": agent.id,
            "name": agent.name,
            "model": agent.model or "",
            "strict_citation": bool(getattr(agent, "strict_citation", False)),
        }
        if agent
        else None,
        "folder": {
            "id": folder.id,
            "name": folder.name,
            "has_instructions": bool((folder.system_prompt or "").strip()),
            "system_prompt": (folder.system_prompt or "").strip(),
        }
        if folder
        else None,
        "prompt": {
            "id": prompt.id,
            "name": prompt.name,
            "current_version": int(getattr(prompt, "current_version", 0) or 0),
        }
        if prompt
        else None,
        "knowledge_bases": kbs_info,
        "active_attachments": att_meta,
        "canvas_artifact": {
            "id": latest_art.id,
            "title": latest_art.title,
            "active_version": latest_art.active_version,
            "char_count": len(latest_art.content_markdown or latest_art.content_html or ""),
        }
        if latest_art
        else None,
        "summary": {
            "id": summary_row.id,
            "summary": summary_row.summary,
            "updated_at": summary_row.updated_at.isoformat() if summary_row.updated_at else "",
        }
        if summary_row
        else None,
        "memories": [
            {
                "id": f.id,
                "content": f.content,
                "updated_at": f.updated_at.isoformat() if f.updated_at else "",
            }
            for f in memories
        ],
        "stats": {
            "message_count": msg_count,
            "total_tokens": int(usage_rows[0] or 0),
            "cost_usd_micros": int(usage_rows[1] or 0),
            "llm_calls": int(usage_rows[2] or 0),
        },
    }


async def export_conversation_bytes(
    db: AsyncSession, *, user_id: str, conv_id: str, fmt: str = "md"
) -> tuple[bytes, str, str]:
    conv = (
        await db.execute(
            select(Conversation).where(Conversation.id == conv_id, Conversation.user_id == user_id)
        )
    ).scalar_one_or_none()
    if not conv:
        raise NotFoundError("对话不存在")
    rows = (
        await db.execute(
            select(Message)
            .where(Message.conversation_id == conv_id, Message.user_id == user_id)
            .order_by(asc(Message.id))
        )
    ).scalars().all()
    safe_title = re.sub(r'[\\/*?:"<>|]+', "_", conv.title or "conversation").strip()[:80] or "conversation"
    fmt_clean = (fmt or "md").lower().strip()

    if fmt_clean == "json":
        payload = {
            "conversation": serialize_conversation_summary(conv, len(rows)),
            "messages": [serialize_message(m) for m in rows],
            "exported_at": datetime.now(UTC).isoformat(),
        }
        return (
            json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"),
            "application/json; charset=utf-8",
            f"{safe_title}.json",
        )

    if fmt_clean == "md":
        lines = [
            f"# {conv.title or '对话导出'}",
            "",
            f"- **模式**：{conv.mode}",
            f"- **导出时间**：{datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')}",
            f"- **消息总数**：{len(rows)}",
            "",
            "---",
            "",
        ]
        for m in rows:
            role_label = "用户" if m.role == "user" else (m.agent_name or "企业知识助手")
            ts = m.created_at.strftime("%Y-%m-%d %H:%M") if m.created_at else ""
            meta = f" · `{m.model}`" if m.model else ""
            lines.append(f"### {role_label}{meta} ({ts})")
            lines.append("")
            lines.append(m.content or "")
            lines.append("")
            srcs = m.sources if isinstance(m.sources, list) and m.role != "user" else []
            if srcs:
                lines.append("**引用来源：**")
                for idx, s in enumerate(srcs, 1):
                    if isinstance(s, dict):
                        label = s.get("source") or s.get("title") or f"来源 {idx}"
                        url = s.get("url")
                        if url:
                            lines.append(f"{idx}. [{label}]({url})")
                        else:
                            lines.append(f"{idx}. {label}")
                lines.append("")
            lines.append("---")
            lines.append("")
        return (
            "\n".join(lines).encode("utf-8"),
            "text/markdown; charset=utf-8",
            f"{safe_title}.md",
        )

    raise BadRequestError(f"不支持的导出格式: {fmt}")


async def generate_followups(
    cfg: dict[str, Any],
    *,
    query: str,
    answer: str,
    sources: list[dict[str, Any]] | None = None,
) -> list[str]:
    """Generate up to 3 concise follow-up question suggestions without blocking errors."""
    clean_answer = (answer or "").strip()
    if not clean_answer or len(clean_answer) < 12:
        return []

    first_src = ""
    for s in sources or []:
        if isinstance(s, dict) and s.get("source"):
            first_src = str(s.get("source"))[:40]
            break

    def _fallback() -> list[str]:
        short_q = (query or "").strip()[:18]
        out = [
            "能否把上述要点整理成可执行的行动清单？" if len(clean_answer) > 120 else f"能展开说明「{short_q}」的具体细节吗？",
        ]
        if first_src:
            out.append(f"《{first_src}》中还有哪些相关的注意事项或例外条款？")
        else:
            out.append("这个问题在实际执行中常见的风险点有哪些？")
        out.append("能否给出一个简洁的对比表格或实际案例？")
        return out[:3]

    if not _has_live_llm(cfg):
        return _fallback()

    try:
        llm = build_chat_model({**cfg, "llm_temperature": 0.4, "llm_max_tokens": 220}, streaming=False)
        coro = llm.ainvoke(
            [
                SystemMessage(
                    content=(
                        "你是企业助手的追问推荐器。根据用户问题与助手回答，生成 3 个简洁、高价值、可直接点击发送的中文后续追问。"
                        '只输出 JSON 字符串数组，如 ["追问1","追问2","追问3"]，不要任何解释。'
                    )
                ),
                HumanMessage(
                    content=f"用户问题：{query[:400]}\n\n助手回答：{clean_answer[:1000]}"
                ),
            ]
        )
        resp = await asyncio.wait_for(coro, timeout=4.0)
        raw = str(resp.content or "").strip()
        match = re.search(r"\[[\s\S]*\]", raw)
        if not match:
            return _fallback()
        parsed = json.loads(match.group(0))
        if isinstance(parsed, list):
            items = [str(x).strip()[:80] for x in parsed if str(x).strip()]
            if items:
                return items[:3]
    except Exception:
        pass
    return _fallback()


# ── Personal Memory Self-Service CRUD ─────────────────────────────────────


async def list_user_memories(
    db: AsyncSession, *, user_id: str, q: str = "", limit: int = 100
) -> dict[str, Any]:
    stmt = select(MemoryFact).where(MemoryFact.user_id == user_id)
    count_stmt = select(func.count()).select_from(MemoryFact).where(MemoryFact.user_id == user_id)
    needle = (q or "").strip()
    if needle:
        pattern = f"%{needle}%"
        stmt = stmt.where(MemoryFact.content.ilike(pattern))
        count_stmt = count_stmt.where(MemoryFact.content.ilike(pattern))
    total = int((await db.execute(count_stmt)).scalar() or 0)
    rows = (
        await db.execute(stmt.order_by(desc(MemoryFact.updated_at), desc(MemoryFact.id)).limit(limit))
    ).scalars().all()
    return {
        "total": total,
        "items": [
            {
                "id": f.id,
                "content": f.content,
                "updated_at": f.updated_at.isoformat() if f.updated_at else "",
            }
            for f in rows
        ],
    }


async def create_user_memory(
    db: AsyncSession, *, user_id: str, content: str
) -> dict[str, Any]:
    clean = (content or "").strip()[: memory_service.FACT_MAX_LENGTH]
    if not clean:
        raise BadRequestError("记忆内容不能为空")
    await memory_service.add_user_fact(db, user_id, clean)
    fhash = memory_service._fact_hash(clean)
    row = (
        await db.execute(
            select(MemoryFact).where(
                MemoryFact.user_id == user_id, MemoryFact.normalized_hash == fhash
            )
        )
    ).scalar_one_or_none()
    if not row:
        raise BadRequestError("保存记忆失败")
    return {
        "id": row.id,
        "content": row.content,
        "updated_at": row.updated_at.isoformat() if row.updated_at else "",
    }


async def update_user_memory(
    db: AsyncSession, *, user_id: str, fact_id: int, content: str
) -> dict[str, Any]:
    clean = (content or "").strip()[: memory_service.FACT_MAX_LENGTH]
    if not clean:
        raise BadRequestError("记忆内容不能为空")
    row = (
        await db.execute(
            select(MemoryFact).where(MemoryFact.user_id == user_id, MemoryFact.id == fact_id)
        )
    ).scalar_one_or_none()
    if not row:
        raise NotFoundError("记忆条目不存在")
    row.content = clean
    row.normalized_hash = memory_service._fact_hash(clean)
    row.updated_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(row)
    return {
        "id": row.id,
        "content": row.content,
        "updated_at": row.updated_at.isoformat() if row.updated_at else "",
    }


async def delete_user_memory(db: AsyncSession, *, user_id: str, fact_id: int) -> None:
    row = (
        await db.execute(
            select(MemoryFact).where(MemoryFact.user_id == user_id, MemoryFact.id == fact_id)
        )
    ).scalar_one_or_none()
    if not row:
        raise NotFoundError("记忆条目不存在")
    await db.execute(
        delete(MemoryFact).where(MemoryFact.user_id == user_id, MemoryFact.id == fact_id)
    )
    await db.commit()


async def clear_user_memories(db: AsyncSession, *, user_id: str) -> int:
    res = await db.execute(delete(MemoryFact).where(MemoryFact.user_id == user_id))
    await db.commit()
    return int(res.rowcount or 0)
