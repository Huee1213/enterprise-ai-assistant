"""Chat streaming (SSE), HITL resume, conversation CRUD, title generation, and suggestions routes."""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

import structlog
from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import Response, StreamingResponse
from langchain_core.messages import HumanMessage, SystemMessage
from sqlalchemy import delete, desc, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import graph as agent_graph
from app.agent.checkpointer import clear_thread_state, make_thread_id
from app.agent.llm_factory import build_chat_model
from app.api.deps import get_current_user
from app.core.config import settings
from app.core.database import AsyncSessionLocal, get_db
from app.core.exceptions import BadRequestError, NotFoundError
from app.models.chat import (
    Artifact,
    ArtifactVersion,
    Conversation,
    ConversationFolder,
    ConversationSummary,
    Message,
)
from app.models.knowledge import Document, KnowledgeBase
from app.models.platform import PromptTemplate
from app.models.user import User
from app.schemas import (
    BulkConversationActionRequest,
    BulkDeleteConvsRequest,
    BulkDeleteMsgsRequest,
    ChatRequest,
    ConversationUpdateRequest,
    CreateConversationRequest,
    ForkConversationRequest,
    MessageFeedbackRequest,
    MessageToEvalRequest,
    MoveConversationFolderRequest,
    ResolveHitlRequest,
    ResumeChatRequest,
    SaveTitleRequest,
    SwitchVariantRequest,
    TitleRequest,
    UserMemoryCreateRequest,
    UserMemoryUpdateRequest,
)
from app.services import (
    agent_service,
    api_key_service,
    artifact_service,
    attachment_service,
    audit_service,
    chat_service,
    config_service,
    folder_service,
    memory_service,
    platform_service,
    profile_service,
    prompt_service,
    retrieval_service,
    usage_quota_service,
    workspace_service,
)
from app.workers.tasks import post_chat_memory_task, run_post_chat_memory

logger = structlog.get_logger(__name__)
router = APIRouter(prefix="/chat", tags=["Chat"])


def _sse(event: str, data: Any) -> str:
    return f"data: {json.dumps({'event': event, 'data': data}, ensure_ascii=False)}\n\n"


def _serialize_conversation_summary(c: Conversation, message_count: int = 0) -> dict[str, Any]:
    return chat_service.serialize_conversation_summary(c, message_count)


async def _load_user_preferences(db: AsyncSession, user_id: str) -> dict[str, Any]:
    """Load persisted user preferences dict safely."""
    row = (await db.execute(select(User.preferences).where(User.id == user_id))).scalar_one_or_none()
    return row if isinstance(row, dict) else {}


async def _apply_workspace_policies(
    db: AsyncSession, user_id: str, cfg: dict[str, Any]
) -> dict[str, Any]:
    """Enforce workspace-level governance policies over runtime config."""
    ws = await workspace_service.get_effective_workspace(db, user_id)
    out = dict(cfg)
    if ws.hitl_enforced:
        out["enable_hitl"] = True
    return out


async def _apply_folder_context(
    db: AsyncSession, user_id: str, conv: Conversation, cfg: dict[str, Any]
) -> dict[str, Any]:
    """Inject folder-specific system instructions when the conversation belongs to a folder."""
    if not conv.folder_id:
        return cfg
    folder = await folder_service.get_folder(db, conv.folder_id, user_id=user_id)
    if not folder or not (folder.system_prompt or "").strip():
        return cfg
    out = dict(cfg)
    out["folder_name"] = folder.name
    out["folder_system_prompt"] = folder.system_prompt.strip()
    return out


async def _apply_prompt_context(
    db: AsyncSession,
    current_user: dict[str, Any],
    conv: Conversation,
    cfg: dict[str, Any],
    explicit_prompt_id: str | None = None,
    variable_values: dict[str, str] | None = None,
) -> tuple[dict[str, Any], str | None, str]:
    """Load, ACL-check, render, and apply a bound PromptTemplate into runtime cfg."""
    target_pid = (explicit_prompt_id or "").strip() or (getattr(conv, "prompt_id", None) or "").strip()
    if not target_pid:
        return cfg, None, ""
    p = (
        await db.execute(select(PromptTemplate).where(PromptTemplate.id == target_pid))
    ).scalar_one_or_none()
    if not p or not prompt_service.can_user_read_prompt(p, current_user):
        return cfg, None, ""
    rendered = prompt_service.resolve_render_payload(p, variable_values=variable_values)
    out = dict(cfg)
    out["prompt_id"] = p.id
    out["prompt_name"] = p.name
    if rendered["rendered_system"].strip():
        out["prompt_system_message"] = rendered["rendered_system"].strip()
    mc = p.model_cfg if isinstance(p.model_cfg, dict) else {}
    if mc.get("temperature") is not None:
        out["llm_temperature"] = float(mc["temperature"])
    if mc.get("max_tokens"):
        out["llm_max_tokens"] = int(mc["max_tokens"])
    return out, p.id, p.name


async def _apply_canvas_context(
    db: AsyncSession,
    user_id: str,
    conv_id: str,
    cfg: dict[str, Any],
    canvas_artifact_id: str | None = None,
) -> dict[str, Any]:
    if not cfg.get("include_canvas_context"):
        return cfg
    stmt = select(Artifact).where(Artifact.user_id == user_id)
    clean_aid = (canvas_artifact_id or "").strip()
    if clean_aid:
        stmt = stmt.where(Artifact.id == clean_aid)
    else:
        stmt = stmt.where(Artifact.conversation_id == conv_id).order_by(desc(Artifact.updated_at)).limit(1)
    art = (await db.execute(stmt)).scalar_one_or_none()
    if not art:
        return cfg
    md = (art.content_markdown or "").strip() or artifact_service.html_to_markdown_simple(
        art.content_html or ""
    )
    if not md:
        return cfg
    out = dict(cfg)
    out["canvas_context"] = f"文档标题：{art.title}\n\n{md}"[:12000]
    return out


async def _bump_conversation_epoch(db: AsyncSession, conv_id: str, user_id: str) -> str | None:
    conv = (
        await db.execute(
            select(Conversation).where(Conversation.id == conv_id, Conversation.user_id == user_id)
        )
    ).scalar_one_or_none()
    if not conv:
        return None
    old_thread = make_thread_id(conv.id, int(getattr(conv, "checkpoint_epoch", 0) or 0))
    conv.checkpoint_epoch = int(getattr(conv, "checkpoint_epoch", 0) or 0) + 1
    conv.updated_at = datetime.now(UTC)
    await db.commit()
    try:
        await clear_thread_state(old_thread)
    except Exception:
        pass
    return old_thread


async def _ensure_conversation(
    db: AsyncSession,
    *,
    user_id: str,
    conversation_id: str | None,
    mode: str,
    kb_ids: list[str],
    folder_id: str | None = None,
    agent_id: str | None = None,
    prompt_id: str | None = None,
) -> Conversation:
    clean_folder_id = (folder_id or "").strip() or None if folder_id is not None else None
    if clean_folder_id:
        folder = await folder_service.get_folder(db, clean_folder_id, user_id=user_id)
        if not folder:
            raise NotFoundError("目标文件夹不存在")
    clean_agent_id = (agent_id or "").strip() or None if agent_id is not None else None

    conv_id = (conversation_id or "").strip() or str(uuid.uuid4())
    conv = (
        await db.execute(
            select(Conversation).where(Conversation.id == conv_id, Conversation.user_id == user_id)
        )
    ).scalar_one_or_none()
    if conv:
        conv.mode = mode
        conv.kb_ids = kb_ids
        if clean_folder_id is not None:
            conv.folder_id = clean_folder_id
        if clean_agent_id is not None:
            conv.agent_id = clean_agent_id
        if prompt_id is not None:
            conv.prompt_id = prompt_id
        conv.updated_at = datetime.now(UTC)
        await db.commit()
        return conv
    conv = Conversation(
        id=conv_id,
        user_id=user_id,
        folder_id=clean_folder_id,
        agent_id=clean_agent_id,
        prompt_id=prompt_id,
        title="新对话",
        mode=mode,
        kb_ids=kb_ids,
    )
    db.add(conv)
    await db.commit()
    await db.refresh(conv)
    return conv


async def _enqueue_memory_task(user_id: str, conv_id: str, user_msg: str, reply: str) -> None:
    if settings.testing or settings.taskiq_inmemory:
        return
    try:
        await post_chat_memory_task.kiq(user_id, conv_id, user_msg, reply)
    except Exception:
        asyncio.create_task(run_post_chat_memory(user_id, conv_id, user_msg, reply))


@router.post("/attachments/parse")
async def parse_chat_attachments(
    files: list[UploadFile] = File(...),
    relative_paths: list[str] = Form(default=[]),
    current_user: dict[str, Any] = Depends(get_current_user),
):
    """Parse temporary chat files/folders for AI reading without storing them in any Knowledge Base."""
    user_id = current_user["user_id"]
    items: list[dict[str, Any]] = []
    ready_count = 0
    failed_count = 0
    for idx, f in enumerate(files):
        raw_name = f.filename or "document.txt"
        rel_path = relative_paths[idx] if idx < len(relative_paths) else raw_name
        try:
            content = await f.read()
            parsed = await attachment_service.parse_and_store_attachment(
                user_id,
                filename=raw_name,
                relative_path=rel_path,
                content=content,
            )
            items.append(parsed)
            ready_count += 1
        except Exception as exc:
            detail = getattr(exc, "detail", str(exc))
            safe_name, clean_rel = attachment_service._sanitize_relative_path(rel_path, raw_name)
            items.append(
                {
                    "id": "",
                    "filename": safe_name,
                    "relative_path": clean_rel,
                    "kind": "document",
                    "content_type": "",
                    "file_size": 0,
                    "char_count": 0,
                    "preview": "",
                    "truncated": False,
                    "status": "error",
                    "error": str(detail)[:200],
                }
            )
            failed_count += 1
    return {
        "total": len(files),
        "ready": ready_count,
        "failed": failed_count,
        "items": items,
    }


@router.delete("/attachments/{attachment_id}")
async def delete_chat_attachment(
    attachment_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
):
    await attachment_service.delete_attachment(current_user["user_id"], attachment_id)
    return {"status": "deleted"}


@router.post("/stream")
async def chat_stream(
    body: ChatRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    user_id = current_user["user_id"]
    username = current_user["username"]
    await usage_quota_service.enforce_all_quotas(db, current_user)
    mode = "rag" if body.mode == "rag" else "agent"
    base_cfg = await config_service.get_effective_config(db)

    # Resolve existing conversation first (if any) so agent_id/runtime_config can be inherited
    existing_conv: Conversation | None = None
    if body.conversation_id and body.conversation_id.strip():
        existing_conv = (
            await db.execute(
                select(Conversation).where(
                    Conversation.id == body.conversation_id.strip(),
                    Conversation.user_id == user_id,
                )
            )
        ).scalar_one_or_none()

    regen_target_msg: Message | None = None
    regen_user_msg: Message | None = None
    if body.regenerate_message_id:
        regen_target_msg = (
            await db.execute(
                select(Message).where(
                    Message.id == body.regenerate_message_id,
                    Message.user_id == user_id,
                    Message.role == "assistant",
                )
            )
        ).scalar_one_or_none()
        if not regen_target_msg:
            raise NotFoundError("待重新生成的消息不存在")
        if existing_conv is None or existing_conv.id != regen_target_msg.conversation_id:
            existing_conv = (
                await db.execute(
                    select(Conversation).where(
                        Conversation.id == regen_target_msg.conversation_id,
                        Conversation.user_id == user_id,
                    )
                )
            ).scalar_one_or_none()
        if not existing_conv:
            raise NotFoundError("所属对话不存在")
        regen_user_msg = (
            await db.execute(
                select(Message)
                .where(
                    Message.conversation_id == existing_conv.id,
                    Message.user_id == user_id,
                    Message.role == "user",
                    Message.id < regen_target_msg.id,
                )
                .order_by(desc(Message.id))
                .limit(1)
            )
        ).scalar_one_or_none()
        if not regen_user_msg and not body.message.strip():
            raise BadRequestError("未找到对应的用户提问")

    target_folder_id = (
        body.folder_id
        if body.folder_id is not None
        else (existing_conv.folder_id if existing_conv else None)
    )
    folder_default_agent_id: str | None = None
    if target_folder_id:
        f_obj = await folder_service.get_folder(db, target_folder_id, user_id=user_id)
        if f_obj:
            folder_default_agent_id = getattr(f_obj, "default_agent_id", None)

    user_prefs = await _load_user_preferences(db, user_id)
    pref_default_agent_id = (
        str(user_prefs.get("default_agent_id") or "").strip() or None
    )
    pref_default_model = str(user_prefs.get("default_model") or "").strip() or None

    requested_agent_id = (
        body.agent_id
        or (existing_conv.agent_id if existing_conv else None)
        or folder_default_agent_id
        or pref_default_agent_id
    )
    active_agent = await agent_service.resolve_agent_for_user(
        db, current_user, requested_agent_id, fallback_to_default=True
    )
    cfg, allowed_kb_ids, agent_meta = await agent_service.resolve_agent_runtime_config(
        db,
        base_cfg,
        active_agent,
        current_user,
        requested_kb_ids=body.kb_ids or None,
    )

    conv_rc = (
        existing_conv.runtime_config
        if existing_conv and isinstance(getattr(existing_conv, "runtime_config", None), dict)
        else {}
    )
    cfg, _effective_rc = chat_service.apply_runtime_overrides(cfg, conv_rc, body.runtime_overrides)
    if pref_default_model and not _effective_rc.get("model"):
        cfg["llm_model"] = pref_default_model
    personalization_prompt = profile_service.build_personalization_prompt(user_prefs)
    if personalization_prompt:
        cfg["user_personalization_prompt"] = personalization_prompt
    memory_auto_extract = bool(user_prefs.get("memory_auto_extract", True))
    api_key_service.ensure_api_key_model_allowed(current_user, str(cfg.get("llm_model") or ""))

    conv = await _ensure_conversation(
        db,
        user_id=user_id,
        conversation_id=(existing_conv.id if existing_conv else body.conversation_id),
        mode=mode,
        kb_ids=allowed_kb_ids,
        folder_id=body.folder_id,
        agent_id=active_agent.id if active_agent else None,
        prompt_id=body.prompt_id,
    )

    if regen_target_msg is not None:
        old_thread = make_thread_id(conv.id, int(getattr(conv, "checkpoint_epoch", 0) or 0))
        conv.checkpoint_epoch = int(getattr(conv, "checkpoint_epoch", 0) or 0) + 1
        await db.commit()
        await db.refresh(conv)
        try:
            await clear_thread_state(old_thread)
        except Exception:
            pass

    thread_id = make_thread_id(conv.id, int(getattr(conv, "checkpoint_epoch", 0) or 0))
    cfg = await _apply_folder_context(db, user_id, conv, cfg)
    cfg, applied_prompt_id, applied_prompt_name = await _apply_prompt_context(
        db,
        current_user,
        conv,
        cfg,
        explicit_prompt_id=body.prompt_id,
        variable_values=body.prompt_variables,
    )
    cfg = await _apply_canvas_context(db, user_id, conv.id, cfg, body.canvas_artifact_id)
    cfg = await _apply_workspace_policies(db, user_id, cfg)

    current_attachments = (
        await attachment_service.load_attachments(user_id, body.attachment_ids)
        if body.attachment_ids
        else []
    )
    if regen_target_msg is not None:
        effective_message = body.message.strip() or (regen_user_msg.content if regen_user_msg else "")
    else:
        effective_message = body.message.strip() or (
            "请解析并解读我上传的文件夹内容，梳理结构与核心要点。"
            if len(current_attachments) > 1
            else "请解析并解读我上传的文件内容，提炼核心要点。"
        )
    if current_attachments:
        await attachment_service.remember_conversation_attachments(
            user_id, conv.id, [str(a["id"]) for a in current_attachments]
        )

    enable_memory = bool(cfg.get("enable_memory", True))
    memory_context = (
        await memory_service.build_memory_context(db, user_id, conv.id) if enable_memory else ""
    )
    if regen_target_msg is not None and regen_user_msg is not None:
        hist_rows = (
            await db.execute(
                select(Message)
                .where(
                    Message.conversation_id == conv.id,
                    Message.user_id == user_id,
                    Message.id < regen_user_msg.id,
                )
                .order_by(desc(Message.id))
                .limit(8)
            )
        ).scalars().all()
        recent_history = [{"role": m.role, "content": m.content} for m in reversed(hist_rows)]
        user_msg_id: int | None = regen_user_msg.id
    else:
        recent_history = await memory_service.get_recent_history(db, conv.id, user_id, limit=8)
        user_msg = Message(
            conversation_id=conv.id,
            user_id=user_id,
            role="user",
            content=effective_message,
            sources=attachment_service.to_message_attachment_meta(current_attachments),
        )
        db.add(user_msg)
        await db.commit()
        await db.refresh(user_msg)
        user_msg_id = user_msg.id

    has_live_llm = bool(str(cfg.get("llm_api_key") or "").strip()) or (
        str(cfg.get("llm_provider") or "").lower() == "ollama"
    )
    if current_attachments:
        attachments_for_turn = current_attachments
    elif mode == "rag" or not has_live_llm or not bool(cfg.get("enable_checkpointer", True)):
        attachments_for_turn = await attachment_service.load_conversation_attachments(
            user_id, conv.id
        )
    else:
        attachments_for_turn = []

    att_context, att_images, att_sources = attachment_service.build_attachment_prompt_payload(
        attachments_for_turn
    )
    regen_msg_db_id = regen_target_msg.id if regen_target_msg is not None else None
    resolved_agent_id = agent_meta.get("agent_id")
    resolved_agent_name = str(agent_meta.get("agent_name") or "")

    async def _gen() -> AsyncGenerator[str, None]:
        run_id = str(uuid.uuid4())
        active_model = str(cfg.get("llm_model") or ("gpt-4.1" if mode == "agent" else "gpt-4.1-mini"))
        yield _sse(
            "meta",
            {
                "conversation_id": conv.id,
                "run_id": run_id,
                "model": active_model,
                "mode": mode,
                "kb_ids": allowed_kb_ids,
                "folder_id": conv.folder_id,
                "folder_instructions_applied": bool(cfg.get("folder_system_prompt")),
                "agent_id": resolved_agent_id,
                "agent_name": resolved_agent_name,
                "agent_version": agent_meta.get("agent_version"),
                "prompt_id": applied_prompt_id,
                "prompt_name": applied_prompt_name or None,
                "thread_id": thread_id,
            },
        )
        summary: dict[str, Any] = {
            "answer": "",
            "reasoning": "",
            "sources": [],
            "steps": [],
            "interrupted": False,
            "pending_approval": None,
            "usage": {},
        }
        partial_sink: dict[str, Any] = {}
        error_msg = ""
        persisted_stopped = False

        async def _persist_stopped_partial() -> None:
            nonlocal persisted_stopped
            if persisted_stopped:
                return
            persisted_stopped = True
            partial_answer = str(partial_sink.get("answer") or "").strip()
            partial_reasoning = str(partial_sink.get("reasoning") or "")
            partial_sources = list(partial_sink.get("sources") or [])
            partial_steps = list(partial_sink.get("steps") or [])
            partial_usage = dict(partial_sink.get("usage") or {})
            try:
                async with AsyncSessionLocal() as stop_db:
                    trace_id = await audit_service.record_llm_usage(
                        stop_db,
                        user_id=user_id,
                        username=username,
                        conversation_id=conv.id,
                        agent_id=resolved_agent_id,
                        prompt_id=applied_prompt_id or body.prompt_id,
                        api_key_id=current_user.get("api_key_id"),
                        mode=mode,
                        provider=str(cfg.get("llm_provider") or ""),
                        model=active_model,
                        prompt_tokens=int(partial_usage.get("prompt_tokens") or 0),
                        completion_tokens=int(partial_usage.get("completion_tokens") or 0),
                        total_tokens=int(partial_usage.get("total_tokens") or 0),
                        ttft_ms=int(partial_usage.get("ttft_ms") or 0),
                        latency_ms=int(partial_usage.get("latency_ms") or 0),
                        tool_calls_count=int(partial_usage.get("tool_calls_count") or 0),
                        status="stopped",
                        query_preview=effective_message[:280],
                        response_preview=partial_answer[:600],
                    )
                    if regen_msg_db_id is not None:
                        target = (
                            await stop_db.execute(
                                select(Message).where(
                                    Message.id == regen_msg_db_id, Message.user_id == user_id
                                )
                            )
                        ).scalar_one_or_none()
                        if target:
                            variant = chat_service.build_variant_snapshot(
                                content=partial_answer or "已停止生成",
                                model=active_model,
                                agent_id=resolved_agent_id,
                                agent_name=resolved_agent_name,
                                reasoning=partial_reasoning,
                                sources=partial_sources,
                                steps=partial_steps,
                                usage=partial_usage,
                                trace_id=trace_id,
                                status="stopped",
                            )
                            chat_service.append_message_variant(target, variant)
                            await stop_db.commit()
                    else:
                        stop_db.add(
                            Message(
                                conversation_id=conv.id,
                                user_id=user_id,
                                role="assistant",
                                agent_id=resolved_agent_id,
                                agent_name=resolved_agent_name,
                                model=active_model,
                                trace_id=trace_id,
                                status="stopped",
                                content=partial_answer or "已停止生成",
                                reasoning=partial_reasoning,
                                sources=partial_sources,
                                steps=partial_steps,
                                usage=partial_usage,
                            )
                        )
                        await stop_db.commit()
            except Exception as exc:
                logger.debug("persist_stopped_partial_failed", error=str(exc)[:120])

        try:
            async with AsyncSessionLocal() as stream_db:
                if not has_live_llm:
                    import time

                    t0 = time.perf_counter()
                    if attachments_for_turn:
                        sources_out = list(att_sources)
                        reply_text = attachment_service.build_offline_attachment_reply(
                            effective_message, attachments_for_turn
                        )
                        first_step_name = "Chat Attachment Parser"
                        first_step_kind = "parser"
                        first_step_meta = f"已解析 {len(attachments_for_turn)} 个临时附件"
                        yield _sse("status", {"phase": "parser", "label": "正在解析临时附件..."})
                    else:
                        yield _sse("status", {"phase": "retrieving", "label": "正在检索企业知识库..."})
                        hits = await retrieval_service.retrieve(
                            stream_db,
                            query=effective_message,
                            allowed_kb_ids=allowed_kb_ids,
                            mode="keyword",
                            top_k=4,
                            use_rerank=False,
                            cfg=cfg,
                        )
                        sources_out = [
                            {
                                "index": idx + 1,
                                "source_type": "kb",
                                "source": h["source"],
                                "kb_id": h.get("kb_id"),
                                "kb_name": h["kb_name"],
                                "doc_id": h.get("doc_id"),
                                "chunk_index": h["chunk_index"],
                                "score": round(
                                    max(float(h.get("lex_score") or 0.0), float(h.get("score") or 0.0)),
                                    3,
                                ),
                                "vec_score": float(h.get("vec_score") or 0.0),
                                "lex_score": float(h.get("lex_score") or 0.0),
                                "rrf_score": float(h.get("rrf_score") or 0.0),
                                "rerank_score": h.get("rerank_score"),
                                "match_type": h.get("match_type") or "keyword",
                                "content": h["content"],
                            }
                            for idx, h in enumerate(hits)
                        ]
                        if sources_out:
                            top = sources_out[0]
                            if mode == "rag":
                                reply_text = (
                                    f"已通过知识库检索命中 {len(sources_out)} 条相关切片 [1]：\n\n"
                                    f"{top['content']}\n\n"
                                    f"来源：**{top['source']}**（切片 #{top['chunk_index']}）。"
                                )
                            else:
                                reply_text = (
                                    f"已结合企业知识库完成检索与梳理（未配置外部 LLM API Key，当前以检索摘要模式响应）[1]：\n\n"
                                    f"- **核心依据**：{top['content']}\n"
                                    f"- **参考文档**：{top['source']}（命中 {len(sources_out)} 条切片）\n"
                                    f"- 你可点击下方「转入画布协作编辑」，将此段内容追加到右侧协作文档。"
                                )
                        else:
                            reply_text = (
                                f"已收到你的问题：「{effective_message[:120]}」。当前未配置外部 LLM API Key，"
                                f"且知识库中未匹配到高相关关键词切片，可前往「知识库存储」上传文档或「系统设置」配置模型密钥。"
                            )
                        first_step_name = "pgvector Hybrid Search (keyword fallback)"
                        first_step_kind = "retrieval"
                        first_step_meta = f"命中 {len(sources_out)} 条切片"
                    if sources_out:
                        partial_sink["sources"] = list(sources_out)
                        yield _sse("sources", sources_out)
                    yield _sse("status", {"phase": "generating", "label": "正在生成回复..."})
                    ttft_ms = max(25, int((time.perf_counter() - t0) * 1000) + 45)
                    acc = ""
                    for i in range(0, len(reply_text), 12):
                        chunk_txt = reply_text[i : i + 12]
                        acc += chunk_txt
                        partial_sink["answer"] = acc
                        yield _sse("token", chunk_txt)
                        await asyncio.sleep(0.015)
                    latency_ms = max(ttft_ms + 80, int((time.perf_counter() - t0) * 1000) + 120)
                    p_tok = max(24, len(effective_message) * 2)
                    c_tok = max(48, len(reply_text) * 2)
                    summary = {
                        "answer": reply_text,
                        "reasoning": "",
                        "sources": sources_out,
                        "steps": [
                            {
                                "name": first_step_name,
                                "kind": first_step_kind,
                                "source": first_step_kind,
                                "start_ms": 0,
                                "duration_ms": max(15, ttft_ms - 25),
                                "meta": first_step_meta,
                            },
                            {
                                "name": f"Response Stream ({active_model})",
                                "kind": "llm",
                                "source": "llm",
                                "start_ms": ttft_ms,
                                "duration_ms": max(40, latency_ms - ttft_ms),
                                "meta": f"{c_tok} completion tokens",
                            },
                        ],
                        "interrupted": False,
                        "pending_approval": None,
                        "usage": {
                            "prompt_tokens": p_tok,
                            "completion_tokens": c_tok,
                            "total_tokens": p_tok + c_tok,
                            "ttft_ms": ttft_ms,
                            "latency_ms": latency_ms,
                            "tool_calls_count": 1 if sources_out else 0,
                        },
                    }
                    partial_sink.update(summary)
                else:
                    source_gen = (
                        agent_graph.stream_rag_turn(
                            stream_db,
                            query=effective_message,
                            cfg=cfg,
                            allowed_kb_ids=allowed_kb_ids,
                            memory_context=memory_context,
                            recent_history=recent_history,
                            attachment_context=att_context,
                            attachment_images=att_images,
                            attachment_sources=att_sources,
                            partial_sink=partial_sink,
                        )
                        if mode == "rag"
                        else agent_graph.stream_agent_turn(
                            stream_db,
                            query=effective_message,
                            conversation_id=conv.id,
                            cfg=cfg,
                            allowed_kb_ids=allowed_kb_ids,
                            memory_context=memory_context,
                            recent_history=recent_history,
                            attachment_context=att_context,
                            attachment_images=att_images,
                            attachment_sources=att_sources,
                            thread_id=thread_id,
                            partial_sink=partial_sink,
                        )
                    )
                    async for ev, data in source_gen:
                        if ev == "_summary":
                            summary = data
                        else:
                            yield _sse(ev, data)
        except asyncio.CancelledError:
            await asyncio.shield(_persist_stopped_partial())
            raise
        except GeneratorExit:
            try:
                asyncio.get_running_loop().create_task(_persist_stopped_partial())
            except RuntimeError:
                pass
            return
        except Exception as exc:
            error_msg = str(exc)[:300]
            logger.exception("chat_stream_error", error=error_msg)
            yield _sse("error", {"message": f"处理请求出错: {error_msg}"})

        usage = summary.get("usage") or {}
        if usage:
            yield _sse("usage", usage)

        is_interrupted = bool(summary.get("interrupted"))
        followups: list[str] = []
        if not is_interrupted and not error_msg and (summary.get("answer") or "").strip():
            followups = await chat_service.generate_followups(
                cfg,
                query=effective_message,
                answer=str(summary.get("answer") or ""),
                sources=summary.get("sources") or [],
            )
            if followups:
                yield _sse("followups", followups)

        assistant_msg_id: int | None = None
        variants_count = 0
        active_variant_index = 0
        trace_id: str | None = None
        msg_status = (
            "error" if error_msg else ("waiting_approval" if is_interrupted else "done")
        )
        msg_content = (
            summary.get("answer")
            or (f"[处理出错] {error_msg}" if error_msg else "")
        )
        pending_approval = summary.get("pending_approval") if is_interrupted else None

        async with AsyncSessionLocal() as save_db:
            trace_id = await audit_service.record_llm_usage(
                save_db,
                user_id=user_id,
                username=username,
                conversation_id=conv.id,
                agent_id=resolved_agent_id,
                prompt_id=applied_prompt_id or body.prompt_id,
                api_key_id=current_user.get("api_key_id"),
                mode=mode,
                provider=str(cfg.get("llm_provider") or ""),
                model=active_model,
                prompt_tokens=int(usage.get("prompt_tokens") or 0),
                completion_tokens=int(usage.get("completion_tokens") or 0),
                total_tokens=int(usage.get("total_tokens") or 0),
                ttft_ms=int(usage.get("ttft_ms") or 0),
                latency_ms=int(usage.get("latency_ms") or 0),
                tool_calls_count=int(usage.get("tool_calls_count") or 0),
                status="error" if error_msg else ("interrupted" if is_interrupted else "ok"),
                error_message=error_msg,
                query_preview=effective_message[:280],
                response_preview=(summary.get("answer") or "")[:600],
                trace_detail={
                    "agent_id": resolved_agent_id,
                    "agent_name": resolved_agent_name,
                    "agent_version": agent_meta.get("agent_version"),
                    "spans": summary.get("steps") or [],
                    "sources": [
                        {
                            "source": str(s.get("source") or ""),
                            "source_type": str(s.get("source_type") or "kb"),
                            "kb_name": str(s.get("kb_name") or ""),
                            "url": str(s.get("url") or ""),
                            "chunk_index": s.get("chunk_index", 0),
                            "score": s.get("score", 0),
                            "content": str(s.get("content") or "")[:220],
                        }
                        if isinstance(s, dict)
                        else {"source": str(s)}
                        for s in (summary.get("sources") or [])
                    ],
                },
            )

            if is_interrupted or msg_content or error_msg:
                if regen_msg_db_id is not None:
                    target = (
                        await save_db.execute(
                            select(Message).where(
                                Message.id == regen_msg_db_id, Message.user_id == user_id
                            )
                        )
                    ).scalar_one_or_none()
                    if target:
                        new_var = chat_service.build_variant_snapshot(
                            content=msg_content,
                            model=active_model,
                            agent_id=resolved_agent_id,
                            agent_name=resolved_agent_name,
                            reasoning=summary.get("reasoning") or "",
                            sources=summary.get("sources") or [],
                            steps=summary.get("steps") or [],
                            usage=usage,
                            trace_id=trace_id,
                            status=msg_status,
                        )
                        all_vars = chat_service.append_message_variant(target, new_var)
                        target.pending_approval = pending_approval
                        target.followups = followups
                        await save_db.commit()
                        await save_db.refresh(target)
                        assistant_msg_id = target.id
                        variants_count = len(all_vars)
                        active_variant_index = target.active_variant_index
                else:
                    amsg = Message(
                        conversation_id=conv.id,
                        user_id=user_id,
                        role="assistant",
                        agent_id=resolved_agent_id,
                        agent_name=resolved_agent_name,
                        model=active_model,
                        trace_id=trace_id,
                        status=msg_status,
                        content=msg_content,
                        reasoning=summary.get("reasoning") or "",
                        sources=summary.get("sources") or [],
                        steps=summary.get("steps") or [],
                        pending_approval=pending_approval,
                        followups=followups,
                        usage=usage,
                    )
                    save_db.add(amsg)
                    await save_db.commit()
                    await save_db.refresh(amsg)
                    assistant_msg_id = amsg.id

        yield _sse(
            "saved_msg_ids",
            {
                "user_msg_id": user_msg_id,
                "assistant_msg_id": assistant_msg_id,
                "trace_id": trace_id,
                "variants_count": variants_count,
                "active_variant_index": active_variant_index,
            },
        )
        if enable_memory and memory_auto_extract and not is_interrupted and summary.get("answer"):
            await _enqueue_memory_task(user_id, conv.id, effective_message, summary["answer"])
        yield _sse("done", conv.id)

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/conversations/{conv_id}/resume")
async def resume_chat_stream(
    conv_id: str,
    body: ResumeChatRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    user_id = current_user["user_id"]
    username = current_user["username"]
    conv = (
        await db.execute(
            select(Conversation).where(Conversation.id == conv_id, Conversation.user_id == user_id)
        )
    ).scalar_one_or_none()
    if not conv:
        raise NotFoundError("对话不存在")

    target_msg: Message | None = None
    if body.message_id:
        target_msg = (
            await db.execute(
                select(Message).where(
                    Message.id == body.message_id,
                    Message.conversation_id == conv_id,
                    Message.user_id == user_id,
                )
            )
        ).scalar_one_or_none()
    if target_msg is None:
        target_msg = (
            await db.execute(
                select(Message)
                .where(
                    Message.conversation_id == conv_id,
                    Message.user_id == user_id,
                    Message.status == "waiting_approval",
                )
                .order_by(desc(Message.id))
                .limit(1)
            )
        ).scalar_one_or_none()

    pending_info = (
        target_msg.pending_approval
        if target_msg and isinstance(target_msg.pending_approval, dict)
        else {}
    )
    resume_thread_id = str(pending_info.get("thread_id") or "") or make_thread_id(
        conv.id, int(getattr(conv, "checkpoint_epoch", 0) or 0)
    )
    target_msg_id = target_msg.id if target_msg else None

    base_cfg = await config_service.get_effective_config(db)
    active_agent = await agent_service.resolve_agent_for_user(
        db, current_user, getattr(conv, "agent_id", None), fallback_to_default=True
    )
    cfg, allowed_kb_ids, agent_meta = await agent_service.resolve_agent_runtime_config(
        db,
        base_cfg,
        active_agent,
        current_user,
        requested_kb_ids=conv.kb_ids or None,
    )
    conv_rc = conv.runtime_config if isinstance(getattr(conv, "runtime_config", None), dict) else {}
    cfg, _ = chat_service.apply_runtime_overrides(cfg, conv_rc, None)
    cfg = await _apply_folder_context(db, user_id, conv, cfg)
    cfg = await _apply_workspace_policies(db, user_id, cfg)

    async def _gen() -> AsyncGenerator[str, None]:
        summary: dict[str, Any] = {
            "answer": "",
            "reasoning": "",
            "sources": [],
            "steps": [],
            "interrupted": False,
            "pending_approval": None,
            "usage": {},
        }
        error_msg = ""
        try:
            async with AsyncSessionLocal() as stream_db:
                async for ev, data in agent_graph.resume_agent_turn(
                    stream_db,
                    conversation_id=conv_id,
                    approved=body.approved,
                    reason=body.reason,
                    cfg=cfg,
                    allowed_kb_ids=allowed_kb_ids,
                    thread_id=resume_thread_id,
                ):
                    if ev == "_summary":
                        summary = data
                    else:
                        yield _sse(ev, data)
        except Exception as exc:
            error_msg = str(exc)[:300]
            yield _sse("error", {"message": error_msg})

        usage = summary.get("usage") or {}
        if usage:
            yield _sse("usage", usage)

        assistant_msg_id: int | None = None
        trace_id: str | None = None
        is_interrupted = bool(summary.get("interrupted"))
        async with AsyncSessionLocal() as save_db:
            trace_id = await audit_service.record_llm_usage(
                save_db,
                user_id=user_id,
                username=username,
                conversation_id=conv_id,
                agent_id=agent_meta.get("agent_id"),
                mode="agent_resume",
                provider=str(cfg.get("llm_provider") or ""),
                model=str(cfg.get("llm_model") or ""),
                prompt_tokens=int(usage.get("prompt_tokens") or 0),
                completion_tokens=int(usage.get("completion_tokens") or 0),
                total_tokens=int(usage.get("total_tokens") or 0),
                ttft_ms=int(usage.get("ttft_ms") or 0),
                latency_ms=int(usage.get("latency_ms") or 0),
                tool_calls_count=int(usage.get("tool_calls_count") or 0),
                status="error" if error_msg else ("interrupted" if is_interrupted else "ok"),
                error_message=error_msg,
                response_preview=(summary.get("answer") or "")[:600],
                trace_detail={
                    "agent_id": agent_meta.get("agent_id"),
                    "agent_name": agent_meta.get("agent_name"),
                    "spans": summary.get("steps") or [],
                },
            )
            tools_list = pending_info.get("tools") if isinstance(pending_info.get("tools"), list) else []
            tool_names = ", ".join(str(t.get("name") or "") for t in tools_list if isinstance(t, dict)) or "敏感工具调用"
            resolved_hitl = {
                "tool": tool_names,
                "title": "人工审批决议",
                "summary": f"工具调用：{tool_names}" + (f"（理由：{body.reason.strip()}）" if body.reason.strip() else ""),
                "payload": {
                    str(t.get("name") or f"tool_{i}"): json.dumps(t.get("args") or {}, ensure_ascii=False)[:180]
                    for i, t in enumerate(tools_list)
                    if isinstance(t, dict)
                },
                "status": "approved" if body.approved else "rejected",
                "reason": body.reason.strip(),
            }
            if target_msg_id is not None:
                db_msg = (
                    await save_db.execute(
                        select(Message).where(Message.id == target_msg_id, Message.user_id == user_id)
                    )
                ).scalar_one_or_none()
                if db_msg:
                    combined = (db_msg.content or "") + (summary.get("answer") or "")
                    if error_msg and not summary.get("answer"):
                        combined = f"{db_msg.content or ''}\n\n[恢复执行出错] {error_msg}".strip()
                    db_msg.content = combined
                    if summary.get("reasoning"):
                        db_msg.reasoning = (db_msg.reasoning or "") + str(summary.get("reasoning"))
                    if summary.get("sources"):
                        db_msg.sources = [*(db_msg.sources or []), *(summary.get("sources") or [])]
                    if summary.get("steps"):
                        db_msg.steps = [*(db_msg.steps or []), *(summary.get("steps") or [])]
                    db_msg.usage = usage or db_msg.usage
                    db_msg.trace_id = trace_id
                    db_msg.hitl = resolved_hitl
                    if is_interrupted:
                        db_msg.pending_approval = summary.get("pending_approval")
                        db_msg.status = "waiting_approval"
                    else:
                        db_msg.pending_approval = None
                        db_msg.status = "error" if error_msg else "done"
                    await save_db.commit()
                    await save_db.refresh(db_msg)
                    assistant_msg_id = db_msg.id
            elif summary.get("answer") or error_msg:
                amsg = Message(
                    conversation_id=conv_id,
                    user_id=user_id,
                    role="assistant",
                    agent_id=agent_meta.get("agent_id"),
                    agent_name=str(agent_meta.get("agent_name") or ""),
                    model=str(cfg.get("llm_model") or ""),
                    trace_id=trace_id,
                    status="error" if error_msg else ("waiting_approval" if is_interrupted else "done"),
                    content=summary.get("answer") or f"[恢复执行出错] {error_msg}",
                    reasoning=summary.get("reasoning") or "",
                    sources=summary.get("sources") or [],
                    steps=summary.get("steps") or [],
                    hitl=resolved_hitl,
                    pending_approval=summary.get("pending_approval") if is_interrupted else None,
                    usage=usage,
                )
                save_db.add(amsg)
                await save_db.commit()
                await save_db.refresh(amsg)
                assistant_msg_id = amsg.id
        yield _sse(
            "saved_msg_ids",
            {"user_msg_id": None, "assistant_msg_id": assistant_msg_id, "trace_id": trace_id},
        )
        yield _sse("done", conv_id)

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/simple")
async def chat_simple(
    body: ChatRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    user_id = current_user["user_id"]
    await usage_quota_service.enforce_all_quotas(db, current_user)
    mode = "rag" if body.mode == "rag" else "agent"
    base_cfg = await config_service.get_effective_config(db)
    existing_conv: Conversation | None = None
    if body.conversation_id and body.conversation_id.strip():
        existing_conv = (
            await db.execute(
                select(Conversation).where(
                    Conversation.id == body.conversation_id.strip(),
                    Conversation.user_id == user_id,
                )
            )
        ).scalar_one_or_none()
    target_folder_id = (
        body.folder_id
        if body.folder_id is not None
        else (existing_conv.folder_id if existing_conv else None)
    )
    folder_default_agent_id: str | None = None
    if target_folder_id:
        f_obj = await folder_service.get_folder(db, target_folder_id, user_id=user_id)
        if f_obj:
            folder_default_agent_id = getattr(f_obj, "default_agent_id", None)
    user_prefs = await _load_user_preferences(db, user_id)
    pref_default_agent_id = (
        str(user_prefs.get("default_agent_id") or "").strip() or None
    )
    pref_default_model = str(user_prefs.get("default_model") or "").strip() or None
    requested_agent_id = (
        body.agent_id
        or (existing_conv.agent_id if existing_conv else None)
        or folder_default_agent_id
        or pref_default_agent_id
    )
    active_agent = await agent_service.resolve_agent_for_user(
        db, current_user, requested_agent_id, fallback_to_default=True
    )
    cfg, allowed_kb_ids, agent_meta = await agent_service.resolve_agent_runtime_config(
        db,
        base_cfg,
        active_agent,
        current_user,
        requested_kb_ids=body.kb_ids or None,
    )
    conv_rc = (
        existing_conv.runtime_config
        if existing_conv and isinstance(getattr(existing_conv, "runtime_config", None), dict)
        else {}
    )
    cfg, _effective_rc = chat_service.apply_runtime_overrides(cfg, conv_rc, body.runtime_overrides)
    if pref_default_model and not _effective_rc.get("model"):
        cfg["llm_model"] = pref_default_model
    personalization_prompt = profile_service.build_personalization_prompt(user_prefs)
    if personalization_prompt:
        cfg["user_personalization_prompt"] = personalization_prompt
    api_key_service.ensure_api_key_model_allowed(current_user, str(cfg.get("llm_model") or ""))
    conv = await _ensure_conversation(
        db,
        user_id=user_id,
        conversation_id=body.conversation_id,
        mode=mode,
        kb_ids=allowed_kb_ids,
        folder_id=body.folder_id,
        agent_id=active_agent.id if active_agent else None,
        prompt_id=body.prompt_id,
    )
    cfg = await _apply_folder_context(db, user_id, conv, cfg)
    cfg, applied_prompt_id, applied_prompt_name = await _apply_prompt_context(
        db,
        current_user,
        conv,
        cfg,
        explicit_prompt_id=body.prompt_id,
        variable_values=body.prompt_variables,
    )
    cfg = await _apply_canvas_context(db, user_id, conv.id, cfg, body.canvas_artifact_id)
    cfg = await _apply_workspace_policies(db, user_id, cfg)
    current_attachments = (
        await attachment_service.load_attachments(user_id, body.attachment_ids)
        if body.attachment_ids
        else []
    )
    effective_message = body.message.strip() or (
        "请解析并解读我上传的文件夹内容，梳理结构与核心要点。"
        if len(current_attachments) > 1
        else "请解析并解读我上传的文件内容，提炼核心要点。"
    )
    if current_attachments:
        await attachment_service.remember_conversation_attachments(
            user_id, conv.id, [str(a["id"]) for a in current_attachments]
        )
    att_context, att_images, att_sources = attachment_service.build_attachment_prompt_payload(
        current_attachments
    )
    enable_memory = bool(cfg.get("enable_memory", True))
    memory_context = (
        await memory_service.build_memory_context(db, user_id, conv.id) if enable_memory else ""
    )
    recent_history = await memory_service.get_recent_history(db, conv.id, user_id, limit=8)

    db.add(
        Message(
            conversation_id=conv.id,
            user_id=user_id,
            role="user",
            content=effective_message,
            sources=attachment_service.to_message_attachment_meta(current_attachments),
        )
    )
    await db.commit()

    active_model = str(cfg.get("llm_model") or "")
    has_live_llm = bool(str(cfg.get("llm_api_key") or "").strip()) or (
        str(cfg.get("llm_provider") or "").lower() == "ollama"
    )
    if not has_live_llm:
        if current_attachments:
            reply_text = attachment_service.build_offline_attachment_reply(
                effective_message, current_attachments
            )
            sources_out = list(att_sources)
        else:
            hits = await retrieval_service.retrieve(
                db,
                query=effective_message,
                allowed_kb_ids=allowed_kb_ids,
                mode="keyword",
                top_k=4,
                use_rerank=False,
                cfg=cfg,
            )
            sources_out = [{**h, "source_type": h.get("source_type") or "kb"} for h in hits]
            prompt_note = (
                f"（已应用提示词模板「{applied_prompt_name}」）" if applied_prompt_name else ""
            )
            reply_text = (
                f"{prompt_note}已检索命中 {len(hits)} 条相关切片：\n\n{hits[0]['content']}"
                if hits
                else f"{prompt_note}已收到问题：「{effective_message[:120]}」。当前未配置外部 LLM 密钥。"
            )
        p_tok = max(16, len(effective_message))
        c_tok = max(24, len(reply_text))
        res = {
            "conversation_id": conv.id,
            "prompt_id": applied_prompt_id,
            "prompt_name": applied_prompt_name or None,
            "answer": reply_text,
            "sources": sources_out,
            "steps": [],
            "usage": {
                "prompt_tokens": p_tok,
                "completion_tokens": c_tok,
                "total_tokens": p_tok + c_tok,
                "ttft_ms": 0,
                "latency_ms": 0,
                "tool_calls_count": 0,
            },
        }
    else:
        res = await agent_graph.run_simple_chat(
            db,
            query=effective_message,
            conversation_id=conv.id,
            cfg=cfg,
            mode=mode,
            allowed_kb_ids=allowed_kb_ids,
            memory_context=memory_context,
            recent_history=recent_history,
            attachment_context=att_context,
            attachment_images=att_images,
            attachment_sources=att_sources,
        )
        res["prompt_id"] = applied_prompt_id
        res["prompt_name"] = applied_prompt_name or None
    usage = res.get("usage") or {}
    trace_id = await audit_service.record_llm_usage(
        db,
        user_id=user_id,
        username=current_user.get("username", ""),
        conversation_id=conv.id,
        agent_id=agent_meta.get("agent_id"),
        prompt_id=applied_prompt_id or body.prompt_id,
        api_key_id=current_user.get("api_key_id"),
        mode=mode,
        provider=str(cfg.get("llm_provider") or ""),
        model=active_model,
        prompt_tokens=int(usage.get("prompt_tokens") or 0),
        completion_tokens=int(usage.get("completion_tokens") or 0),
        total_tokens=int(usage.get("total_tokens") or 0),
        ttft_ms=int(usage.get("ttft_ms") or 0),
        latency_ms=int(usage.get("latency_ms") or 0),
        tool_calls_count=int(usage.get("tool_calls_count") or 0),
        status="ok",
        query_preview=effective_message[:280],
        response_preview=(res.get("answer") or "")[:600],
        trace_detail={
            "agent_id": agent_meta.get("agent_id"),
            "agent_name": agent_meta.get("agent_name"),
            "prompt_id": applied_prompt_id,
            "prompt_name": applied_prompt_name or None,
            "spans": res.get("steps") or [],
        },
    )
    amsg = Message(
        conversation_id=conv.id,
        user_id=user_id,
        role="assistant",
        agent_id=agent_meta.get("agent_id"),
        agent_name=str(agent_meta.get("agent_name") or ""),
        model=active_model,
        trace_id=trace_id,
        status="done",
        content=res["answer"],
        sources=res["sources"],
        steps=res["steps"],
        usage=usage,
    )
    db.add(amsg)
    await db.commit()
    res["trace_id"] = trace_id
    return res


@router.post("/title")
async def generate_title(
    body: TitleRequest,
    _user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    cfg = await config_service.get_effective_config(db)
    fallback = body.message.strip().splitlines()[0][:24] or "新对话"
    if not cfg.get("llm_api_key") and cfg.get("llm_provider") != "ollama":
        return {"title": fallback}
    try:
        llm = build_chat_model(cfg, streaming=False)
        resp = await llm.ainvoke(
            [
                SystemMessage(content="请为下面的对话生成一个简短的中文标题（不超过16个字，不要引号或标点）。"),
                HumanMessage(content=body.message[:1000]),
            ]
        )
        title = str(resp.content).strip().strip("\"'《》")[:40]
        return {"title": title or fallback}
    except Exception:
        return {"title": fallback}


@router.get("/suggestions")
async def get_suggestions(
    kb_ids: str | None = Query(None),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    requested = [k.strip() for k in (kb_ids or "").split(",") if k.strip()] or None
    allowed = await retrieval_service.get_allowed_kb_ids(
        db, current_user, requested, admin_bypass=False
    )
    if not allowed:
        return {"suggestions": []}
    rows = (
        await db.execute(
            select(Document.id, Document.filename, KnowledgeBase.name)
            .join(KnowledgeBase, KnowledgeBase.id == Document.kb_id)
            .where(Document.kb_id.in_(allowed), Document.status == "ready")
            .order_by(Document.created_at.desc())
            .limit(4)
        )
    ).all()
    suggestions = [
        {
            "id": str(doc_id),
            "title": filename,
            "question": f"请总结《{filename}》的核心要点和关键规则。",
            "source": kb_name,
        }
        for doc_id, filename, kb_name in rows
    ]
    return {"suggestions": suggestions}


def _extract_snippet(content: str, needle: str, max_len: int = 120) -> str:
    text = (content or "").replace("\n", " ").strip()
    if not text:
        return ""
    idx = text.lower().find(needle.lower())
    if idx < 0:
        return text[:max_len] + ("..." if len(text) > max_len else "")
    half = max(20, (max_len - len(needle)) // 2)
    start = max(0, idx - half)
    end = min(len(text), idx + len(needle) + half)
    prefix = "..." if start > 0 else ""
    suffix = "..." if end < len(text) else ""
    return f"{prefix}{text[start:end]}{suffix}"


@router.get("/search")
async def search_conversations(
    q: str = Query(..., min_length=1, max_length=200),
    folder_id: str | None = Query(None),
    include_archived: bool = Query(False),
    limit: int = Query(20, ge=1, le=50),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    needle = q.strip()
    if not needle:
        return {"items": []}
    user_id = current_user["user_id"]
    pattern = f"%{needle}%"

    folders = (
        await db.execute(
            select(ConversationFolder.id, ConversationFolder.name).where(
                ConversationFolder.user_id == user_id
            )
        )
    ).all()
    folder_name_map = {str(fid): str(fname) for fid, fname in folders}

    conv_filters = [Conversation.user_id == user_id]
    if not include_archived:
        conv_filters.append(Conversation.is_archived.is_(False))
    if folder_id == "__uncategorized":
        conv_filters.append(Conversation.folder_id.is_(None))
    elif folder_id:
        conv_filters.append(Conversation.folder_id == folder_id)

    title_rows = (
        await db.execute(
            select(Conversation)
            .where(*conv_filters, Conversation.title.ilike(pattern))
            .order_by(desc(Conversation.is_pinned), desc(Conversation.updated_at))
            .limit(limit)
        )
    ).scalars().all()

    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for c in title_rows:
        seen.add(c.id)
        items.append(
            {
                "conversation_id": c.id,
                "title": c.title,
                "folder_id": c.folder_id,
                "folder_name": folder_name_map.get(c.folder_id or "", "") if c.folder_id else "",
                "is_pinned": bool(c.is_pinned),
                "is_archived": bool(c.is_archived),
                "match_type": "title",
                "snippet": c.title,
                "matched_role": "",
                "updated_at": c.updated_at.isoformat() if c.updated_at else "",
            }
        )

    if len(items) < limit:
        msg_rows = (
            await db.execute(
                select(Message, Conversation)
                .join(Conversation, Conversation.id == Message.conversation_id)
                .where(
                    *conv_filters,
                    Message.user_id == user_id,
                    Message.content.ilike(pattern),
                )
                .order_by(desc(Conversation.updated_at), desc(Message.id))
                .limit(limit * 4)
            )
        ).all()
        for m, c in msg_rows:
            if c.id in seen:
                continue
            seen.add(c.id)
            items.append(
                {
                    "conversation_id": c.id,
                    "title": c.title,
                    "folder_id": c.folder_id,
                    "folder_name": folder_name_map.get(c.folder_id or "", "")
                    if c.folder_id
                    else "",
                    "is_pinned": bool(c.is_pinned),
                    "is_archived": bool(c.is_archived),
                    "match_type": "message",
                    "snippet": _extract_snippet(m.content, needle),
                    "matched_role": m.role,
                    "updated_at": c.updated_at.isoformat() if c.updated_at else "",
                }
            )
            if len(items) >= limit:
                break

    return {"items": items}


@router.get("/conversations")
async def list_conversations(
    folder_id: str | None = Query(None),
    archived: str = Query("active", pattern="^(active|archived|all)$"),
    q: str = Query(""),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    user_id = current_user["user_id"]
    stmt = select(Conversation).where(Conversation.user_id == user_id)
    if archived == "active":
        stmt = stmt.where(Conversation.is_archived.is_(False))
    elif archived == "archived":
        stmt = stmt.where(Conversation.is_archived.is_(True))

    if folder_id == "__uncategorized":
        stmt = stmt.where(Conversation.folder_id.is_(None))
    elif folder_id:
        stmt = stmt.where(Conversation.folder_id == folder_id)

    needle = q.strip()
    if needle:
        pattern = f"%{needle}%"
        msg_sub = (
            select(Message.conversation_id)
            .where(Message.user_id == user_id, Message.content.ilike(pattern))
            .distinct()
        )
        stmt = stmt.where(or_(Conversation.title.ilike(pattern), Conversation.id.in_(msg_sub)))

    rows = (
        await db.execute(stmt.order_by(desc(Conversation.is_pinned), desc(Conversation.updated_at)))
    ).scalars().all()

    conv_ids = [c.id for c in rows]
    msg_counts: dict[str, int] = {}
    if conv_ids:
        cnt_rows = (
            await db.execute(
                select(Message.conversation_id, func.count(Message.id))
                .where(Message.user_id == user_id, Message.conversation_id.in_(conv_ids))
                .group_by(Message.conversation_id)
            )
        ).all()
        msg_counts = {str(cid): int(cnt or 0) for cid, cnt in cnt_rows}

    archived_count = int(
        (
            await db.execute(
                select(func.count(Conversation.id)).where(
                    Conversation.user_id == user_id,
                    Conversation.is_archived.is_(True),
                )
            )
        ).scalar_one()
        or 0
    )

    return {
        "conversations": [
            _serialize_conversation_summary(c, msg_counts.get(c.id, 0)) for c in rows
        ],
        "archived_count": archived_count,
    }


@router.post("/conversations", status_code=201)
async def create_conversation(
    body: CreateConversationRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    user_id = current_user["user_id"]
    clean_folder_id = (body.folder_id or "").strip() or None
    folder: ConversationFolder | None = None
    if clean_folder_id:
        folder = await folder_service.get_folder(db, clean_folder_id, user_id=user_id)
        if not folder:
            raise NotFoundError("目标文件夹不存在")

    if body.mode is not None:
        resolved_mode = "rag" if body.mode == "rag" else "agent"
    elif folder and folder.default_mode in ("agent", "rag"):
        resolved_mode = folder.default_mode
    else:
        resolved_mode = "agent"

    requested_agent_id = (
        body.agent_id
        or (getattr(folder, "default_agent_id", None) if folder else None)
    )
    active_agent = await agent_service.resolve_agent_for_user(
        db, current_user, requested_agent_id, fallback_to_default=True
    )
    resolved_agent_id = active_agent.id if active_agent else None

    clean_prompt_id = (body.prompt_id or "").strip() or None
    bound_prompt: PromptTemplate | None = None
    if clean_prompt_id:
        p_row = (
            await db.execute(select(PromptTemplate).where(PromptTemplate.id == clean_prompt_id))
        ).scalar_one_or_none()
        if not p_row or not prompt_service.can_user_read_prompt(p_row, current_user):
            raise NotFoundError("目标提示词模板不存在或无权使用")
        bound_prompt = p_row

    if body.kb_ids is not None:
        resolved_kb_ids = list(body.kb_ids)
    elif (
        bound_prompt
        and isinstance(bound_prompt.default_kb_ids, list)
        and bound_prompt.default_kb_ids
    ):
        resolved_kb_ids = await retrieval_service.get_allowed_kb_ids(
            db, current_user, list(bound_prompt.default_kb_ids), admin_bypass=False
        )
    elif folder and isinstance(folder.default_kb_ids, list) and folder.default_kb_ids:
        resolved_kb_ids = await retrieval_service.get_allowed_kb_ids(
            db, current_user, list(folder.default_kb_ids), admin_bypass=False
        )
    elif active_agent and isinstance(active_agent.kb_ids, list) and active_agent.kb_ids:
        resolved_kb_ids = await retrieval_service.get_allowed_kb_ids(
            db, current_user, list(active_agent.kb_ids), admin_bypass=False
        )
    else:
        resolved_kb_ids = []

    conv = Conversation(
        id=str(uuid.uuid4()),
        user_id=user_id,
        folder_id=clean_folder_id,
        agent_id=resolved_agent_id,
        prompt_id=clean_prompt_id,
        title=(body.title or (f"调试 · {bound_prompt.name}" if bound_prompt else "新对话")).strip()[
            :200
        ],
        mode=resolved_mode,
        kb_ids=resolved_kb_ids,
        runtime_config=chat_service.normalize_runtime_config(body.runtime_config),
    )
    db.add(conv)
    await db.flush()

    if body.create_artifact:
        art_id = str(uuid.uuid4())
        initial_html = (
            "<h2>新建协作文档</h2>"
            "<p>在左侧提问或点击 AI 回复下的「转入画布协作编辑」按钮即可在此编辑并保存版本快照。</p>"
        )
        db.add(
            Artifact(
                id=art_id,
                user_id=user_id,
                conversation_id=conv.id,
                title="新建协作文档",
                content_html=initial_html,
                content_markdown="",
                active_version=1,
            )
        )
        await db.flush()
        db.add(
            ArtifactVersion(
                artifact_id=art_id,
                version=1,
                label="v1 · 初始空白稿",
                author=current_user.get("display_name") or current_user.get("username") or "",
                content_html=initial_html,
                content_markdown="",
            )
        )

    await db.commit()
    await db.refresh(conv)
    return _serialize_conversation_summary(conv, 0)


@router.post("/conversations/bulk-action")
async def bulk_action_conversations(
    body: BulkConversationActionRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    user_id = current_user["user_id"]
    target_ids = [cid.strip() for cid in body.conversation_ids if cid and cid.strip()]
    if not target_ids:
        raise BadRequestError("请选择至少一个对话")

    owned_ids = [
        str(cid)
        for cid in (
            await db.execute(
                select(Conversation.id).where(
                    Conversation.user_id == user_id,
                    Conversation.id.in_(target_ids),
                )
            )
        ).scalars().all()
    ]
    if not owned_ids:
        return {"status": "ok", "action": body.action, "affected": 0, "folder_id": body.folder_id}

    now = datetime.now(UTC)
    resolved_folder_id: str | None = None
    if body.action == "move":
        resolved_folder_id = (body.folder_id or "").strip() or None
        if resolved_folder_id:
            folder = await folder_service.get_folder(db, resolved_folder_id, user_id=user_id)
            if not folder:
                raise NotFoundError("目标文件夹不存在")
        await db.execute(
            update(Conversation)
            .where(Conversation.user_id == user_id, Conversation.id.in_(owned_ids))
            .values(folder_id=resolved_folder_id, updated_at=now)
        )
    elif body.action == "archive":
        await db.execute(
            update(Conversation)
            .where(Conversation.user_id == user_id, Conversation.id.in_(owned_ids))
            .values(is_archived=True, is_pinned=False, archived_at=now, updated_at=now)
        )
    elif body.action == "unarchive":
        await db.execute(
            update(Conversation)
            .where(Conversation.user_id == user_id, Conversation.id.in_(owned_ids))
            .values(is_archived=False, archived_at=None, updated_at=now)
        )
    elif body.action == "pin":
        await db.execute(
            update(Conversation)
            .where(Conversation.user_id == user_id, Conversation.id.in_(owned_ids))
            .values(is_pinned=True, updated_at=now)
        )
    elif body.action == "unpin":
        await db.execute(
            update(Conversation)
            .where(Conversation.user_id == user_id, Conversation.id.in_(owned_ids))
            .values(is_pinned=False, updated_at=now)
        )
    elif body.action == "delete":
        await db.execute(
            update(Artifact)
            .where(Artifact.user_id == user_id, Artifact.conversation_id.in_(owned_ids))
            .values(conversation_id=None)
        )
        await db.execute(
            delete(Message).where(
                Message.user_id == user_id, Message.conversation_id.in_(owned_ids)
            )
        )
        await db.execute(
            delete(ConversationSummary).where(
                ConversationSummary.user_id == user_id,
                ConversationSummary.conversation_id.in_(owned_ids),
            )
        )
        await db.execute(
            delete(Conversation).where(
                Conversation.user_id == user_id, Conversation.id.in_(owned_ids)
            )
        )

    await db.commit()
    return {
        "status": "ok",
        "action": body.action,
        "affected": len(owned_ids),
        "folder_id": resolved_folder_id if body.action == "move" else None,
    }


@router.post("/messages/{msg_id}/hitl")
async def resolve_message_hitl(
    msg_id: int,
    body: ResolveHitlRequest,
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    msg = (
        await db.execute(
            select(Message).where(Message.id == msg_id, Message.user_id == current_user["user_id"])
        )
    ).scalar_one_or_none()
    if not msg or not isinstance(msg.hitl, dict):
        raise NotFoundError("审批卡片不存在")
    updated_hitl = dict(msg.hitl)
    updated_hitl["status"] = body.decision
    msg.hitl = updated_hitl
    await db.commit()
    await db.refresh(msg)
    await audit_service.record_audit(
        db,
        action="chat.hitl_resolve",
        user=current_user,
        resource_type="message",
        resource_id=str(msg.id),
        detail={"tool": updated_hitl.get("tool"), "decision": body.decision},
        request=request,
    )
    return {"id": msg.id, "hitl": msg.hitl}


@router.patch("/conversations/{conv_id}")
async def patch_conversation(
    conv_id: str,
    body: ConversationUpdateRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    user_id = current_user["user_id"]
    conv = (
        await db.execute(
            select(Conversation).where(Conversation.id == conv_id, Conversation.user_id == user_id)
        )
    ).scalar_one_or_none()
    if not conv:
        raise NotFoundError("对话不存在")

    updates = body.model_dump(exclude_unset=True)
    if "title" in updates and updates["title"] is not None:
        clean_title = str(updates["title"]).strip()[:200]
        if not clean_title:
            raise BadRequestError("对话标题不能为空")
        conv.title = clean_title
    if "folder_id" in updates:
        raw_fid = updates["folder_id"]
        clean_fid = (str(raw_fid).strip() or None) if raw_fid is not None else None
        if clean_fid:
            folder = await folder_service.get_folder(db, clean_fid, user_id=user_id)
            if not folder:
                raise NotFoundError("目标文件夹不存在")
        conv.folder_id = clean_fid
    if "agent_id" in updates:
        raw_aid = updates["agent_id"]
        clean_aid = (str(raw_aid).strip() or None) if raw_aid is not None else None
        if clean_aid:
            target_agent = await agent_service.resolve_agent_for_user(
                db, current_user, clean_aid, fallback_to_default=False
            )
            if not target_agent:
                raise NotFoundError("目标智能体不存在或无权使用")
            conv.agent_id = target_agent.id
        else:
            conv.agent_id = None
    if "prompt_id" in updates:
        raw_pid = updates["prompt_id"]
        clean_pid = (str(raw_pid).strip() or None) if raw_pid is not None else None
        if clean_pid:
            p_row = (
                await db.execute(select(PromptTemplate).where(PromptTemplate.id == clean_pid))
            ).scalar_one_or_none()
            if not p_row or not prompt_service.can_user_read_prompt(p_row, current_user):
                raise NotFoundError("目标提示词模板不存在或无权使用")
            conv.prompt_id = p_row.id
        else:
            conv.prompt_id = None
    if "is_pinned" in updates and updates["is_pinned"] is not None:
        conv.is_pinned = bool(updates["is_pinned"])
    if "is_archived" in updates and updates["is_archived"] is not None:
        next_archived = bool(updates["is_archived"])
        conv.is_archived = next_archived
        if next_archived:
            conv.archived_at = datetime.now(UTC)
            conv.is_pinned = False
        else:
            conv.archived_at = None
    if "mode" in updates and updates["mode"] is not None:
        mode_val = str(updates["mode"]).strip().lower()
        if mode_val not in ("agent", "rag"):
            raise BadRequestError("不支持的对话模式")
        conv.mode = mode_val
    if "kb_ids" in updates and updates["kb_ids"] is not None:
        conv.kb_ids = [str(k).strip() for k in updates["kb_ids"] if str(k).strip()]
    if "runtime_config" in updates:
        raw_rc = updates["runtime_config"]
        if raw_rc is None:
            conv.runtime_config = {}
        elif isinstance(raw_rc, dict):
            existing_rc = (
                conv.runtime_config if isinstance(getattr(conv, "runtime_config", None), dict) else {}
            )
            conv.runtime_config = chat_service.merge_runtime_config_patch(existing_rc, raw_rc)

    conv.updated_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(conv)
    msg_count = int(
        (
            await db.execute(
                select(func.count(Message.id)).where(
                    Message.user_id == user_id,
                    Message.conversation_id == conv.id,
                )
            )
        ).scalar_one()
        or 0
    )
    return _serialize_conversation_summary(conv, msg_count)


@router.put("/conversations/{conv_id}/folder")
async def update_conversation_folder(
    conv_id: str,
    body: MoveConversationFolderRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await platform_service.assign_conversation_folder(
        db, conv_id, user_id=current_user["user_id"], folder_id=body.folder_id
    )


@router.get("/conversations/{conv_id}")
async def get_conversation_messages(
    conv_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conv = (
        await db.execute(
            select(Conversation).where(
                Conversation.id == conv_id, Conversation.user_id == current_user["user_id"]
            )
        )
    ).scalar_one_or_none()
    if not conv:
        return {"messages": []}
    rows = (
        await db.execute(
            select(Message)
            .where(Message.conversation_id == conv_id, Message.user_id == current_user["user_id"])
            .order_by(Message.id.asc())
        )
    ).scalars().all()
    return {
        "conversation_id": conv.id,
        "folder_id": conv.folder_id,
        "agent_id": getattr(conv, "agent_id", None),
        "prompt_id": conv.prompt_id,
        "title": conv.title,
        "mode": conv.mode,
        "kb_ids": conv.kb_ids if isinstance(conv.kb_ids, list) else [],
        "is_pinned": bool(conv.is_pinned),
        "is_archived": bool(conv.is_archived),
        "archived_at": conv.archived_at.isoformat() if conv.archived_at else None,
        "runtime_config": conv.runtime_config if isinstance(getattr(conv, "runtime_config", None), dict) else {},
        "forked_from_conversation_id": getattr(conv, "forked_from_conversation_id", None),
        "forked_from_message_id": getattr(conv, "forked_from_message_id", None),
        "checkpoint_epoch": int(getattr(conv, "checkpoint_epoch", 0) or 0),
        "messages": [chat_service.serialize_message(m) for m in rows],
    }


@router.put("/conversations/{conv_id}/title")
async def save_title(
    conv_id: str,
    body: SaveTitleRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conv = (
        await db.execute(
            select(Conversation).where(
                Conversation.id == conv_id, Conversation.user_id == current_user["user_id"]
            )
        )
    ).scalar_one_or_none()
    if not conv:
        raise NotFoundError("对话不存在")
    conv.title = body.title.strip()[:200]
    await db.commit()
    return {"title": conv.title}


@router.post("/conversations/{conv_id}/regenerate-title")
async def regenerate_title(
    conv_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conv = (
        await db.execute(
            select(Conversation).where(
                Conversation.id == conv_id, Conversation.user_id == current_user["user_id"]
            )
        )
    ).scalar_one_or_none()
    if not conv:
        raise NotFoundError("对话不存在")
    msgs = (
        await db.execute(
            select(Message)
            .where(Message.conversation_id == conv_id, Message.user_id == current_user["user_id"])
            .order_by(Message.id.asc())
            .limit(4)
        )
    ).scalars().all()
    if not msgs:
        return {"title": conv.title}
    snippet = "\n".join(f"{m.role}: {m.content[:200]}" for m in msgs)
    res = await generate_title(TitleRequest(message=snippet), current_user, db)
    conv.title = res["title"]
    await db.commit()
    return {"title": conv.title}


@router.delete("/conversations/{conv_id}")
async def delete_conversation(
    conv_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await db.execute(
        delete(Conversation).where(
            Conversation.id == conv_id, Conversation.user_id == current_user["user_id"]
        )
    )
    await db.commit()
    return {"status": "deleted"}


@router.post("/conversations/bulk-delete")
async def bulk_delete_conversations(
    body: BulkDeleteConvsRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if body.conversation_ids:
        await db.execute(
            delete(Conversation).where(
                Conversation.user_id == current_user["user_id"],
                Conversation.id.in_(body.conversation_ids),
            )
        )
        await db.commit()
    return {"status": "deleted"}


@router.get("/conversations/{conv_id}/search")
async def search_conversation_messages(
    conv_id: str,
    q: str = Query(""),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not q.strip():
        return {"matches": []}
    rows = (
        await db.execute(
            select(Message)
            .where(
                Message.conversation_id == conv_id,
                Message.user_id == current_user["user_id"],
                Message.content.ilike(f"%{q.strip()}%"),
            )
            .order_by(Message.id.asc())
        )
    ).scalars().all()
    return {
        "matches": [
            {
                "id": m.id,
                "role": m.role,
                "timestamp": m.created_at.isoformat() if m.created_at else "",
                "snippet": m.content[:140],
            }
            for m in rows
        ]
    }


@router.delete("/conversations/{conv_id}/messages")
async def clear_messages(
    conv_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await db.execute(
        delete(Message).where(
            Message.conversation_id == conv_id, Message.user_id == current_user["user_id"]
        )
    )
    await db.commit()
    await _bump_conversation_epoch(db, conv_id, current_user["user_id"])
    return {"status": "cleared"}


@router.delete("/conversations/{conv_id}/messages/{msg_id}")
async def delete_message(
    conv_id: str,
    msg_id: int,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await db.execute(
        delete(Message).where(
            Message.conversation_id == conv_id,
            Message.user_id == current_user["user_id"],
            Message.id == msg_id,
        )
    )
    await db.commit()
    await _bump_conversation_epoch(db, conv_id, current_user["user_id"])
    return {"status": "deleted"}


@router.delete("/conversations/{conv_id}/messages/from/{msg_id}")
async def delete_messages_from(
    conv_id: str,
    msg_id: int,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await db.execute(
        delete(Message).where(
            Message.conversation_id == conv_id,
            Message.user_id == current_user["user_id"],
            Message.id >= msg_id,
        )
    )
    await db.commit()
    await _bump_conversation_epoch(db, conv_id, current_user["user_id"])
    return {"status": "deleted"}


@router.post("/conversations/{conv_id}/messages/bulk-delete")
async def bulk_delete_messages(
    conv_id: str,
    body: BulkDeleteMsgsRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if body.message_ids:
        await db.execute(
            delete(Message).where(
                Message.conversation_id == conv_id,
                Message.user_id == current_user["user_id"],
                Message.id.in_(body.message_ids),
            )
        )
        await db.commit()
        await _bump_conversation_epoch(db, conv_id, current_user["user_id"])
    return {"status": "deleted"}


# ── QA Enhancement Routes (0015) ─────────────────────────────────────────


@router.get("/meta")
async def get_chat_meta(
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await chat_service.get_chat_meta(db, current_user)


@router.post("/conversations/{conv_id}/fork", status_code=201)
async def fork_conversation(
    conv_id: str,
    body: ForkConversationRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await chat_service.fork_conversation(
        db,
        user=current_user,
        conversation_id=conv_id,
        up_to_message_id=body.up_to_message_id,
        title=body.title,
        copy_artifact=body.copy_artifact,
    )


@router.get("/conversations/{conv_id}/context")
async def get_conversation_context(
    conv_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await chat_service.get_conversation_context(db, current_user, conv_id)


@router.post("/conversations/{conv_id}/summary/refresh")
async def refresh_conversation_summary(
    conv_id: str,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    user_id = current_user["user_id"]
    conv = (
        await db.execute(
            select(Conversation).where(Conversation.id == conv_id, Conversation.user_id == user_id)
        )
    ).scalar_one_or_none()
    if not conv:
        raise NotFoundError("对话不存在")
    cfg = await config_service.get_effective_config(db)
    return await memory_service.generate_conversation_summary_now(
        db, user_id=user_id, conversation_id=conv_id, cfg=cfg
    )


@router.get("/conversations/{conv_id}/export")
async def export_conversation(
    conv_id: str,
    fmt: str = Query("md"),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    raw, media_type, filename = await chat_service.export_conversation_bytes(
        db, user_id=current_user["user_id"], conv_id=conv_id, fmt=fmt
    )
    encoded_name = quote(filename)
    return Response(
        content=raw,
        media_type=media_type,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{encoded_name}"},
    )


@router.post("/conversations/{conv_id}/messages/{msg_id}/switch-variant")
async def switch_message_variant(
    conv_id: str,
    msg_id: int,
    body: SwitchVariantRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await chat_service.switch_message_variant(
        db,
        user_id=current_user["user_id"],
        conversation_id=conv_id,
        message_id=msg_id,
        variant_index=body.variant_index,
    )


@router.put("/messages/{msg_id}/feedback")
async def update_message_feedback(
    msg_id: int,
    body: MessageFeedbackRequest,
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await chat_service.update_message_feedback(
        db,
        user=current_user,
        msg_id=msg_id,
        rating=body.rating,
        reasons=body.reasons,
        comment=body.comment,
        request=request,
    )


@router.post("/messages/{msg_id}/to-eval")
async def save_message_to_eval(
    msg_id: int,
    body: MessageToEvalRequest,
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await chat_service.save_message_to_eval_dataset(
        db,
        user=current_user,
        msg_id=msg_id,
        payload=body.model_dump(),
        request=request,
    )


@router.get("/memories")
async def list_my_memories(
    q: str = Query(""),
    limit: int = Query(100, ge=1, le=200),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await chat_service.list_user_memories(
        db, user_id=current_user["user_id"], q=q, limit=limit
    )


@router.post("/memories", status_code=201)
async def create_my_memory(
    body: UserMemoryCreateRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await chat_service.create_user_memory(
        db, user_id=current_user["user_id"], content=body.content
    )


@router.put("/memories/{fact_id}")
async def update_my_memory(
    fact_id: int,
    body: UserMemoryUpdateRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await chat_service.update_user_memory(
        db, user_id=current_user["user_id"], fact_id=fact_id, content=body.content
    )


@router.delete("/memories/{fact_id}")
async def delete_my_memory(
    fact_id: int,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await chat_service.delete_user_memory(db, user_id=current_user["user_id"], fact_id=fact_id)
    return {"status": "deleted"}


@router.delete("/memories")
async def clear_my_memories(
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    deleted_count = await chat_service.clear_user_memories(db, user_id=current_user["user_id"])
    return {"status": "deleted", "deleted_count": deleted_count}

