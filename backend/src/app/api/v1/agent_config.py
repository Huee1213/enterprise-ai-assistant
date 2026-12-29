"""Agent runtime config, model listing, and local/remote embedding management routes."""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections.abc import AsyncGenerator
from typing import Any

import httpx
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from langchain_core.messages import HumanMessage
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.llm_factory import build_chat_model
from app.api.deps import get_current_user, require_permission
from app.core.config import settings
from app.core.database import AsyncSessionLocal, get_db
from app.core.exceptions import BadRequestError
from app.core.permissions import PERM_AGENT_CONFIG
from app.core.redis import REINDEX_PROGRESS_CHANNEL, redis_manager
from app.core.security import is_masked
from app.models.audit import AuditLog
from app.models.platform import BackgroundJob
from app.schemas import (
    ConfigUpdateRequest,
    EmbeddingModelActionRequest,
    FetchModelsRequest,
    TestLlmRequest,
)
from app.services import audit_service, config_service, embedding_service
from app.workers.tasks import reindex_all_documents_task, run_reindex_all

router = APIRouter(prefix="/agent", tags=["Agent Config"])

_EMBEDDING_KEYWORDS = ("embed", "bge", "e5", "gte")


def _sse(event: str, data: Any) -> str:
    return f"data: {json.dumps({'event': event, 'data': data}, ensure_ascii=False)}\n\n"


def _extract_reply_preview(resp: Any) -> str:
    content = getattr(resp, "content", "")
    if isinstance(content, str):
        return content.strip()[:120]
    if isinstance(content, list):
        parts = []
        for blk in content:
            if isinstance(blk, str):
                parts.append(blk)
            elif isinstance(blk, dict) and blk.get("type") == "text":
                parts.append(str(blk.get("text") or ""))
        return "".join(parts).strip()[:120]
    return str(content or "").strip()[:120]


@router.get("/config")
async def get_config(
    _admin: dict[str, Any] = Depends(require_permission(PERM_AGENT_CONFIG)),
    db: AsyncSession = Depends(get_db),
):
    return await config_service.get_config_payload(db)


@router.put("/config")
async def update_config(
    body: ConfigUpdateRequest,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_AGENT_CONFIG)),
    db: AsyncSession = Depends(get_db),
):
    payload = await config_service.save_config_overrides(
        db, body.config, updated_by=admin_user["user_id"]
    )
    sanitized_keys = sorted(k for k in body.config if k in config_service.ALL_CONFIG_KEYS)
    await audit_service.record_audit(
        db,
        action="agent_config.update",
        user=admin_user,
        resource_type="system_config",
        detail={"keys": sanitized_keys},
        request=request,
    )
    return payload


@router.post("/config/reset")
async def reset_config(
    request: Request,
    body: dict[str, Any] | None = None,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_AGENT_CONFIG)),
    db: AsyncSession = Depends(get_db),
):
    section = (body or {}).get("section")
    payload = await config_service.reset_config_overrides(
        db, section=section, updated_by=admin_user["user_id"]
    )
    await audit_service.record_audit(
        db,
        action="agent_config.reset",
        user=admin_user,
        resource_type="system_config",
        detail={"section": section or "all"},
        request=request,
    )
    return payload


@router.get("/config/audit")
async def get_config_audit(
    limit: int = Query(15, ge=1, le=50),
    _admin: dict[str, Any] = Depends(require_permission(PERM_AGENT_CONFIG)),
    db: AsyncSession = Depends(get_db),
):
    rows = (
        await db.execute(
            select(AuditLog)
            .where(AuditLog.resource_type.in_(["system_config", "workspace", "embedding_model"]))
            .order_by(AuditLog.created_at.desc())
            .limit(limit)
        )
    ).scalars().all()
    return {
        "items": [
            {
                "id": r.id,
                "username": r.username or "",
                "action": r.action,
                "resource_type": r.resource_type,
                "resource_id": r.resource_id or "",
                "detail": r.detail if isinstance(r.detail, dict) else {},
                "ip_address": r.ip_address or "",
                "created_at": r.created_at.isoformat() if r.created_at else "",
            }
            for r in rows
        ]
    }


@router.post("/config/test-llm")
async def test_llm_connection(
    body: TestLlmRequest,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_AGENT_CONFIG)),
    db: AsyncSession = Depends(get_db),
):
    cfg = await config_service.get_effective_config(db, use_cache=False)
    provider = (body.provider or str(cfg.get("llm_provider") or "openai")).strip().lower()
    model = (body.model or str(cfg.get("llm_model") or "")).strip()
    api_base = (body.api_base or str(cfg.get("llm_api_base") or "")).strip()
    api_key = body.api_key
    if not api_key or is_masked(api_key):
        api_key = str(cfg.get("llm_api_key") or "").strip()

    if not model:
        return {
            "ok": False,
            "provider": provider,
            "model": "",
            "latency_ms": 0,
            "reply_preview": "",
            "error": "请先填写主对话模型名称",
        }
    if provider != "ollama" and not api_key:
        return {
            "ok": False,
            "provider": provider,
            "model": model,
            "latency_ms": 0,
            "reply_preview": "",
            "error": "未配置 API 密钥",
        }

    test_cfg = {
        **cfg,
        "llm_provider": provider,
        "llm_model": model,
        "llm_api_base": api_base,
        "llm_api_key": api_key,
        "llm_temperature": (
            body.temperature if body.temperature is not None else cfg.get("llm_temperature", 0.1)
        ),
        "llm_max_tokens": min(64, int(body.max_tokens or cfg.get("llm_max_tokens") or 64)),
    }

    t0 = time.perf_counter()
    ok = False
    preview = ""
    err_msg = ""
    try:
        llm = build_chat_model(test_cfg, streaming=False)
        resp = await asyncio.wait_for(
            llm.ainvoke([HumanMessage(content="请仅回复 OK")]),
            timeout=15.0,
        )
        ok = True
        preview = _extract_reply_preview(resp) or "OK"
    except TimeoutError:
        err_msg = "连接超时（超过 15 秒未响应）"
    except Exception as exc:
        err_msg = str(exc)[:300]
    latency_ms = max(0, int((time.perf_counter() - t0) * 1000))

    await audit_service.record_audit(
        db,
        action="agent_config.test_llm",
        user=admin_user,
        resource_type="system_config",
        detail={
            "provider": provider,
            "model": model,
            "ok": ok,
            "latency_ms": latency_ms,
        },
        request=request,
    )
    return {
        "ok": ok,
        "provider": provider,
        "model": model,
        "latency_ms": latency_ms,
        "reply_preview": preview,
        "error": err_msg,
    }


@router.post("/config/fetch-models")
async def fetch_models(
    body: FetchModelsRequest,
    _admin: dict[str, Any] = Depends(require_permission(PERM_AGENT_CONFIG)),
    db: AsyncSession = Depends(get_db),
):
    cfg = await config_service.get_effective_config(db)
    model_type = (body.type or "text").strip().lower()
    api_key = body.api_key
    if not api_key or is_masked(api_key):
        if model_type == "embedding":
            api_key = str(cfg.get("embedding_api_key") or cfg.get("llm_api_key") or "")
        else:
            api_key = str(cfg.get("llm_api_key") or "")

    default_base_cfg = (
        str(cfg.get("embedding_api_base") or cfg.get("llm_api_base") or "")
        if model_type == "embedding"
        else str(cfg.get("llm_api_base") or "")
    )
    api_base = (body.api_base or default_base_cfg).rstrip("/")
    provider = body.provider.strip().lower()

    if provider == "ollama":
        url = (api_base or "http://localhost:11434").replace("/v1", "") + "/api/tags"
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(url)
                resp.raise_for_status()
                models = [
                    {"id": m["name"], "name": m["name"]}
                    for m in resp.json().get("models", [])
                ]
                return {"models": models}
        except Exception as exc:
            raise BadRequestError(f"拉取 Ollama 模型列表失败: {str(exc)[:100]}") from exc

    if provider == "anthropic":
        if not api_base or "api.openai.com" in api_base:
            api_base = "https://api.anthropic.com/v1"
        headers: dict[str, str] = {"anthropic-version": "2023-06-01"}
        if api_key:
            headers["x-api-key"] = api_key
    elif provider == "deepseek":
        if not api_base or "api.openai.com" in api_base:
            api_base = "https://api.deepseek.com/v1"
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    elif provider == "openrouter":
        if not api_base or "api.openai.com" in api_base:
            api_base = "https://openrouter.ai/api/v1"
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    else:
        if not api_base:
            api_base = "https://api.openai.com/v1"
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}

    url = f"{api_base}/models"
    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.get(url, headers=headers)
            resp.raise_for_status()
            data = resp.json()
            raw_list = data.get("data", data if isinstance(data, list) else [])
            models = [
                {"id": m.get("id", ""), "name": m.get("name") or m.get("id", "")}
                for m in raw_list
                if isinstance(m, dict) and m.get("id")
            ]
            if model_type == "embedding":
                models.sort(
                    key=lambda x: (
                        not any(kw in x["id"].lower() for kw in _EMBEDDING_KEYWORDS),
                        x["id"],
                    )
                )
            else:
                models.sort(key=lambda x: x["id"])
            return {"models": models}
    except Exception as exc:
        raise BadRequestError(f"拉取模型列表失败: {str(exc)[:120]}") from exc


@router.get("/config/embedding/status")
async def embedding_status(
    _user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    cfg = await config_service.get_effective_config(db)
    return embedding_service.get_embedding_status(cfg)


@router.get("/config/embedding/models")
async def embedding_local_models(
    _admin: dict[str, Any] = Depends(require_permission(PERM_AGENT_CONFIG)),
):
    models = await asyncio.to_thread(embedding_service.list_local_models)
    return {"models": models}


@router.post("/config/embedding/delete")
async def embedding_delete(
    body: EmbeddingModelActionRequest,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_AGENT_CONFIG)),
    db: AsyncSession = Depends(get_db),
):
    if not body.model.startswith("local/"):
        raise BadRequestError("仅支持删除本地嵌入模型缓存")
    removed = await asyncio.to_thread(embedding_service.delete_local_model, body.model)
    await audit_service.record_audit(
        db,
        action="embedding.delete",
        user=admin_user,
        resource_type="embedding_model",
        resource_id=body.model,
        detail={"removed": removed},
        request=request,
    )
    return {"status": "ok", "removed": removed}


@router.post("/config/embedding/prepare")
async def embedding_prepare(
    body: EmbeddingModelActionRequest,
    _admin: dict[str, Any] = Depends(require_permission(PERM_AGENT_CONFIG)),
):
    model = body.model.strip()
    if not model.startswith("local/"):
        async def _err_gen() -> AsyncGenerator[str, None]:
            yield _sse("error", {"message": "仅 local/ 前缀的本地嵌入模型需要下载"})

        return StreamingResponse(_err_gen(), media_type="text/event-stream")

    async def _gen() -> AsyncGenerator[str, None]:
        loop = asyncio.get_running_loop()
        q: asyncio.Queue[tuple[str, Any]] = asyncio.Queue()

        def _on_progress(ratio: float, message: str) -> None:
            loop.call_soon_threadsafe(
                q.put_nowait,
                ("progress", {"percent": round(ratio * 100, 1), "message": message}),
            )

        def _worker() -> None:
            try:
                res = embedding_service.download_local_model_sync(
                    model, endpoint=body.download_provider, on_progress=_on_progress
                )
                loop.call_soon_threadsafe(q.put_nowait, ("done", res))
            except Exception as exc:
                loop.call_soon_threadsafe(q.put_nowait, ("error", {"message": str(exc)[:300]}))

        fut = loop.run_in_executor(None, _worker)
        while True:
            ev, data = await q.get()
            yield _sse(ev, data)
            if ev in ("done", "error"):
                break
        await fut

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/config/embedding/apply")
async def embedding_apply(
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_AGENT_CONFIG)),
    db: AsyncSession = Depends(get_db),
):
    job_id = str(uuid.uuid4())
    triggered_by = admin_user["username"]
    await audit_service.record_audit(
        db,
        action="embedding.reindex",
        user=admin_user,
        resource_type="embedding_model",
        resource_id=job_id,
        request=request,
    )

    async def _gen() -> AsyncGenerator[str, None]:
        yield _sse("progress", {"job_id": job_id, "stage": "queued", "progress": 0})
        if settings.taskiq_inmemory or settings.testing:
            try:
                res = await run_reindex_all(job_id, triggered_by=triggered_by)
                yield _sse("done", {"job_id": job_id, **res})
            except Exception as exc:
                yield _sse("error", {"job_id": job_id, "message": str(exc)[:300]})
            return

        try:
            await reindex_all_documents_task.kiq(job_id, triggered_by)
        except Exception:
            try:
                res = await run_reindex_all(job_id, triggered_by=triggered_by)
                yield _sse("done", {"job_id": job_id, **res})
            except Exception as exc:
                yield _sse("error", {"job_id": job_id, "message": str(exc)[:300]})
            return

        ticks = 0
        async for msg in redis_manager.subscribe_json(REINDEX_PROGRESS_CHANNEL, timeout=1.0):
            ticks += 1
            if msg and msg.get("job_id") == job_id:
                stage = msg.get("stage")
                if stage == "error":
                    yield _sse("error", {"message": msg.get("error") or "向量重索引失败", **msg})
                    return
                if stage == "done":
                    yield _sse("done", msg)
                    return
                yield _sse("progress", msg)
            elif msg is None:
                # Poll BackgroundJob on timeout ticks to avoid missing fast completion before subscribe
                async with AsyncSessionLocal() as poll_db:
                    job = (
                        await poll_db.execute(
                            select(BackgroundJob).where(BackgroundJob.id == job_id)
                        )
                    ).scalar_one_or_none()
                    if job is not None:
                        if job.status == "completed":
                            yield _sse(
                                "done",
                                {
                                    "job_id": job_id,
                                    "stage": "done",
                                    "progress": 100,
                                    "done": int(job.processed or 0),
                                    "total": int(job.total or 0),
                                },
                            )
                            return
                        if job.status == "failed":
                            yield _sse(
                                "error",
                                {
                                    "job_id": job_id,
                                    "message": job.error_message or "向量重索引失败",
                                },
                            )
                            return
            if ticks >= 300:
                yield _sse("error", {"message": "重索引监听超时，任务仍在后台运行"})
                return

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
