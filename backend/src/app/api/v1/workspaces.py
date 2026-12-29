"""Workspace switching, monthly quota, and security policy routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_permission
from app.core.database import get_db
from app.core.permissions import PERM_AGENT_CONFIG
from app.schemas import ActiveWorkspaceRequest, WorkspaceCreate, WorkspaceSettingsUpdate
from app.services import audit_service, workspace_service

router = APIRouter(prefix="/workspaces", tags=["Workspaces"])


@router.get("")
async def list_workspaces(
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await workspace_service.get_workspaces_payload(db, current_user)


@router.post("")
async def create_workspace(
    body: WorkspaceCreate,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_AGENT_CONFIG)),
    db: AsyncSession = Depends(get_db),
):
    created = await workspace_service.create_workspace(db, body.model_dump(exclude_none=True))
    await audit_service.record_audit(
        db,
        action="workspace.create",
        user=admin_user,
        resource_type="workspace",
        resource_id=created["id"],
        detail=body.model_dump(exclude_none=True),
        request=request,
    )
    return created


@router.post("/active")
async def set_active_workspace(
    body: ActiveWorkspaceRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await workspace_service.set_active_workspace(
        db, current_user["user_id"], body.workspace_id
    )


@router.put("/{workspace_id}/settings")
async def update_workspace_settings(
    workspace_id: str,
    body: WorkspaceSettingsUpdate,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_AGENT_CONFIG)),
    db: AsyncSession = Depends(get_db),
):
    updated = await workspace_service.update_workspace_settings(
        db, workspace_id, body.model_dump(exclude_none=True)
    )
    await audit_service.record_audit(
        db,
        action="workspace.settings_update",
        user=admin_user,
        resource_type="workspace",
        resource_id=workspace_id,
        detail=body.model_dump(exclude_none=True),
        request=request,
    )
    return updated


@router.delete("/{workspace_id}")
async def delete_workspace(
    workspace_id: str,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_AGENT_CONFIG)),
    db: AsyncSession = Depends(get_db),
):
    await workspace_service.delete_workspace(db, workspace_id)
    await audit_service.record_audit(
        db,
        action="workspace.delete",
        user=admin_user,
        resource_type="workspace",
        resource_id=workspace_id,
        request=request,
    )
    return {"status": "deleted", "id": workspace_id}
