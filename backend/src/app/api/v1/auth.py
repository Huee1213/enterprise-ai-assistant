"""Authentication, profile, avatar, preferences, and admin permissions routes."""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_permission, require_super_admin
from app.core.api_scopes import extract_client_ip
from app.core.config import settings
from app.core.database import get_db
from app.core.exceptions import (
    BadRequestError,
    NotFoundError,
    TooManyRequestsError,
    UnauthorizedError,
)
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
    ChangePasswordRequest,
    LoginRequest,
    PreferencesRequest,
    PublicLoginConfigOut,
    RefreshRequest,
    RegisterUserRequest,
    TokenResponse,
    UpdateAdminPermissionsRequest,
    UpdateProfileRequest,
    UserPublic,
    UserSessionOut,
)
from app.services import audit_service, auth_service, profile_service, user_service

router = APIRouter(prefix="/auth", tags=["Auth"])

ALLOWED_AVATAR_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp"}


def _client_info(request: Request) -> tuple[str, str]:
    ip = extract_client_ip(request)
    ua = request.headers.get("user-agent", "")
    return ip, ua


@router.get("/public-config", response_model=PublicLoginConfigOut)
async def get_public_login_config(db: AsyncSession = Depends(get_db)):
    return await auth_service.get_public_login_config(db)


async def _handle_login(
    db: AsyncSession, body: LoginRequest, request: Request, *, force: bool
) -> dict[str, Any]:
    ip, ua = _client_info(request)
    try:
        res = await auth_service.login(
            db, body.username, body.password, force=force, ip_address=ip, user_agent=ua
        )
    except (UnauthorizedError, TooManyRequestsError) as exc:
        audit_action = (
            "auth.login_locked"
            if exc.code in ("LOGIN_LOCKED", "RATE_LIMITED")
            else "auth.login_failed"
        )
        audit_user = getattr(exc, "_audit_user", None)
        detail: dict[str, Any] = {
            "identifier": body.username.strip()[:100],
            "reason": exc.code,
            "force": force,
        }
        if isinstance(exc.meta, dict):
            if "remaining_attempts" in exc.meta:
                detail["remaining_attempts"] = exc.meta["remaining_attempts"]
            if "retry_after_seconds" in exc.meta:
                detail["retry_after_seconds"] = exc.meta["retry_after_seconds"]
        await audit_service.record_audit(
            db,
            action=audit_action,
            user=audit_user,
            resource_type="user",
            resource_id=(audit_user or {}).get("id", ""),
            detail=detail,
            request=request,
        )
        raise

    await audit_service.record_audit(
        db,
        action="auth.force_login" if force else "auth.login",
        user=res["user"],
        resource_type="user",
        resource_id=res["user"]["id"],
        request=request,
    )
    return res


@router.post("/login", response_model=TokenResponse)
async def login(body: LoginRequest, request: Request, db: AsyncSession = Depends(get_db)):
    return await _handle_login(db, body, request, force=False)


@router.post("/force-login", response_model=TokenResponse)
async def force_login(body: LoginRequest, request: Request, db: AsyncSession = Depends(get_db)):
    return await _handle_login(db, body, request, force=True)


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
    changed_fields: list[str] = []
    if body.password is not None and body.password != "":
        if not body.current_password:
            raise BadRequestError("修改密码需提供当前密码")
        await auth_service.change_user_password(
            db,
            current_user["user_id"],
            body.current_password,
            body.password,
            current_access_jti=current_user.get("access_jti"),
            revoke_others=bool(body.revoke_other_sessions),
        )
        changed_fields.append("password")

    # Never allow self-service department modification (protects department KB ACL & quotas).
    pub = await user_service.update_user(
        db,
        current_user["user_id"],
        display_name=body.display_name,
        email=body.email,
        title=body.title,
        bio=body.bio,
        avatar_url=body.avatar_url,
        phone=body.phone,
    )
    for field in ("display_name", "email", "title", "bio", "avatar_url", "phone"):
        if getattr(body, field) is not None:
            changed_fields.append(field)
    await audit_service.record_audit(
        db,
        action="auth.profile.update",
        user=current_user,
        resource_type="user",
        resource_id=current_user["user_id"],
        detail={"fields": changed_fields},
        request=request,
    )
    return pub


@router.post("/password")
async def change_password(
    body: ChangePasswordRequest,
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await auth_service.change_user_password(
        db,
        current_user["user_id"],
        body.current_password,
        body.new_password,
        current_access_jti=current_user.get("access_jti"),
        revoke_others=body.revoke_other_sessions,
    )
    await audit_service.record_audit(
        db,
        action="auth.password_change",
        user=current_user,
        resource_type="user",
        resource_id=current_user["user_id"],
        detail={
            "revoke_other_sessions": body.revoke_other_sessions,
            "revoked_other_sessions": res["revoked_other_sessions"],
        },
        request=request,
    )
    return res


@router.get("/profile/overview")
async def get_profile_overview(
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await profile_service.get_profile_overview(db, current_user)


@router.get("/profile/usage")
async def get_profile_usage(
    days: int = Query(30, ge=7, le=90),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await profile_service.get_profile_usage(db, current_user["user_id"], days=days)


@router.get("/profile/security-logs")
async def get_profile_security_logs(
    limit: int = Query(30, ge=1, le=100),
    action: str = Query(""),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await profile_service.list_personal_security_logs(
        db, current_user["user_id"], limit=limit, action=action
    )


@router.post("/profile/export")
async def export_profile_data(
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    payload = await profile_service.export_personal_data(db, current_user["user_id"])
    await audit_service.record_audit(
        db,
        action="auth.profile.export",
        user=current_user,
        resource_type="user",
        resource_id=current_user["user_id"],
        request=request,
    )
    content = json.dumps(payload, ensure_ascii=False, indent=2)
    return Response(
        content=content.encode("utf-8"),
        media_type="application/json; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="personal-data-export.json"'},
    )


@router.post("/avatar")
async def upload_avatar(
    request: Request,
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
    auth_service.validate_avatar_image_bytes(content, ext)
    key = f"{current_user['user_id']}_{uuid.uuid4().hex[:12]}{ext}"
    await get_avatar_storage().save_bytes(key, content)
    url = f"/api/files/avatars/{key}"
    pub = await user_service.update_user(db, current_user["user_id"], avatar_url=url)
    await audit_service.record_audit(
        db,
        action="auth.avatar.upload",
        user=current_user,
        resource_type="user",
        resource_id=current_user["user_id"],
        detail={"ext": ext, "size_bytes": len(content)},
        request=request,
    )
    return {"url": url, "user": pub}


@router.delete("/avatar", response_model=UserPublic)
async def remove_avatar(
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    pub = await user_service.update_user(db, current_user["user_id"], avatar_url="")
    await audit_service.record_audit(
        db,
        action="auth.avatar.remove",
        user=current_user,
        resource_type="user",
        resource_id=current_user["user_id"],
        request=request,
    )
    return pub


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
    request: Request,
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    user = (
        await db.execute(select(User).where(User.id == current_user["user_id"]))
    ).scalar_one_or_none()
    if not user:
        raise NotFoundError("用户不存在")
    existing = dict(user.preferences) if isinstance(user.preferences, dict) else {}
    normalized = profile_service.normalize_user_preferences(body.preferences)
    existing.update(normalized)
    user.preferences = existing
    await db.commit()
    if normalized:
        await audit_service.record_audit(
            db,
            action="auth.preferences.update",
            user=current_user,
            resource_type="user",
            resource_id=current_user["user_id"],
            detail={"keys": sorted(normalized.keys())},
            request=request,
        )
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
        email=body.email,
        title=body.title,
        bio=body.bio,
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
