"""Conversation folder CRUD routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.schemas import FolderCreate, FolderUpdate
from app.services import platform_service

router = APIRouter(prefix="/folders", tags=["Folders"])


@router.get("")
async def list_folders(
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return {"items": await platform_service.list_folders(db, user["user_id"])}


@router.post("", status_code=201)
async def create_folder(
    body: FolderCreate,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await platform_service.create_folder(
        db, user_id=user["user_id"], name=body.name, sort_order=body.sort_order
    )


@router.put("/{folder_id}")
async def update_folder(
    folder_id: str,
    body: FolderUpdate,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await platform_service.update_folder(
        db, folder_id, user_id=user["user_id"], updates=body.model_dump(exclude_none=True)
    )


@router.delete("/{folder_id}")
async def delete_folder(
    folder_id: str,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await platform_service.delete_folder(db, folder_id, user_id=user["user_id"])
    return {"status": "deleted"}
