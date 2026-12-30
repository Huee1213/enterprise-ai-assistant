"""Audit logs, LLM usage telemetry, real-time SSE events, exports, trace-to-eval conversion, and retention routes."""

from __future__ import annotations

import json
from collections.abc import AsyncGenerator
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response, StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_any_permission, require_permission, require_super_admin
from app.core.config import settings
from app.core.database import get_db
from app.core.permissions import (
    PERM_AUDIT_VIEW,
    PERM_DASHBOARD,
    PERM_EVALS_MANAGE,
    PERM_KB_VIEW,
    PERM_USER_VIEW,
)
from app.core.redis import TELEMETRY_EVENTS_CHANNEL, redis_manager
from app.schemas import AuditCleanupRequest, TraceToEvalCaseRequest
from app.services import audit_service

router = APIRouter(prefix="/audit", tags=["Audit & Telemetry"])


def _sse(event: str, data: Any) -> str:
    return f"data: {json.dumps({'event': event, 'data': data}, ensure_ascii=False)}\n\n"


@router.get("/overview")
async def dashboard_overview(
    _user: dict[str, Any] = Depends(
        require_any_permission(PERM_DASHBOARD, PERM_KB_VIEW, PERM_USER_VIEW, PERM_AUDIT_VIEW)
    ),
    db: AsyncSession = Depends(get_db),
):
    return await audit_service.get_dashboard_overview(db)


@router.get("/meta")
async def telemetry_meta(
    _user: dict[str, Any] = Depends(require_permission(PERM_AUDIT_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    return await audit_service.get_telemetry_meta(db)


@router.get("/events")
async def stream_telemetry_events(
    _user: dict[str, Any] = Depends(require_permission(PERM_AUDIT_VIEW)),
):
    async def _gen() -> AsyncGenerator[str, None]:
        yield _sse("connected", {"channel": TELEMETRY_EVENTS_CHANNEL})
        if settings.testing:
            return
        ticks = 0
        async for msg in redis_manager.subscribe_json(TELEMETRY_EVENTS_CHANNEL, timeout=15.0):
            ticks += 1
            if msg:
                ev = str(msg.get("event") or "trace_created")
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


# ── Audit Logs (static /export before /{log_id}) ──────────────────────────


@router.get("/logs/export")
async def export_audit_logs_route(
    fmt: str = Query("csv", pattern="^(csv|jsonl)$"),
    q: str = Query(""),
    action: str = Query(""),
    username: str = Query(""),
    resource_type: str = Query(""),
    category: str = Query(""),
    risk: str = Query(""),
    ip_address: str = Query(""),
    request_id: str = Query(""),
    days: int | None = Query(None, ge=1, le=3650),
    start_time: str = Query(""),
    end_time: str = Query(""),
    _user: dict[str, Any] = Depends(require_permission(PERM_AUDIT_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    content, media_type, filename = await audit_service.export_audit_logs(
        db,
        fmt=fmt,
        q=q,
        action=action,
        username=username,
        resource_type=resource_type,
        category=category,
        risk=risk,
        ip_address=ip_address,
        request_id=request_id,
        days=days,
        start_time=start_time,
        end_time=end_time,
    )
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/logs/{log_id}")
async def get_audit_log_detail_route(
    log_id: int,
    _user: dict[str, Any] = Depends(require_permission(PERM_AUDIT_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    return await audit_service.get_audit_log_detail(db, log_id)


@router.get("/logs")
async def get_audit_logs(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    q: str = Query(""),
    action: str = Query(""),
    username: str = Query(""),
    resource_type: str = Query(""),
    category: str = Query(""),
    risk: str = Query(""),
    ip_address: str = Query(""),
    request_id: str = Query(""),
    days: int | None = Query(None, ge=1, le=3650),
    start_time: str = Query(""),
    end_time: str = Query(""),
    _user: dict[str, Any] = Depends(require_permission(PERM_AUDIT_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    return await audit_service.list_audit_logs(
        db,
        page=page,
        page_size=page_size,
        q=q,
        action=action,
        username=username,
        resource_type=resource_type,
        category=category,
        risk=risk,
        ip_address=ip_address,
        request_id=request_id,
        days=days,
        start_time=start_time,
        end_time=end_time,
    )


# ── LLM Usage & Stats ─────────────────────────────────────────────────────


@router.get("/usage")
async def get_usage_logs(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    model: str = Query(""),
    status: str = Query(""),
    username: str = Query(""),
    _user: dict[str, Any] = Depends(require_permission(PERM_AUDIT_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    return await audit_service.list_usage_logs(
        db,
        page=page,
        page_size=page_size,
        model=model,
        status=status,
        username=username,
    )


@router.get("/usage/stats")
async def get_usage_stats(
    days: int = Query(14, ge=1, le=90),
    _user: dict[str, Any] = Depends(require_permission(PERM_AUDIT_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    return await audit_service.get_usage_stats(db, days=days)


# ── Traces (static /export before /{trace_id}) ────────────────────────────


@router.get("/traces/export")
async def export_traces_route(
    fmt: str = Query("csv", pattern="^(csv|jsonl)$"),
    q: str = Query(""),
    status: str = Query(""),
    mode: str = Query(""),
    model: str = Query(""),
    username: str = Query(""),
    api_key_id: str = Query(""),
    source: str = Query(""),
    conversation_id: str = Query(""),
    agent_id: str = Query(""),
    prompt_id: str = Query(""),
    request_id: str = Query(""),
    days: int | None = Query(None, ge=1, le=3650),
    start_time: str = Query(""),
    end_time: str = Query(""),
    min_latency_ms: int | None = Query(None, ge=0),
    has_tools: bool | None = Query(None),
    _user: dict[str, Any] = Depends(require_permission(PERM_AUDIT_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    content, media_type, filename = await audit_service.export_traces(
        db,
        fmt=fmt,
        q=q,
        status=status,
        mode=mode,
        model=model,
        username=username,
        api_key_id=api_key_id,
        source=source,
        conversation_id=conversation_id,
        agent_id=agent_id,
        prompt_id=prompt_id,
        request_id=request_id,
        days=days,
        start_time=start_time,
        end_time=end_time,
        min_latency_ms=min_latency_ms,
        has_tools=has_tools,
    )
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/traces/{trace_id}")
async def get_trace_detail_route(
    trace_id: str,
    _user: dict[str, Any] = Depends(require_permission(PERM_AUDIT_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    return await audit_service.get_trace_detail(db, trace_id)


@router.post("/traces/{trace_id}/to-eval-case", status_code=201)
async def trace_to_eval_case(
    trace_id: str,
    body: TraceToEvalCaseRequest,
    request: Request,
    user: dict[str, Any] = Depends(require_permission(PERM_AUDIT_VIEW)),
    _eval_perm: dict[str, Any] = Depends(require_permission(PERM_EVALS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    res = await audit_service.convert_trace_to_eval_case(
        db, trace_id, user=user, payload=body.model_dump()
    )
    await audit_service.record_audit(
        db,
        action="eval.case_from_trace",
        user=user,
        resource_type="eval_dataset",
        resource_id=res["dataset_id"],
        detail={
            "trace_id": trace_id,
            "dataset_name": res["dataset_name"],
            "case_id": res["case"]["id"],
            "created_dataset": res["created_dataset"],
        },
        request=request,
    )
    return res


@router.get("/traces")
async def get_traces(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    q: str = Query(""),
    status: str = Query(""),
    mode: str = Query(""),
    model: str = Query(""),
    username: str = Query(""),
    api_key_id: str = Query(""),
    source: str = Query(""),
    conversation_id: str = Query(""),
    agent_id: str = Query(""),
    prompt_id: str = Query(""),
    request_id: str = Query(""),
    days: int | None = Query(None, ge=1, le=3650),
    start_time: str = Query(""),
    end_time: str = Query(""),
    min_latency_ms: int | None = Query(None, ge=0),
    has_tools: bool | None = Query(None),
    sort_by: str = Query("created_at"),
    sort_order: str = Query("desc"),
    _user: dict[str, Any] = Depends(require_permission(PERM_AUDIT_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    return await audit_service.list_traces(
        db,
        page=page,
        page_size=page_size,
        q=q,
        status=status,
        mode=mode,
        model=model,
        username=username,
        api_key_id=api_key_id,
        source=source,
        conversation_id=conversation_id,
        agent_id=agent_id,
        prompt_id=prompt_id,
        request_id=request_id,
        days=days,
        start_time=start_time,
        end_time=end_time,
        min_latency_ms=min_latency_ms,
        has_tools=has_tools,
        sort_by=sort_by,
        sort_order=sort_order,
    )


# ── Retention Governance (Super Admin Only) ───────────────────────────────


@router.post("/cleanup")
async def cleanup_logs_route(
    body: AuditCleanupRequest,
    request: Request,
    super_admin: dict[str, Any] = Depends(require_super_admin),
    db: AsyncSession = Depends(get_db),
):
    return await audit_service.cleanup_telemetry_logs(
        db,
        target=body.target,
        older_than_days=body.older_than_days,
        status_filter=body.status_filter,
        actor_user=super_admin,
        request=request,
    )
