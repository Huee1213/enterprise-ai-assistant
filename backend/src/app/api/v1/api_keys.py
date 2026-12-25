"""API Keys issuance, listing, revocation, and deletion routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_permission
from app.core.database import get_db
from app.core.permissions import PERM_APIKEYS_MANAGE
from app.schemas import ApiKeyCreate
from app.services import audit_service, platform_service

router = APIRouter(prefix="/api-keys", tags=["API Keys"])


@router.get("")
async def list_keys(
    _admin: dict[str, Any] = Depends(require_permission(PERM_APIKEYS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    return {"items": await platform_service.list_api_keys(db)}


@router.post("", status_code=201)
async def create_key(
    body: ApiKeyCreate,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_APIKEYS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    created = await platform_service.create_api_key(
        db,
        user=admin_user,
        name=body.name,
        scopes=body.scopes,
        rate_limit_rpm=body.rate_limit_rpm,
        expires_at_str=body.expires_at,
    )
    await audit_service.record_audit(
        db,
        action="apikey.create",
        user=admin_user,
        resource_type="api_key",
        resource_id=created["id"],
        detail={"name": created["name"], "prefix": created["key_prefix"]},
        request=request,
    )
    return created


@router.post("/{key_id}/revoke")
async def revoke_key(
    key_id: str,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_APIKEYS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    res = await platform_service.revoke_api_key(db, key_id)
    await audit_service.record_audit(
        db,
        action="apikey.revoke",
        user=admin_user,
        resource_type="api_key",
        resource_id=key_id,
        detail={"name": res["name"]},
        request=request,
    )
    return res


@router.delete("/{key_id}")
async def delete_key(
    key_id: str,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_APIKEYS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    _ = admin_user
    await platform_service.delete_api_key(db, key_id)
    return {"status": "deleted"}
