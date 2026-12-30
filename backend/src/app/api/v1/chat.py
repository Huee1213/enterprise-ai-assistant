"""Chat streaming (SSE), HITL resume, conversation CRUD, title generation, and suggestions routes."""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from typing import Any

import structlog
from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from fastapi.responses import StreamingResponse
from langchain_core.messages import HumanMessage, SystemMessage
from sqlalchemy import delete, desc, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import graph as agent_graph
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
from app.schemas import (
    BulkConversationActionRequest,
    BulkDeleteConvsRequest,
    BulkDeleteMsgsRequest,
    ChatRequest,
    ConversationUpdateRequest,
    CreateConversationRequest,
    MoveConversationFolderRequest,
    ResolveHitlRequest,
    ResumeChatRequest,
    SaveTitleRequest,
    TitleRequest,
)
from app.services import (
    agent_service,
    api_key_service,
    attachment_service,
    audit_service,
    config_service,
    folder_service,
    memory_service,
    platform_service,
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
        "message_count": int(message_count),
        "created_at": c.created_at.isoformat() if c.created_at else "",
        "latest": c.updated_at.isoformat() if c.updated_at else "",
    }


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
    rendered = prompt_service.resolve_render_payload(p)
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

    # Resolve existing conversation first (if any) so agent_id can be inherited from conv or folder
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

    requested_agent_id = (
        body.agent_id
        or (existing_conv.agent_id if existing_conv else None)
        or folder_default_agent_id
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
        db, current_user, conv, cfg, explicit_prompt_id=body.prompt_id
    )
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

    memory_context = await memory_service.build_memory_context(db, user_id, conv.id)
    recent_history = await memory_service.get_recent_history(db, conv.id, user_id, limit=8)

    # Persist user message immediately so history stays consistent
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

    async def _gen() -> AsyncGenerator[str, None]:
        run_id = str(uuid.uuid4())
        yield _sse(
            "meta",
            {
                "conversation_id": conv.id,
                "run_id": run_id,
                "model": cfg.get("llm_model", ""),
                "mode": mode,
                "kb_ids": allowed_kb_ids,
                "folder_id": conv.folder_id,
                "folder_instructions_applied": bool(cfg.get("folder_system_prompt")),
                "agent_id": agent_meta.get("agent_id"),
                "agent_name": agent_meta.get("agent_name"),
                "agent_version": agent_meta.get("agent_version"),
                "prompt_id": applied_prompt_id,
                "prompt_name": applied_prompt_name or None,
            },
        )
        summary: dict[str, Any] = {
            "answer": "",
            "reasoning": "",
            "sources": [],
            "steps": [],
            "interrupted": False,
            "usage": {},
        }
        error_msg = ""
        active_model = str(cfg.get("llm_model") or ("gpt-4.1" if mode == "agent" else "gpt-4.1-mini"))
        try:
            async with AsyncSessionLocal() as stream_db:
                if not has_live_llm:
                    import time

                    t0 = time.perf_counter()
                    active_model = str(
                        cfg.get("llm_model") or ("gpt-4.1" if mode == "agent" else "gpt-4.1-mini")
                    )
                    if attachments_for_turn:
                        sources_out = list(att_sources)
                        reply_text = attachment_service.build_offline_attachment_reply(
                            effective_message, attachments_for_turn
                        )
                        first_step_name = "Chat Attachment Parser"
                        first_step_kind = "parser"
                        first_step_meta = f"已解析 {len(attachments_for_turn)} 个临时附件"
                    else:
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
                                "source": h["source"],
                                "kb_name": h["kb_name"],
                                "chunk_index": h["chunk_index"],
                                "score": round(
                                    max(float(h.get("lex_score") or 0.0), float(h.get("score") or 0.0)),
                                    3,
                                ),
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
                        yield _sse("sources", sources_out)
                    ttft_ms = max(25, int((time.perf_counter() - t0) * 1000) + 45)
                    for i in range(0, len(reply_text), 12):
                        yield _sse("token", reply_text[i : i + 12])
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
                                "startMs": 0,
                                "durationMs": max(15, ttft_ms - 25),
                                "meta": first_step_meta,
                            },
                            {
                                "name": f"Response Stream ({active_model})",
                                "kind": "llm",
                                "startMs": ttft_ms,
                                "durationMs": max(40, latency_ms - ttft_ms),
                                "meta": f"{c_tok} completion tokens",
                            },
                        ],
                        "interrupted": False,
                        "usage": {
                            "prompt_tokens": p_tok,
                            "completion_tokens": c_tok,
                            "total_tokens": p_tok + c_tok,
                            "ttft_ms": ttft_ms,
                            "latency_ms": latency_ms,
                            "tool_calls_count": 1 if sources_out else 0,
                        },
                    }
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
                        )
                    )
                    async for ev, data in source_gen:
                        if ev == "_summary":
                            summary = data
                        else:
                            yield _sse(ev, data)
        except (GeneratorExit, asyncio.CancelledError):
            return
        except Exception as exc:
            error_msg = str(exc)[:300]
            logger.exception("chat_stream_error", error=error_msg)
            yield _sse("error", {"message": f"处理请求出错: {error_msg}"})

        usage = summary.get("usage") or {}
        if usage:
            yield _sse("usage", usage)

        assistant_msg_id: int | None = None
        async with AsyncSessionLocal() as save_db:
            if not summary.get("interrupted") and (summary.get("answer") or error_msg):
                amsg = Message(
                    conversation_id=conv.id,
                    user_id=user_id,
                    role="assistant",
                    model=active_model,
                    content=summary.get("answer") or f"[处理出错] {error_msg}",
                    reasoning=summary.get("reasoning") or "",
                    sources=summary.get("sources") or [],
                    steps=summary.get("steps") or [],
                    usage=usage,
                )
                save_db.add(amsg)
                await save_db.commit()
                await save_db.refresh(amsg)
                assistant_msg_id = amsg.id

            await audit_service.record_llm_usage(
                save_db,
                user_id=user_id,
                username=username,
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
                status="error" if error_msg else ("interrupted" if summary.get("interrupted") else "ok"),
                error_message=error_msg,
                query_preview=effective_message[:280],
                response_preview=(summary.get("answer") or "")[:600],
                trace_detail={
                    "agent_id": agent_meta.get("agent_id"),
                    "agent_name": agent_meta.get("agent_name"),
                    "agent_version": agent_meta.get("agent_version"),
                    "spans": summary.get("steps") or [],
                    "sources": [
                        {
                            "source": str(s.get("source") or ""),
                            "kb_name": str(s.get("kb_name") or ""),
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

        yield _sse(
            "saved_msg_ids",
            {"user_msg_id": user_msg_id, "assistant_msg_id": assistant_msg_id},
        )
        if not summary.get("interrupted") and summary.get("answer"):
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
    cfg = await _apply_folder_context(db, user_id, conv, cfg)
    cfg = await _apply_workspace_policies(db, user_id, cfg)

    async def _gen() -> AsyncGenerator[str, None]:
        summary: dict[str, Any] = {
            "answer": "",
            "reasoning": "",
            "sources": [],
            "steps": [],
            "interrupted": False,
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
        async with AsyncSessionLocal() as save_db:
            if not summary.get("interrupted") and (summary.get("answer") or error_msg):
                amsg = Message(
                    conversation_id=conv_id,
                    user_id=user_id,
                    role="assistant",
                    model=str(cfg.get("llm_model") or ""),
                    content=summary.get("answer") or f"[恢复执行出错] {error_msg}",
                    reasoning=summary.get("reasoning") or "",
                    sources=summary.get("sources") or [],
                    steps=summary.get("steps") or [],
                    usage=usage,
                )
                save_db.add(amsg)
                await save_db.commit()
                await save_db.refresh(amsg)
                assistant_msg_id = amsg.id
            await audit_service.record_llm_usage(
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
                status="error" if error_msg else "ok",
                error_message=error_msg,
                response_preview=(summary.get("answer") or "")[:600],
                trace_detail={
                    "agent_id": agent_meta.get("agent_id"),
                    "agent_name": agent_meta.get("agent_name"),
                    "spans": summary.get("steps") or [],
                },
            )
        yield _sse("saved_msg_ids", {"user_msg_id": None, "assistant_msg_id": assistant_msg_id})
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
    requested_agent_id = (
        body.agent_id
        or (existing_conv.agent_id if existing_conv else None)
        or folder_default_agent_id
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
        db, current_user, conv, cfg, explicit_prompt_id=body.prompt_id
    )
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
    memory_context = await memory_service.build_memory_context(db, user_id, conv.id)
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
            sources_out = hits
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
    db.add(
        Message(
            conversation_id=conv.id,
            user_id=user_id,
            role="assistant",
            model=active_model,
            content=res["answer"],
            sources=res["sources"],
            steps=res["steps"],
            usage=usage,
        )
    )
    await db.commit()
    await audit_service.record_llm_usage(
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
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    allowed = await retrieval_service.get_allowed_kb_ids(db, current_user, admin_bypass=False)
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
        "messages": [
            {
                "id": m.id,
                "role": m.role,
                "model": m.model or "",
                "content": m.content,
                "reasoning": m.reasoning,
                "sources": []
                if m.role == "user"
                else (m.sources if isinstance(m.sources, list) else []),
                "attachments": (m.sources if isinstance(m.sources, list) else [])
                if m.role == "user"
                else [],
                "steps": m.steps if isinstance(m.steps, list) else [],
                "hitl": m.hitl if isinstance(m.hitl, dict) else None,
                "usage": m.usage if isinstance(m.usage, dict) else {},
                "timestamp": m.created_at.isoformat() if m.created_at else "",
            }
            for m in rows
        ],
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
    return {"status": "deleted"}
