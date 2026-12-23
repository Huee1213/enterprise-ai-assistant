"""FastAPI dependencies for authentication and RBAC enforcement."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import Depends, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.permissions import expand_permissions, user_has_permission
from app.core.redis import redis_manager
from app.core.security import decode_token
from app.models.user import User

bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Security(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    if credentials is None:
        raise UnauthorizedError("未登录，请先登录")

    token_str = credentials.credentials
    payload = decode_token(token_str, expected_type="access")
    if payload is None:
        raise UnauthorizedError("登录已过期，请重新登录", code="TOKEN_EXPIRED")

    user_id = payload.get("user_id")
    jti = payload.get("jti")
    if not user_id or not jti:
        raise UnauthorizedError("登录令牌无效")

    # Single-session enforcement via Valkey/Redis
    active_jti = await redis_manager.get_active_access_jti(user_id)
    if active_jti is not None and active_jti != jti:
        raise UnauthorizedError("账号已在其他地方登录，请重新登录", code="SESSION_REVOKED")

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
