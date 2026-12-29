"""API Keys governance, personal self-service, lifecycle, rotation, and diagnostics routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_permission
from app.core.database import get_db
from app.core.permissions import PERM_APIKEYS_MANAGE
from app.schemas import (
    ApiKeyBatchIdsRequest,
    ApiKeyCreate,
    ApiKeyRotateRequest,
    ApiKeyToggleRequest,
    ApiKeyUpdate,
    ApiKeyVerifyRequest,
)
from app.services import api_key_service, audit_service

router = APIRouter(prefix="/api-keys", tags=["API Keys"])


# ── Scope Metadata (shared by admin & personal dialogs) ───────────────────


@router.get("/scopes")
async def get_scopes(
    _user: dict[str, Any] = Depends(get_current_user),
):
    return api_key_service.get_scopes_metadata()


# ── Personal Self-Service API Keys (must precede /{key_id} routes) ────────


@router.get("/my")
async def list_my_keys(
    q: str = Query(""),
    status: str = Query(""),
    scope: str = Query(""),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await api_key_service.list_api_keys(
        db,
        q=q,
        status=status,
        owner_type="personal",
        scope=scope,
        page=page,
        page_size=page_size,
        only_user_id=current_user["user_id"],
        only_personal=True,
    )


@router.post("/my", status_code=201)
async def create_my_key(
    body: ApiKeyCreate,
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    created = await api_key_service.create_api_key(
        db,
        user=current_user,
        name=body.name,
        description=body.description,
        owner_type="personal",
        scopes=body.scopes,
        rate_limit_rpm=body.rate_limit_rpm,
        monthly_token_quota=body.monthly_token_quota,
        expires_at_str=body.expires_at,
        expires_in_days=body.expires_in_days,
        allowed_ips=body.allowed_ips,
        allowed_kb_ids=body.allowed_kb_ids,
        allowed_models=body.allowed_models,
        personal_mode=True,
    )
    await audit_service.record_audit(
        db,
        action="apikey.personal.create",
        user=current_user,
        resource_type="api_key",
        resource_id=created["id"],
        detail={"name": created["name"], "prefix": created["key_prefix"], "scopes": created["scopes"]},
        request=request,
    )
    return created


@router.get("/my/{key_id}")
async def get_my_key_detail(
    key_id: str,
    days: int = Query(14, ge=1, le=90),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await api_key_service.get_api_key_detail(
        db,
        key_id,
        days=days,
        only_user_id=current_user["user_id"],
        only_personal=True,
    )


@router.put("/my/{key_id}")
async def update_my_key(
    key_id: str,
    body: ApiKeyUpdate,
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    updated = await api_key_service.update_api_key(
        db,
        key_id,
        body.model_dump(exclude_none=True),
        only_user_id=current_user["user_id"],
        personal_mode=True,
    )
    await audit_service.record_audit(
        db,
        action="apikey.personal.update",
        user=current_user,
        resource_type="api_key",
        resource_id=key_id,
        detail={"name": updated["name"], "scopes": updated["scopes"]},
        request=request,
    )
    return updated


@router.post("/my/{key_id}/toggle")
async def toggle_my_key(
    key_id: str,
    body: ApiKeyToggleRequest,
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await api_key_service.toggle_api_key(
        db,
        key_id,
        enabled=body.enabled,
        only_user_id=current_user["user_id"],
        personal_mode=True,
    )
    await audit_service.record_audit(
        db,
        action="apikey.personal.enable" if body.enabled else "apikey.personal.disable",
        user=current_user,
        resource_type="api_key",
        resource_id=key_id,
        detail={"name": res["name"], "status": res["status"]},
        request=request,
    )
    return res


@router.post("/my/{key_id}/rotate")
async def rotate_my_key(
    key_id: str,
    body: ApiKeyRotateRequest,
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await api_key_service.rotate_api_key(
        db,
        key_id,
        user=current_user,
        grace_period_hours=body.grace_period_hours,
        new_name=body.new_name,
        only_user_id=current_user["user_id"],
        personal_mode=True,
    )
    await audit_service.record_audit(
        db,
        action="apikey.personal.rotate",
        user=current_user,
        resource_type="api_key",
        resource_id=res["new_key"]["id"],
        detail={
            "name": res["new_key"]["name"],
            "rotated_from_id": key_id,
            "grace_period_hours": res["grace_period_hours"],
        },
        request=request,
    )
    return res


@router.post("/my/{key_id}/revoke")
async def revoke_my_key(
    key_id: str,
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await api_key_service.revoke_api_key(
        db,
        key_id,
        only_user_id=current_user["user_id"],
        only_personal=True,
    )
    await audit_service.record_audit(
        db,
        action="apikey.personal.revoke",
        user=current_user,
        resource_type="api_key",
        resource_id=key_id,
        detail={"name": res["name"]},
        request=request,
    )
    return res


@router.delete("/my/{key_id}")
async def delete_my_key(
    key_id: str,
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    info = await api_key_service.delete_api_key(
        db,
        key_id,
        only_user_id=current_user["user_id"],
        only_personal=True,
    )
    await audit_service.record_audit(
        db,
        action="apikey.personal.delete",
        user=current_user,
        resource_type="api_key",
        resource_id=key_id,
        detail={"name": info["name"], "prefix": info["key_prefix"]},
        request=request,
    )
    return {"status": "deleted"}


@router.post("/my/{key_id}/verify")
async def verify_my_key(
    key_id: str,
    body: ApiKeyVerifyRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await api_key_service.verify_api_key(
        db,
        key_id,
        raw_key=body.raw_key,
        only_user_id=current_user["user_id"],
        only_personal=True,
    )


# ── Admin Global Governance Routes ────────────────────────────────────────


@router.get("")
async def list_keys(
    q: str = Query(""),
    status: str = Query(""),
    owner_type: str = Query(""),
    scope: str = Query(""),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    _admin: dict[str, Any] = Depends(require_permission(PERM_APIKEYS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    return await api_key_service.list_api_keys(
        db,
        q=q,
        status=status,
        owner_type=owner_type,
        scope=scope,
        page=page,
        page_size=page_size,
    )


@router.post("", status_code=201)
async def create_key(
    body: ApiKeyCreate,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_APIKEYS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    created = await api_key_service.create_api_key(
        db,
        user=admin_user,
        name=body.name,
        description=body.description,
        owner_type=body.owner_type,
        scopes=body.scopes,
        rate_limit_rpm=body.rate_limit_rpm,
        monthly_token_quota=body.monthly_token_quota,
        expires_at_str=body.expires_at,
        expires_in_days=body.expires_in_days,
        allowed_ips=body.allowed_ips,
        allowed_kb_ids=body.allowed_kb_ids,
        allowed_models=body.allowed_models,
    )
    await audit_service.record_audit(
        db,
        action="apikey.create",
        user=admin_user,
        resource_type="api_key",
        resource_id=created["id"],
        detail={
            "name": created["name"],
            "prefix": created["key_prefix"],
            "owner_type": created["owner_type"],
            "scopes": created["scopes"],
        },
        request=request,
    )
    return created


@router.post("/batch-revoke")
async def batch_revoke_keys(
    body: ApiKeyBatchIdsRequest,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_APIKEYS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    res = await api_key_service.batch_revoke_api_keys(db, body.ids)
    await audit_service.record_audit(
        db,
        action="apikey.batch_revoke",
        user=admin_user,
        resource_type="api_key",
        resource_id=",".join(res["ids"][:5]),
        detail={"revoked_count": res["revoked_count"], "ids": res["ids"]},
        request=request,
    )
    return res


@router.post("/batch-delete")
async def batch_delete_keys(
    body: ApiKeyBatchIdsRequest,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_APIKEYS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    res = await api_key_service.batch_delete_api_keys(db, body.ids)
    await audit_service.record_audit(
        db,
        action="apikey.batch_delete",
        user=admin_user,
        resource_type="api_key",
        resource_id=",".join(res["ids"][:5]),
        detail={"deleted_count": res["deleted_count"], "ids": res["ids"]},
        request=request,
    )
    return res


@router.get("/{key_id}")
async def get_key_detail(
    key_id: str,
    days: int = Query(14, ge=1, le=90),
    _admin: dict[str, Any] = Depends(require_permission(PERM_APIKEYS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    return await api_key_service.get_api_key_detail(db, key_id, days=days)


@router.put("/{key_id}")
async def update_key(
    key_id: str,
    body: ApiKeyUpdate,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_APIKEYS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    updated = await api_key_service.update_api_key(
        db, key_id, body.model_dump(exclude_none=True)
    )
    await audit_service.record_audit(
        db,
        action="apikey.update",
        user=admin_user,
        resource_type="api_key",
        resource_id=key_id,
        detail={
            "name": updated["name"],
            "scopes": updated["scopes"],
            "rate_limit_rpm": updated["rate_limit_rpm"],
        },
        request=request,
    )
    return updated


@router.post("/{key_id}/toggle")
async def toggle_key(
    key_id: str,
    body: ApiKeyToggleRequest,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_APIKEYS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    res = await api_key_service.toggle_api_key(db, key_id, enabled=body.enabled)
    await audit_service.record_audit(
        db,
        action="apikey.enable" if body.enabled else "apikey.disable",
        user=admin_user,
        resource_type="api_key",
        resource_id=key_id,
        detail={"name": res["name"], "status": res["status"]},
        request=request,
    )
    return res


@router.post("/{key_id}/rotate")
async def rotate_key(
    key_id: str,
    body: ApiKeyRotateRequest,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_APIKEYS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    res = await api_key_service.rotate_api_key(
        db,
        key_id,
        user=admin_user,
        grace_period_hours=body.grace_period_hours,
        new_name=body.new_name,
    )
    await audit_service.record_audit(
        db,
        action="apikey.rotate",
        user=admin_user,
        resource_type="api_key",
        resource_id=res["new_key"]["id"],
        detail={
            "name": res["new_key"]["name"],
            "rotated_from_id": key_id,
            "grace_period_hours": res["grace_period_hours"],
        },
        request=request,
    )
    return res


@router.post("/{key_id}/verify")
async def verify_key(
    key_id: str,
    body: ApiKeyVerifyRequest,
    _admin: dict[str, Any] = Depends(require_permission(PERM_APIKEYS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    return await api_key_service.verify_api_key(db, key_id, raw_key=body.raw_key)


@router.post("/{key_id}/revoke")
async def revoke_key(
    key_id: str,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_APIKEYS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    res = await api_key_service.revoke_api_key(db, key_id)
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
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_APIKEYS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    info = await api_key_service.delete_api_key(db, key_id)
    await audit_service.record_audit(
        db,
        action="apikey.delete",
        user=admin_user,
        resource_type="api_key",
        resource_id=key_id,
        detail={"name": info["name"], "prefix": info["key_prefix"]},
        request=request,
    )
    return {"status": "deleted"}
