"""FastAPI dependencies for authentication and RBAC enforcement."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from fastapi import Depends, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.permissions import expand_permissions, user_has_permission
from app.core.redis import redis_manager
from app.core.security import API_KEY_PREFIX, decode_token, hash_api_key, hash_token_jti
from app.models.platform import ApiKey
from app.models.user import User, UserSession

bearer_scheme = HTTPBearer(auto_error=False)


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Security(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    if credentials is None:
        raise UnauthorizedError("未登录，请先登录")

    token_str = credentials.credentials

    # External API Key authentication (sk-ent-...)
    if token_str.startswith(API_KEY_PREFIX):
        key_hash = hash_api_key(token_str)
        api_key = (
            await db.execute(select(ApiKey).where(ApiKey.key_hash == key_hash))
        ).scalar_one_or_none()
        if api_key is None or api_key.status != "active":
            raise UnauthorizedError("API Key 无效或已失效", code="API_KEY_INVALID")
        exp = _ensure_utc(api_key.expires_at)
        if exp is not None and exp <= datetime.now(UTC):
            raise UnauthorizedError("API Key 无效或已失效", code="API_KEY_INVALID")
        owner = (await db.execute(select(User).where(User.id == api_key.user_id))).scalar_one_or_none()
        if not owner or not owner.is_active:
            raise UnauthorizedError("API Key 无效或已失效", code="API_KEY_INVALID")
        api_key.last_used_at = datetime.now(UTC)
        await db.commit()
        return {
            "id": owner.id,
            "user_id": owner.id,
            "username": owner.username,
            "display_name": owner.display_name or owner.username,
            "role": owner.role,
            "is_super_admin": owner.role == "super_admin",
            "permissions": expand_permissions(
                owner.permissions if isinstance(owner.permissions, list) else []
            ),
            "api_key_id": api_key.id,
            "api_key_scopes": api_key.scopes if isinstance(api_key.scopes, list) else [],
        }

    payload = decode_token(token_str, expected_type="access")
    if payload is None:
        raise UnauthorizedError("登录已过期，请重新登录", code="TOKEN_EXPIRED")

    user_id = payload.get("user_id")
    jti = payload.get("jti")
    if not user_id or not jti:
        raise UnauthorizedError("登录令牌无效")

    # Single-session enforcement via Valkey/Redis, with DB revocation fallback after force-logout
    active_jti = await redis_manager.get_active_access_jti(user_id)
    if active_jti is not None and active_jti != jti:
        raise UnauthorizedError("账号已在其他地方登录，请重新登录", code="SESSION_REVOKED")
    if active_jti is None:
        revoked_row = (
            await db.execute(
                select(UserSession.is_revoked).where(
                    UserSession.user_id == user_id,
                    UserSession.access_jti_hash == hash_token_jti(jti),
                )
            )
        ).scalar_one_or_none()
        if revoked_row is True:
            raise UnauthorizedError("登录会话已失效，请重新登录", code="SESSION_REVOKED")

    # Fetch live role/permissions so permission edits take effect immediately
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not user or not user.is_active:
        raise UnauthorizedError("账号不存在或已禁用")

    await redis_manager.touch_user_online(user_id)

    return {
        "id": user.id,
        "user_id": user.id,
        "username": user.username,
        "display_name": user.display_name or user.username,
        "role": user.role,
        "is_super_admin": user.role == "super_admin",
        "permissions": expand_permissions(user.permissions if isinstance(user.permissions, list) else []),
        "access_jti": jti,
    }


async def require_admin(current_user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
    if current_user.get("role") not in ("admin", "super_admin"):
        raise ForbiddenError("需要管理员权限")
    return current_user


async def require_super_admin(
    current_user: dict[str, Any] = Depends(get_current_user),
) -> dict[str, Any]:
    if current_user.get("role") != "super_admin":
        raise ForbiddenError("需要系统超级管理员权限")
    return current_user


def require_permission(perm: str) -> Callable[..., Any]:
    async def _checker(
        current_user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if not user_has_permission(current_user, perm):
            raise ForbiddenError(f"缺少操作权限: {perm}")
        return current_user

    return _checker


def require_any_permission(*perms: str) -> Callable[..., Any]:
    async def _checker(
        current_user: dict[str, Any] = Depends(get_current_user),
    ) -> dict[str, Any]:
        if any(user_has_permission(current_user, p) for p in perms):
            return current_user
        raise ForbiddenError("没有访问此资源的权限")

    return _checker
