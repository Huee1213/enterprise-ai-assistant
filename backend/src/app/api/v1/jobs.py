"""Background Taskiq Jobs (Batches) listing, stats, diagnostics, SSE events, retry, cancel, and cleanup routes."""

from __future__ import annotations

import json
from collections.abc import AsyncGenerator
from typing import Any

from fastapi import APIRouter, Body, Depends, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_permission
from app.core.config import settings
from app.core.database import get_db
from app.core.permissions import PERM_AGENT_CONFIG, PERM_BATCHES_VIEW
from app.core.redis import JOBS_EVENTS_CHANNEL, redis_manager
from app.schemas import JobBatchRetryRequest, JobCancelRequest, JobCleanupRequest
from app.services import audit_service, job_service

router = APIRouter(prefix="/jobs", tags=["Background Jobs"])


def _sse(event: str, data: Any) -> str:
    return f"data: {json.dumps({'event': event, 'data': data}, ensure_ascii=False)}\n\n"


# ── Static routes MUST precede /{job_id} ──────────────────────────────────


@router.get("")
async def list_jobs(
    status: str = Query(""),
    job_type: str = Query(""),
    q: str = Query(""),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    _admin: dict[str, Any] = Depends(require_permission(PERM_BATCHES_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    return await job_service.list_jobs_page(
        db,
        status=status,
        job_type=job_type,
        q=q,
        page=page,
        page_size=page_size,
    )


@router.get("/workers")
async def get_workers(
    _admin: dict[str, Any] = Depends(require_permission(PERM_BATCHES_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    return await job_service.get_worker_diagnostics(db)


@router.get("/events")
async def stream_jobs_events(
    _admin: dict[str, Any] = Depends(require_permission(PERM_BATCHES_VIEW)),
):
    async def _gen() -> AsyncGenerator[str, None]:
        yield _sse("connected", {"channel": JOBS_EVENTS_CHANNEL})
        if settings.testing:
            return
        ticks = 0
        async for msg in redis_manager.subscribe_json(JOBS_EVENTS_CHANNEL, timeout=15.0):
            ticks += 1
            if msg:
                ev = str(msg.get("event") or "job_update")
                data = msg.get("data") if "data" in msg else msg
                yield _sse(ev, data)
            else:
                yield _sse("heartbeat", {"ok": True})
            if ticks >= 240:
                return

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/reindex", status_code=201)
async def trigger_reindex(
    request: Request,
    _batches: dict[str, Any] = Depends(require_permission(PERM_BATCHES_VIEW)),
    user: dict[str, Any] = Depends(require_permission(PERM_AGENT_CONFIG)),
    db: AsyncSession = Depends(get_db),
):
    job = await job_service.trigger_reindex_job(db, user=user)
    await audit_service.record_audit(
        db,
        action="job.trigger_reindex",
        user=user,
        resource_type="background_job",
        resource_id=job["id"],
        detail={"status": job["status"]},
        request=request,
    )
    return job


@router.post("/batch-retry")
async def batch_retry(
    body: JobBatchRetryRequest,
    request: Request,
    user: dict[str, Any] = Depends(require_permission(PERM_BATCHES_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    res = await job_service.batch_retry_jobs(
        db,
        job_ids=body.job_ids,
        retry_all_failed=body.retry_all_failed,
        user=user,
    )
    await audit_service.record_audit(
        db,
        action="job.batch_retry",
        user=user,
        resource_type="background_job",
        resource_id="batch",
        detail={
            "retried_count": res["retried_count"],
            "skipped_count": res["skipped_count"],
            "retry_all_failed": body.retry_all_failed,
        },
        request=request,
    )
    return res


@router.post("/cleanup")
async def cleanup_jobs(
    body: JobCleanupRequest,
    request: Request,
    user: dict[str, Any] = Depends(require_permission(PERM_BATCHES_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    res = await job_service.cleanup_jobs(
        db,
        statuses=list(body.statuses),
        older_than_days=body.older_than_days,
        job_ids=body.job_ids,
    )
    await audit_service.record_audit(
        db,
        action="job.cleanup",
        user=user,
        resource_type="background_job",
        resource_id="cleanup",
        detail={
            "deleted_count": res["deleted_count"],
            "statuses": list(body.statuses),
            "older_than_days": body.older_than_days,
            "selected_count": len(body.job_ids),
        },
        request=request,
    )
    return res


# ── Dynamic routes ────────────────────────────────────────────────────────


@router.get("/{job_id}")
async def get_job(
    job_id: str,
    _admin: dict[str, Any] = Depends(require_permission(PERM_BATCHES_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    return await job_service.get_job(db, job_id)


@router.post("/{job_id}/retry")
async def retry_job(
    job_id: str,
    request: Request,
    user: dict[str, Any] = Depends(require_permission(PERM_BATCHES_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    res = await job_service.retry_job(db, job_id, user=user)
    await audit_service.record_audit(
        db,
        action="job.retry",
        user=user,
        resource_type="background_job",
        resource_id=job_id,
        detail={"retry_count": res.get("retry_count", 0), "status": res.get("status", "")},
        request=request,
    )
    return res


@router.post("/{job_id}/cancel")
async def cancel_job(
    job_id: str,
    request: Request,
    body: JobCancelRequest | None = Body(default=None),
    user: dict[str, Any] = Depends(require_permission(PERM_BATCHES_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    force = bool(body.force) if body else False
    res = await job_service.cancel_job(db, job_id, force=force, user=user)
    await audit_service.record_audit(
        db,
        action="job.cancel",
        user=user,
        resource_type="background_job",
        resource_id=job_id,
        detail={"force": force, "status": res.get("status", "")},
        request=request,
    )
    return res


@router.delete("/{job_id}")
async def delete_job(
    job_id: str,
    request: Request,
    user: dict[str, Any] = Depends(require_permission(PERM_BATCHES_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    await job_service.delete_job(db, job_id)
    await audit_service.record_audit(
        db,
        action="job.delete",
        user=user,
        resource_type="background_job",
        resource_id=job_id,
        request=request,
    )
    return {"status": "deleted"}
