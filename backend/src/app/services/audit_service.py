"""Audit log recording, LLM usage logging, and dashboard overview aggregations."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import Request
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_request_id
from app.core.redis import redis_manager
from app.models.audit import AuditLog, LlmUsageLog
from app.models.chat import Conversation
from app.models.knowledge import Document, KnowledgeBase
from app.models.user import User


async def record_audit(
    db: AsyncSession,
    *,
    action: str,
    user: dict[str, Any] | None = None,
    resource_type: str = "",
    resource_id: str = "",
    detail: dict[str, Any] | None = None,
    request: Request | None = None,
    commit: bool = True,
) -> None:
    ip = ""
    if request is not None:
        fwd = request.headers.get("x-forwarded-for", "")
        ip = fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "")
    entry = AuditLog(
        user_id=(user or {}).get("user_id") or (user or {}).get("id"),
        username=(user or {}).get("username", ""),
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id),
        detail=detail or {},
        ip_address=ip,
        request_id=get_request_id(),
    )
    db.add(entry)
    if commit:
        await db.commit()


async def record_llm_usage(
    db: AsyncSession,
    *,
    user_id: str | None,
    username: str,
    conversation_id: str | None,
    mode: str,
    provider: str,
    model: str,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    total_tokens: int = 0,
    ttft_ms: int = 0,
    latency_ms: int = 0,
    tool_calls_count: int = 0,
    status: str = "ok",
    error_message: str = "",
) -> None:
    total = total_tokens or (prompt_tokens + completion_tokens)
    log = LlmUsageLog(
        user_id=user_id,
        username=username,
        conversation_id=conversation_id,
        mode=mode,
        provider=provider,
        model=model,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        total_tokens=total,
        ttft_ms=ttft_ms,
        latency_ms=latency_ms,
        tool_calls_count=tool_calls_count,
        status=status,
        error_message=(error_message or "")[:500],
    )
    db.add(log)
    await db.commit()


async def list_audit_logs(
    db: AsyncSession,
    *,
    page: int = 1,
    page_size: int = 20,
    action: str = "",
    username: str = "",
    resource_type: str = "",
) -> dict[str, Any]:
    stmt = select(AuditLog)
    count_stmt = select(func.count()).select_from(AuditLog)
    if action:
        stmt = stmt.where(AuditLog.action.ilike(f"%{action}%"))
        count_stmt = count_stmt.where(AuditLog.action.ilike(f"%{action}%"))
    if username:
        stmt = stmt.where(AuditLog.username.ilike(f"%{username}%"))
        count_stmt = count_stmt.where(AuditLog.username.ilike(f"%{username}%"))
    if resource_type:
        stmt = stmt.where(AuditLog.resource_type == resource_type)
        count_stmt = count_stmt.where(AuditLog.resource_type == resource_type)

    total = (await db.execute(count_stmt)).scalar() or 0
    rows = (
        await db.execute(
            stmt.order_by(AuditLog.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [
            {
                "id": r.id,
                "user_id": r.user_id,
                "username": r.username,
                "action": r.action,
                "resource_type": r.resource_type,
                "resource_id": r.resource_id,
                "detail": r.detail or {},
                "ip_address": r.ip_address,
                "request_id": r.request_id,
                "created_at": r.created_at.isoformat() if r.created_at else "",
            }
            for r in rows
        ],
    }


async def list_usage_logs(
    db: AsyncSession,
    *,
    page: int = 1,
    page_size: int = 20,
    model: str = "",
    status: str = "",
    username: str = "",
) -> dict[str, Any]:
    stmt = select(LlmUsageLog)
    count_stmt = select(func.count()).select_from(LlmUsageLog)
    if model:
        stmt = stmt.where(LlmUsageLog.model.ilike(f"%{model}%"))
        count_stmt = count_stmt.where(LlmUsageLog.model.ilike(f"%{model}%"))
    if status:
        stmt = stmt.where(LlmUsageLog.status == status)
        count_stmt = count_stmt.where(LlmUsageLog.status == status)
    if username:
        stmt = stmt.where(LlmUsageLog.username.ilike(f"%{username}%"))
        count_stmt = count_stmt.where(LlmUsageLog.username.ilike(f"%{username}%"))

    total = (await db.execute(count_stmt)).scalar() or 0
    rows = (
        await db.execute(
            stmt.order_by(LlmUsageLog.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [
            {
                "id": r.id,
                "user_id": r.user_id,
                "username": r.username,
                "conversation_id": r.conversation_id,
                "mode": r.mode,
                "provider": r.provider,
                "model": r.model,
                "prompt_tokens": r.prompt_tokens,
                "completion_tokens": r.completion_tokens,
                "total_tokens": r.total_tokens,
                "ttft_ms": r.ttft_ms,
                "latency_ms": r.latency_ms,
                "tool_calls_count": r.tool_calls_count,
                "status": r.status,
                "error_message": r.error_message,
                "created_at": r.created_at.isoformat() if r.created_at else "",
            }
            for r in rows
        ],
    }


async def get_dashboard_overview(db: AsyncSession) -> dict[str, Any]:
    total_kbs = (await db.execute(select(func.count()).select_from(KnowledgeBase))).scalar() or 0
    total_docs = (await db.execute(select(func.count()).select_from(Document))).scalar() or 0
    total_chunks = (await db.execute(select(func.sum(Document.chunk_count)))).scalar() or 0
    ready_docs = (
        await db.execute(
            select(func.count()).select_from(Document).where(Document.status == "ready")
        )
    ).scalar() or 0
    failed_docs = (
        await db.execute(
            select(func.count()).select_from(Document).where(Document.status == "failed")
        )
    ).scalar() or 0
    pending_docs = (
        await db.execute(
            select(func.count())
            .select_from(Document)
            .where(Document.status.in_(["pending", "parsing", "embedding"]))
        )
    ).scalar() or 0

    users = (await db.execute(select(User))).scalars().all()
    employees = 0
    employees_online = 0
    admins = 0
    admins_online = 0
    for u in users:
        online = await redis_manager.is_user_online(u.id)
        if u.role in ("admin", "super_admin"):
            admins += 1
            if online:
                admins_online += 1
        else:
            employees += 1
            if online:
                employees_online += 1

    total_conversations = (
        await db.execute(select(func.count()).select_from(Conversation))
    ).scalar() or 0

    now = datetime.now(UTC)
    start_day = (now - timedelta(days=6)).replace(hour=0, minute=0, second=0, microsecond=0)
    usage_rows = (
        await db.execute(select(LlmUsageLog).where(LlmUsageLog.created_at >= start_day))
    ).scalars().all()

    daily: dict[str, dict[str, int]] = {}
    for i in range(7):
        d = (start_day + timedelta(days=i)).strftime("%Y-%m-%d")
        daily[d] = {"calls": 0, "tokens": 0, "errors": 0, "latency_sum": 0}

    total_tokens_7d = 0
    latency_sum_7d = 0
    calls_7d = len(usage_rows)
    for row in usage_rows:
        dt = row.created_at
        if dt is None:
            continue
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        key = dt.strftime("%Y-%m-%d")
        if key not in daily:
            continue
        daily[key]["calls"] += 1
        daily[key]["tokens"] += row.total_tokens
        daily[key]["latency_sum"] += row.latency_ms
        if row.status != "ok":
            daily[key]["errors"] += 1
        total_tokens_7d += row.total_tokens
        latency_sum_7d += row.latency_ms

    daily_series = [
        {
            "date": date_str,
            "calls": vals["calls"],
            "tokens": vals["tokens"],
            "errors": vals["errors"],
            "avg_latency_ms": round(vals["latency_sum"] / vals["calls"]) if vals["calls"] else 0,
        }
        for date_str, vals in daily.items()
    ]

    return {
        "total_kbs": total_kbs,
        "total_docs": total_docs,
        "ready_docs": ready_docs,
        "pending_docs": pending_docs,
        "failed_docs": failed_docs,
        "total_chunks": int(total_chunks),
        "total_users": len(users),
        "employees": employees,
        "employees_online": employees_online,
        "admins": admins,
        "admins_online": admins_online,
        "total_conversations": total_conversations,
        "calls_7d": calls_7d,
        "tokens_7d": total_tokens_7d,
        "avg_latency_ms_7d": round(latency_sum_7d / calls_7d) if calls_7d else 0,
        "daily_usage": daily_series,
    }
