"""Conversation folder (Project-lite) CRUD, reorder, and safe deletion routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.schemas import FolderCreate, FolderReorderRequest, FolderUpdate
from app.services import folder_service

router = APIRouter(prefix="/folders", tags=["Folders"])


@router.get("")
async def list_folders(
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return {"items": await folder_service.list_folders(db, user["user_id"])}


@router.post("", status_code=201)
async def create_folder(
    body: FolderCreate,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await folder_service.create_folder(
        db,
        user_id=user["user_id"],
        name=body.name,
        description=body.description,
        icon=body.icon,
        color=body.color,
        is_pinned=body.is_pinned,
        sort_order=body.sort_order,
        default_mode=body.default_mode,
        default_agent_id=body.default_agent_id,
        default_kb_ids=body.default_kb_ids,
        system_prompt=body.system_prompt,
    )


@router.post("/reorder")
async def reorder_folders(
    body: FolderReorderRequest,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    items = await folder_service.reorder_folders(
        db, user_id=user["user_id"], folder_ids=body.folder_ids
    )
    return {"items": items}


@router.put("/{folder_id}")
async def update_folder(
    folder_id: str,
    body: FolderUpdate,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await folder_service.update_folder(
        db,
        folder_id,
        user_id=user["user_id"],
        updates=body.model_dump(exclude_unset=True),
    )


@router.delete("/{folder_id}")
async def delete_folder(
    folder_id: str,
    mode: str = Query("uncategorize"),
    target_folder_id: str | None = Query(None),
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await folder_service.delete_folder(
        db,
        folder_id,
        user_id=user["user_id"],
        mode=mode,
        target_folder_id=target_folder_id,
    )
