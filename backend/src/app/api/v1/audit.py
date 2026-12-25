"""Audit logs, LLM usage telemetry, and dashboard overview routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_any_permission, require_permission
from app.core.database import get_db
from app.core.permissions import (
    PERM_AUDIT_VIEW,
    PERM_DASHBOARD,
    PERM_KB_VIEW,
    PERM_USER_VIEW,
)
from app.services import audit_service

router = APIRouter(prefix="/audit", tags=["Audit & Telemetry"])


@router.get("/overview")
async def dashboard_overview(
    _user: dict[str, Any] = Depends(
        require_any_permission(PERM_DASHBOARD, PERM_KB_VIEW, PERM_USER_VIEW, PERM_AUDIT_VIEW)
    ),
    db: AsyncSession = Depends(get_db),
):
    return await audit_service.get_dashboard_overview(db)


@router.get("/logs")
async def get_audit_logs(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    action: str = Query(""),
    username: str = Query(""),
    resource_type: str = Query(""),
    _user: dict[str, Any] = Depends(require_permission(PERM_AUDIT_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    return await audit_service.list_audit_logs(
        db,
        page=page,
        page_size=page_size,
        action=action,
        username=username,
        resource_type=resource_type,
    )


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


@router.get("/traces")
async def get_traces(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    q: str = Query(""),
    status: str = Query(""),
    model: str = Query(""),
    _user: dict[str, Any] = Depends(require_permission(PERM_AUDIT_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    return await audit_service.list_traces(
        db,
        page=page,
        page_size=page_size,
        q=q,
        status=status,
        model=model,
    )

