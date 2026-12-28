"""Agent runtime config, model listing, and local/remote embedding management routes."""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncGenerator
from typing import Any

import httpx
from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_permission
from app.core.config import settings
from app.core.database import get_db
from app.core.exceptions import BadRequestError
from app.core.permissions import PERM_AGENT_CONFIG
from app.core.redis import REINDEX_PROGRESS_CHANNEL, redis_manager
from app.core.security import is_masked
from app.schemas import ConfigUpdateRequest, EmbeddingModelActionRequest, FetchModelsRequest
from app.services import audit_service, config_service, embedding_service
from app.workers.tasks import reindex_all_documents_task, run_reindex_all

router = APIRouter(prefix="/agent", tags=["Agent Config"])


def _sse(event: str, data: Any) -> str:
    return f"data: {json.dumps({'event': event, 'data': data}, ensure_ascii=False)}\n\n"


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
    sanitized_keys = list(body.config.keys())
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


@router.post("/config/fetch-models")
async def fetch_models(
    body: FetchModelsRequest,
    _admin: dict[str, Any] = Depends(require_permission(PERM_AGENT_CONFIG)),
    db: AsyncSession = Depends(get_db),
):
    cfg = await config_service.get_effective_config(db)
    api_key = body.api_key
    if not api_key or is_masked(api_key):
        api_key = str(cfg.get("llm_api_key") or "")
    api_base = (body.api_base or str(cfg.get("llm_api_base") or "")).rstrip("/")
    provider = body.provider.lower()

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

    if provider == "openrouter" and (not api_base or "api.openai.com" in api_base):
        api_base = "https://openrouter.ai/api/v1"
    if not api_base:
        api_base = "https://api.openai.com/v1"
    url = f"{api_base}/models"
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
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
            res = await run_reindex_all(job_id)
            yield _sse("done", {"job_id": job_id, **res})
            return

        try:
            await reindex_all_documents_task.kiq(job_id)
        except Exception:
            res = await run_reindex_all(job_id)
            yield _sse("done", {"job_id": job_id, **res})
            return

        ticks = 0
        async for msg in redis_manager.subscribe_json(REINDEX_PROGRESS_CHANNEL, timeout=1.0):
            ticks += 1
            if msg and msg.get("job_id") == job_id:
                yield _sse("done" if msg.get("stage") == "done" else "progress", msg)
                if msg.get("stage") == "done":
                    return
            if ticks >= 300:
                yield _sse("error", {"message": "重索引监听超时，任务仍在后台运行"})
                return

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
