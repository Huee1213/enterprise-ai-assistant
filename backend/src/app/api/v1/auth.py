"""Authentication, profile, avatar, preferences, and admin permissions routes."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Request, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_permission, require_super_admin
from app.core.config import settings
from app.core.database import get_db
from app.core.exceptions import BadRequestError, NotFoundError
from app.core.permissions import (
    PERM_ADMIN_MANAGE,
    PERM_ADMIN_VIEW,
    PERM_GROUPS,
    PERM_TEMPLATES,
)
from app.core.redis import redis_manager
from app.core.storage import get_avatar_storage
from app.models.user import User
from app.schemas import (
    LoginRequest,
    PreferencesRequest,
    RefreshRequest,
    RegisterUserRequest,
    TokenResponse,
    UpdateAdminPermissionsRequest,
    UpdateProfileRequest,
    UserPublic,
    UserSessionOut,
)
from app.services import audit_service, auth_service, user_service

router = APIRouter(prefix="/auth", tags=["Auth"])

ALLOWED_AVATAR_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp"}


def _client_info(request: Request) -> tuple[str, str]:
    fwd = request.headers.get("x-forwarded-for", "")
    ip = fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "")
    ua = request.headers.get("user-agent", "")
    return ip, ua


@router.post("/login", response_model=TokenResponse)
async def login(body: LoginRequest, request: Request, db: AsyncSession = Depends(get_db)):
    ip, ua = _client_info(request)
    res = await auth_service.login(
        db, body.username, body.password, force=False, ip_address=ip, user_agent=ua
    )
    await audit_service.record_audit(
        db,
        action="auth.login",
        user=res["user"],
        resource_type="user",
        resource_id=res["user"]["id"],
        request=request,
    )
    return res


@router.post("/force-login", response_model=TokenResponse)
async def force_login(body: LoginRequest, request: Request, db: AsyncSession = Depends(get_db)):
    ip, ua = _client_info(request)
    res = await auth_service.login(
        db, body.username, body.password, force=True, ip_address=ip, user_agent=ua
    )
    await audit_service.record_audit(
        db,
        action="auth.force_login",
        user=res["user"],
        resource_type="user",
        resource_id=res["user"]["id"],
        request=request,
    )
    return res


@router.post("/refresh", response_model=TokenResponse)
async def refresh(body: RefreshRequest, request: Request, db: AsyncSession = Depends(get_db)):
    ip, ua = _client_info(request)
    return await auth_service.refresh_tokens(
        db, body.refresh_token, ip_address=ip, user_agent=ua
    )


@router.post("/logout")
async def logout(
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await auth_service.logout(current_user["user_id"], db=db)
    await audit_service.record_audit(
        db,
        action="auth.logout",
        user=current_user,
        resource_type="user",
        resource_id=current_user["user_id"],
        request=request,
    )
    return {"status": "ok"}


@router.get("/sessions", response_model=list[UserSessionOut])
async def list_sessions(
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await auth_service.list_user_sessions(
        db,
        current_user["user_id"],
        current_access_jti=current_user.get("access_jti"),
    )


@router.post("/sessions/revoke-others")
async def revoke_other_sessions(
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await auth_service.revoke_other_sessions(
        db,
        current_user["user_id"],
        current_access_jti=current_user.get("access_jti"),
    )
    await audit_service.record_audit(
        db,
        action="auth.session.revoke_others",
        user=current_user,
        resource_type="user",
        resource_id=current_user["user_id"],
        detail={"revoked_count": res["revoked_count"]},
        request=request,
    )
    return res


@router.delete("/sessions/{session_id}")
async def revoke_session(
    session_id: str,
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await auth_service.revoke_user_session(db, current_user["user_id"], session_id)
    await audit_service.record_audit(
        db,
        action="auth.session.revoke",
        user=current_user,
        resource_type="user",
        resource_id=current_user["user_id"],
        detail={"session_id": session_id, "revoked_active": res["revoked_active"]},
        request=request,
    )
    return res


@router.get("/me", response_model=UserPublic)
async def get_me(
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    user = (
        await db.execute(select(User).where(User.id == current_user["user_id"]))
    ).scalar_one_or_none()
    if not user:
        raise NotFoundError("用户不存在")
    return auth_service.user_to_public(
        user,
        is_online=await redis_manager.is_user_online(user.id),
        tokens_30d=await user_service.get_user_tokens_30d(db, user.id),
    )


@router.put("/profile", response_model=UserPublic)
async def update_profile(
    body: UpdateProfileRequest,
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    pub = await user_service.update_user(
        db,
        current_user["user_id"],
        display_name=body.display_name,
        password=body.password,
        avatar_url=body.avatar_url,
        phone=body.phone,
        department=body.department,
    )
    await audit_service.record_audit(
        db,
        action="auth.profile.update",
        user=current_user,
        resource_type="user",
        resource_id=current_user["user_id"],
        request=request,
    )
    return pub


@router.post("/avatar")
async def upload_avatar(
    file: UploadFile = File(...),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    filename = file.filename or "avatar.png"
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_AVATAR_EXTS:
        raise BadRequestError("仅支持 JPG、PNG、GIF、WebP 格式图片")
    content = await file.read()
    max_bytes = settings.max_avatar_size_mb * 1024 * 1024
    if len(content) > max_bytes:
        raise BadRequestError(f"头像大小不能超过 {settings.max_avatar_size_mb}MB")
    key = f"{current_user['user_id']}_{uuid.uuid4().hex[:12]}{ext}"
    await get_avatar_storage().save_bytes(key, content)
    url = f"/api/files/avatars/{key}"
    await user_service.update_user(db, current_user["user_id"], avatar_url=url)
    return {"url": url}


@router.get("/preferences")
async def get_preferences(
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    user = (
        await db.execute(select(User).where(User.id == current_user["user_id"]))
    ).scalar_one_or_none()
    return {"preferences": (user.preferences if user and isinstance(user.preferences, dict) else {})}


@router.put("/preferences")
async def update_preferences(
    body: PreferencesRequest,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    user = (
        await db.execute(select(User).where(User.id == current_user["user_id"]))
    ).scalar_one_or_none()
    if not user:
        raise NotFoundError("用户不存在")
    existing = dict(user.preferences) if isinstance(user.preferences, dict) else {}
    existing.update(body.preferences)
    user.preferences = existing
    await db.commit()
    return {"preferences": existing}


@router.get("/permissions")
async def get_permissions(current_user: dict[str, Any] = Depends(get_current_user)):
    return {"groups": PERM_GROUPS, "templates": PERM_TEMPLATES}


@router.get("/admins", response_model=list[UserPublic])
async def list_admins(
    _admin: dict[str, Any] = Depends(require_permission(PERM_ADMIN_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    return await user_service.list_admins(db)


@router.post("/admins", response_model=UserPublic)
async def create_admin(
    body: RegisterUserRequest,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_super_admin),
    db: AsyncSession = Depends(get_db),
):
    pub = await auth_service.create_user_account(
        db,
        username=body.username,
        password=body.password,
        role="admin",
        display_name=body.display_name,
        employee_id=body.employee_id,
        phone=body.phone,
        department=body.department,
        permissions=body.permissions,
        monthly_token_quota=body.monthly_token_quota,
        quota_enforce=body.quota_enforce,
    )
    await audit_service.record_audit(
        db,
        action="admin.create",
        user=admin_user,
        resource_type="user",
        resource_id=pub["id"],
        detail={
            "username": pub["username"],
            "department": pub["department"],
            "permissions_count": len(pub["permissions"]),
            "monthly_token_quota": pub["monthly_token_quota"],
            "quota_enforce": pub["quota_enforce"],
        },
        request=request,
    )
    return pub


@router.put("/admins/{user_id}/permissions", response_model=UserPublic)
async def update_admin_permissions(
    user_id: str,
    body: UpdateAdminPermissionsRequest,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_ADMIN_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    pub = await user_service.update_admin_permissions(db, user_id, body.permissions)
    await audit_service.record_audit(
        db,
        action="admin.permissions.update",
        user=admin_user,
        resource_type="user",
        resource_id=user_id,
        detail={"permissions": pub["permissions"]},
        request=request,
    )
    return pub
