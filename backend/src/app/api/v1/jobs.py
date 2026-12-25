"""Background Taskiq Jobs (Batches) listing, inspection, and retry routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_permission
from app.core.database import get_db
from app.core.permissions import PERM_BATCHES_VIEW
from app.services import platform_service

router = APIRouter(prefix="/jobs", tags=["Background Jobs"])


@router.get("")
async def list_jobs(
    status: str = Query(""),
    _admin: dict[str, Any] = Depends(require_permission(PERM_BATCHES_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    return {"items": await platform_service.list_jobs(db, status=status)}


@router.get("/{job_id}")
async def get_job(
    job_id: str,
    _admin: dict[str, Any] = Depends(require_permission(PERM_BATCHES_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    return await platform_service.get_job(db, job_id)


@router.post("/{job_id}/retry")
async def retry_job(
    job_id: str,
    _admin: dict[str, Any] = Depends(require_permission(PERM_BATCHES_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    return await platform_service.retry_job(db, job_id)
