"""Agent Builder profile CRUD routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_permission
from app.core.database import get_db
from app.core.permissions import PERM_AGENT_CONFIG
from app.schemas import AgentProfileCreate, AgentProfileUpdate
from app.services import audit_service, platform_service

router = APIRouter(prefix="/agents", tags=["Agents"])


@router.get("")
async def list_agents(
    _user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return {"items": await platform_service.list_agent_profiles(db)}


@router.post("", status_code=201)
async def create_agent(
    body: AgentProfileCreate,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_AGENT_CONFIG)),
    db: AsyncSession = Depends(get_db),
):
    created = await platform_service.create_agent_profile(
        db, body.model_dump(), user_id=admin_user["user_id"]
    )
    await audit_service.record_audit(
        db,
        action="agent_profile.create",
        user=admin_user,
        resource_type="agent_profile",
        resource_id=created["id"],
        detail={"name": created["name"]},
        request=request,
    )
    return created


@router.put("/{agent_id}")
async def update_agent(
    agent_id: str,
    body: AgentProfileUpdate,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_AGENT_CONFIG)),
    db: AsyncSession = Depends(get_db),
):
    updated = await platform_service.update_agent_profile(
        db, agent_id, body.model_dump(exclude_none=True)
    )
    await audit_service.record_audit(
        db,
        action="agent_profile.update",
        user=admin_user,
        resource_type="agent_profile",
        resource_id=agent_id,
        detail={"name": updated["name"]},
        request=request,
    )
    return updated


@router.delete("/{agent_id}")
async def delete_agent(
    agent_id: str,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_AGENT_CONFIG)),
    db: AsyncSession = Depends(get_db),
):
    await platform_service.delete_agent_profile(db, agent_id)
    await audit_service.record_audit(
        db,
        action="agent_profile.delete",
        user=admin_user,
        resource_type="agent_profile",
        resource_id=agent_id,
        request=request,
    )
    return {"status": "deleted"}
