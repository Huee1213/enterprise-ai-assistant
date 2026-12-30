"""Agent Builder orchestration CRUD, versioning, ACL, import/export, and Playground SSE routes."""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections.abc import AsyncGenerator
from typing import Any

import structlog
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent import graph as agent_graph
from app.api.deps import get_current_user, require_permission
from app.core.database import AsyncSessionLocal, get_db
from app.core.permissions import PERM_AGENT_CONFIG
from app.schemas import (
    AgentImportRequest,
    AgentPlaygroundRequest,
    AgentPlaygroundResumeRequest,
    AgentProfileCreate,
    AgentProfileUpdate,
    AgentPublishRequest,
    AgentStatusRequest,
)
from app.services import (
    agent_service,
    audit_service,
    config_service,
    retrieval_service,
    usage_quota_service,
    workspace_service,
)

logger = structlog.get_logger(__name__)
router = APIRouter(prefix="/agents", tags=["Agents"])


def _sse(event: str, data: Any) -> str:
    return f"data: {json.dumps({'event': event, 'data': data}, ensure_ascii=False)}\n\n"


def _author_name(user: dict[str, Any]) -> str:
    return str(user.get("display_name") or user.get("username") or "")


async def _apply_workspace_policies(
    db: AsyncSession, user_id: str, cfg: dict[str, Any]
) -> dict[str, Any]:
    ws = await workspace_service.get_effective_workspace(db, user_id)
    out = dict(cfg)
    if ws.hitl_enforced:
        out["enable_hitl"] = True
    return out


# ── Static routes first (before /{agent_id}) ─────────────────────────────


@router.get("")
async def list_agents(
    scope: str = Query("auto", pattern="^(auto|manage|available)$"),
    status: str = Query(""),
    category: str = Query(""),
    visibility: str = Query(""),
    q: str = Query(""),
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await agent_service.list_agent_profiles_with_summary(
        db,
        user=user,
        scope=scope,
        status=status,
        category=category,
        visibility=visibility,
        q=q,
    )


@router.get("/meta")
async def get_agents_meta(
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await agent_service.get_agents_meta(db, user=user)


@router.post("/import", status_code=201)
async def import_agent(
    body: AgentImportRequest,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_AGENT_CONFIG)),
    db: AsyncSession = Depends(get_db),
):
    res = await agent_service.import_agent_profile(
        db,
        body.payload,
        user_id=admin_user["user_id"],
        author_name=_author_name(admin_user),
    )
    await audit_service.record_audit(
        db,
        action="agent_profile.import",
        user=admin_user,
        resource_type="agent_profile",
        resource_id=res["agent"]["id"],
        detail={"name": res["agent"]["name"], "warnings": res["warnings"]},
        request=request,
    )
    return res


@router.post("", status_code=201)
async def create_agent(
    body: AgentProfileCreate,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_AGENT_CONFIG)),
    db: AsyncSession = Depends(get_db),
):
    created = await agent_service.create_agent_profile(
        db,
        body.model_dump(),
        user_id=admin_user["user_id"],
        author_name=_author_name(admin_user),
    )
    await audit_service.record_audit(
        db,
        action="agent_profile.create",
        user=admin_user,
        resource_type="agent_profile",
        resource_id=created["id"],
        detail={"name": created["name"], "status": created["status"]},
        request=request,
    )
    return created


# ── Dynamic /{agent_id} routes ────────────────────────────────────────────


@router.get("/{agent_id}")
async def get_agent_detail(
    agent_id: str,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await agent_service.get_agent_detail(db, agent_id, user=user)


@router.put("/{agent_id}")
async def update_agent(
    agent_id: str,
    body: AgentProfileUpdate,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_AGENT_CONFIG)),
    db: AsyncSession = Depends(get_db),
):
    updated = await agent_service.update_agent_profile(
        db, agent_id, body.model_dump(exclude_unset=True)
    )
    await audit_service.record_audit(
        db,
        action="agent_profile.update",
        user=admin_user,
        resource_type="agent_profile",
        resource_id=agent_id,
        detail={"name": updated["name"]},
        request=request,
    )
    return updated


@router.delete("/{agent_id}")
async def delete_agent(
    agent_id: str,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_AGENT_CONFIG)),
    db: AsyncSession = Depends(get_db),
):
    res = await agent_service.delete_agent_profile(db, agent_id)
    await audit_service.record_audit(
        db,
        action="agent_profile.delete",
        user=admin_user,
        resource_type="agent_profile",
        resource_id=agent_id,
        detail=res,
        request=request,
    )
    return res


@router.post("/{agent_id}/publish")
async def publish_agent(
    agent_id: str,
    body: AgentPublishRequest,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_AGENT_CONFIG)),
    db: AsyncSession = Depends(get_db),
):
    res = await agent_service.publish_agent_profile(
        db,
        agent_id,
        note=body.note,
        updates=body.updates,
        user_id=admin_user["user_id"],
        author_name=_author_name(admin_user),
    )
    await audit_service.record_audit(
        db,
        action="agent_profile.publish",
        user=admin_user,
        resource_type="agent_profile",
        resource_id=agent_id,
        detail={
            "name": res["agent"]["name"],
            "version": res["version"]["version"],
            "note": res["version"]["note"],
        },
        request=request,
    )
    return res


@router.post("/{agent_id}/status")
async def update_agent_status(
    agent_id: str,
    body: AgentStatusRequest,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_AGENT_CONFIG)),
    db: AsyncSession = Depends(get_db),
):
    updated = await agent_service.set_agent_status(db, agent_id, body.status)
    await audit_service.record_audit(
        db,
        action="agent_profile.status",
        user=admin_user,
        resource_type="agent_profile",
        resource_id=agent_id,
        detail={"name": updated["name"], "status": updated["status"]},
        request=request,
    )
    return updated


@router.post("/{agent_id}/set-default")
async def set_default_agent(
    agent_id: str,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_AGENT_CONFIG)),
    db: AsyncSession = Depends(get_db),
):
    updated = await agent_service.set_default_agent(db, agent_id)
    await audit_service.record_audit(
        db,
        action="agent_profile.set_default",
        user=admin_user,
        resource_type="agent_profile",
        resource_id=agent_id,
        detail={"name": updated["name"]},
        request=request,
    )
    return updated


@router.post("/{agent_id}/clone", status_code=201)
async def clone_agent(
    agent_id: str,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_AGENT_CONFIG)),
    db: AsyncSession = Depends(get_db),
):
    created = await agent_service.clone_agent_profile(
        db,
        agent_id,
        user_id=admin_user["user_id"],
        author_name=_author_name(admin_user),
    )
    await audit_service.record_audit(
        db,
        action="agent_profile.clone",
        user=admin_user,
        resource_type="agent_profile",
        resource_id=created["id"],
        detail={"source_agent_id": agent_id, "name": created["name"]},
        request=request,
    )
    return created


@router.get("/{agent_id}/versions")
async def list_agent_versions(
    agent_id: str,
    _admin: dict[str, Any] = Depends(require_permission(PERM_AGENT_CONFIG)),
    db: AsyncSession = Depends(get_db),
):
    return {"items": await agent_service.list_agent_versions(db, agent_id)}


@router.post("/{agent_id}/versions/{version}/rollback")
async def rollback_agent_version(
    agent_id: str,
    version: int,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_AGENT_CONFIG)),
    db: AsyncSession = Depends(get_db),
):
    res = await agent_service.rollback_agent_version(
        db,
        agent_id,
        version,
        user_id=admin_user["user_id"],
        author_name=_author_name(admin_user),
    )
    await audit_service.record_audit(
        db,
        action="agent_profile.rollback",
        user=admin_user,
        resource_type="agent_profile",
        resource_id=agent_id,
        detail={
            "target_version": version,
            "new_version": res["version"]["version"],
            "name": res["agent"]["name"],
        },
        request=request,
    )
    return res


@router.get("/{agent_id}/export")
async def export_agent(
    agent_id: str,
    _admin: dict[str, Any] = Depends(require_permission(PERM_AGENT_CONFIG)),
    db: AsyncSession = Depends(get_db),
):
    return await agent_service.export_agent_profile(db, agent_id)


# ── Playground Sandbox SSE ────────────────────────────────────────────────


@router.post("/{agent_id}/playground/stream")
async def playground_stream(
    agent_id: str,
    body: AgentPlaygroundRequest,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_AGENT_CONFIG)),
    db: AsyncSession = Depends(get_db),
):
    user_id = admin_user["user_id"]
    username = admin_user.get("username", "")
    await usage_quota_service.enforce_all_quotas(db, admin_user)

    agent = await agent_service.get_agent_row(db, agent_id)
    base_cfg = await config_service.get_effective_config(db)
    cfg, allowed_kb_ids, agent_meta = await agent_service.resolve_agent_runtime_config(
        db,
        base_cfg,
        agent,
        admin_user,
        requested_kb_ids=body.kb_ids or None,
        draft_override=body.draft_override,
    )
    cfg = await _apply_workspace_policies(db, user_id, cfg)

    session_id = (body.session_id or "").strip() or str(uuid.uuid4())
    thread_id = f"playground:{user_id}:{session_id}"
    mode = "rag" if body.mode == "rag" else "agent"
    active_model = str(cfg.get("llm_model") or "")
    has_live_llm = bool(str(cfg.get("llm_api_key") or "").strip()) or (
        str(cfg.get("llm_provider") or "").lower() == "ollama"
    )
    query = body.message.strip()

    async def _gen() -> AsyncGenerator[str, None]:
        yield _sse(
            "meta",
            {
                "session_id": session_id,
                "mode": mode,
                "model": active_model,
                "kb_ids": allowed_kb_ids,
                **agent_meta,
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
        try:
            async with AsyncSessionLocal() as stream_db:
                if not has_live_llm:
                    t0 = time.perf_counter()
                    hits = (
                        await retrieval_service.retrieve(
                            stream_db,
                            query=query,
                            allowed_kb_ids=allowed_kb_ids,
                            mode="keyword",
                            top_k=min(6, int(cfg.get("top_k") or 5)),
                            use_rerank=False,
                            cfg=cfg,
                        )
                        if allowed_kb_ids
                        else []
                    )
                    sources_out = [
                        {
                            "index": idx + 1,
                            "source": h["source"],
                            "kb_name": h.get("kb_name", ""),
                            "chunk_index": h.get("chunk_index", 0),
                            "score": round(
                                max(float(h.get("lex_score") or 0.0), float(h.get("score") or 0.0)),
                                3,
                            ),
                            "content": h["content"],
                        }
                        for idx, h in enumerate(hits)
                    ]
                    if sources_out:
                        yield _sse("sources", sources_out)
                        top = sources_out[0]
                        reply_text = (
                            f"[沙盒检索模式 · 未配置 LLM API Key] 已通过「{agent_meta['agent_name']}」配置检索命中 "
                            f"{len(sources_out)} 条切片 [1]：\n\n"
                            f"{top['content']}\n\n来源：**{top['source']}**（切片 #{top['chunk_index']}）。"
                        )
                    else:
                        reply_text = (
                            f"[沙盒检索模式 · 未配置 LLM API Key] 已收到调试提问：「{query[:120]}」。"
                            f"当前绑定 {len(allowed_kb_ids)} 个知识库，未命中关键词切片；"
                            "如需验证完整工具调用与生成效果，请在「系统设置」配置 LLM API Key。"
                        )
                    ttft_ms = max(20, int((time.perf_counter() - t0) * 1000) + 30)
                    for i in range(0, len(reply_text), 14):
                        yield _sse("token", reply_text[i : i + 14])
                        await asyncio.sleep(0.01)
                    latency_ms = max(ttft_ms + 40, int((time.perf_counter() - t0) * 1000) + 60)
                    p_tok = max(16, len(query) * 2)
                    c_tok = max(24, len(reply_text) * 2)
                    step_data = {
                        "step": 1,
                        "action": "retrieval",
                        "name": "沙盒检索 (keyword fallback)",
                        "source": "retrieval",
                        "server_name": "",
                        "input": query[:200],
                        "output": f"命中 {len(sources_out)} 条切片",
                        "start_ms": 0,
                        "duration_ms": ttft_ms,
                        "meta": f"命中 {len(sources_out)} 条切片",
                    }
                    yield _sse("step", step_data)
                    summary = {
                        "answer": reply_text,
                        "reasoning": "",
                        "sources": sources_out,
                        "steps": [step_data],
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
                    gen = (
                        agent_graph.stream_rag_turn(
                            stream_db,
                            query=query,
                            cfg=cfg,
                            allowed_kb_ids=allowed_kb_ids,
                            memory_context="",
                            recent_history=body.history[-8:],
                        )
                        if mode == "rag"
                        else agent_graph.stream_agent_turn(
                            stream_db,
                            query=query,
                            conversation_id=thread_id,
                            cfg=cfg,
                            allowed_kb_ids=allowed_kb_ids,
                            memory_context="",
                            recent_history=body.history[-8:],
                        )
                    )
                    async for ev, data in gen:
                        if ev == "_summary":
                            summary = data
                        else:
                            yield _sse(ev, data)
        except (GeneratorExit, asyncio.CancelledError):
            return
        except Exception as exc:
            error_msg = str(exc)[:300]
            logger.exception("agent_playground_error", agent_id=agent_id, error=error_msg)
            yield _sse("error", {"message": f"沙盒试跑出错: {error_msg}"})

        usage = summary.get("usage") or {}
        if usage:
            yield _sse("usage", usage)

        async with AsyncSessionLocal() as save_db:
            trace_id = await audit_service.record_llm_usage(
                save_db,
                user_id=user_id,
                username=username,
                conversation_id=None,
                agent_id=agent.id,
                mode="agent_playground",
                provider=str(cfg.get("llm_provider") or ""),
                model=active_model,
                prompt_tokens=int(usage.get("prompt_tokens") or 0),
                completion_tokens=int(usage.get("completion_tokens") or 0),
                total_tokens=int(usage.get("total_tokens") or 0),
                ttft_ms=int(usage.get("ttft_ms") or 0),
                latency_ms=int(usage.get("latency_ms") or 0),
                tool_calls_count=int(usage.get("tool_calls_count") or 0),
                status="error"
                if error_msg
                else ("interrupted" if summary.get("interrupted") else "ok"),
                error_message=error_msg,
                query_preview=query[:280],
                response_preview=(summary.get("answer") or "")[:600],
                trace_detail={
                    "agent_id": agent.id,
                    "agent_name": agent_meta["agent_name"],
                    "agent_version": agent_meta["agent_version"],
                    "draft_override": bool(body.draft_override),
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
            if trace_id:
                yield _sse("trace_id", trace_id)
        yield _sse("done", session_id)

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/{agent_id}/playground/resume")
async def playground_resume(
    agent_id: str,
    body: AgentPlaygroundResumeRequest,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_AGENT_CONFIG)),
    db: AsyncSession = Depends(get_db),
):
    user_id = admin_user["user_id"]
    username = admin_user.get("username", "")
    agent = await agent_service.get_agent_row(db, agent_id)
    base_cfg = await config_service.get_effective_config(db)
    cfg, allowed_kb_ids, agent_meta = await agent_service.resolve_agent_runtime_config(
        db,
        base_cfg,
        agent,
        admin_user,
        requested_kb_ids=body.kb_ids or None,
        draft_override=body.draft_override,
    )
    cfg = await _apply_workspace_policies(db, user_id, cfg)
    thread_id = f"playground:{user_id}:{body.session_id.strip()}"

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
                    conversation_id=thread_id,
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

        async with AsyncSessionLocal() as save_db:
            trace_id = await audit_service.record_llm_usage(
                save_db,
                user_id=user_id,
                username=username,
                conversation_id=None,
                agent_id=agent.id,
                mode="agent_playground",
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
                    "agent_id": agent.id,
                    "agent_name": agent_meta["agent_name"],
                    "resume_approved": body.approved,
                    "spans": summary.get("steps") or [],
                },
            )
            if trace_id:
                yield _sse("trace_id", trace_id)
        yield _sse("done", body.session_id)

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
