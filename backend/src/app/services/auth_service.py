"""Authentication, session management (Access + Refresh rotation), and default seed service."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.exceptions import BadRequestError, ConflictError, UnauthorizedError
from app.core.permissions import expand_permissions
from app.core.redis import redis_manager
from app.core.security import (
    USERNAME_RE,
    create_access_token,
    create_refresh_token,
    decode_token,
    generate_employee_id,
    hash_password,
    hash_token_jti,
    validate_employee_id,
    validate_password_policy,
    verify_password,
)
from app.models.knowledge import KnowledgeBase
from app.models.user import User, UserSession


def user_to_public(user: User, *, is_online: bool = False, tokens_30d: int = 0) -> dict[str, Any]:
    perms = expand_permissions(user.permissions if isinstance(user.permissions, list) else [])
    return {
        "id": user.id,
        "username": user.username,
        "role": user.role,
        "display_name": user.display_name or user.username,
        "created_at": user.created_at.isoformat() if user.created_at else "",
        "employee_id": user.employee_id,
        "avatar_url": user.avatar_url or "",
        "phone": user.phone or "",
        "department": user.department or "默认部门",
        "tokens_30d": int(tokens_30d),
        "monthly_token_quota": (
            int(user.monthly_token_quota) if user.monthly_token_quota is not None else None
        ),
        "quota_enforce": bool(user.quota_enforce),
        "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
        "is_active": bool(user.is_active),
        "is_online": is_online,
        "is_super_admin": user.role == "super_admin",
        "permissions": perms,
    }


def validate_avatar_url(avatar_url: str) -> None:
    if avatar_url and not (
        avatar_url.startswith("/api/files/avatars/")
        or avatar_url.startswith("http://")
        or avatar_url.startswith("https://")
    ):
        raise BadRequestError("头像链接仅支持 http(s):// 地址或系统上传的头像")


async def issue_tokens(
    db: AsyncSession,
    user: User,
    *,
    ip_address: str = "",
    user_agent: str = "",
) -> dict[str, Any]:
    pub = user_to_public(user, is_online=True)
    access_token, access_jti, access_ttl = create_access_token(pub)
    refresh_token, refresh_jti, refresh_ttl = create_refresh_token(user.id)

    await redis_manager.set_user_session(
        user.id,
        access_jti=access_jti,
        refresh_jti=refresh_jti,
        access_ttl_seconds=access_ttl,
        refresh_ttl_seconds=refresh_ttl,
    )

    session_row = UserSession(
        id=str(uuid.uuid4()),
        user_id=user.id,
        access_jti_hash=hash_token_jti(access_jti),
        refresh_jti_hash=hash_token_jti(refresh_jti),
        ip_address=ip_address[:64],
        user_agent=user_agent[:300],
        expires_at=datetime.now(UTC) + timedelta(seconds=refresh_ttl),
    )
    db.add(session_row)
    user.last_login_at = datetime.now(UTC)
    await db.commit()

    return {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "token_type": "bearer",
        "expires_in": access_ttl,
        "user": pub,
    }


async def login(
    db: AsyncSession,
    username: str,
    password: str,
    *,
    force: bool = False,
    ip_address: str = "",
    user_agent: str = "",
) -> dict[str, Any]:
    identifier = username.strip()
    user = (
        await db.execute(
            select(User).where(or_(User.username == identifier, User.employee_id == identifier))
        )
    ).scalar_one_or_none()
    if not user or not user.is_active:
        raise UnauthorizedError("用户名或密码错误", code="INVALID_CREDENTIALS")
    if not await verify_password(password, user.password_hash):
        raise UnauthorizedError("用户名或密码错误", code="INVALID_CREDENTIALS")

    if not force and await redis_manager.has_active_session(user.id):
        from app.models.platform import Workspace

        ws = (
            await db.execute(select(Workspace).where(Workspace.is_default.is_(True)).limit(1))
        ).scalar_one_or_none()
        sso_enabled = bool(ws.sso_conflict_enabled) if ws is not None else True
        if sso_enabled:
            raise ConflictError("该账号已在别处登录，是否强制登录？", code="SESSION_CONFLICT")

    return await issue_tokens(db, user, ip_address=ip_address, user_agent=user_agent)


async def refresh_tokens(
    db: AsyncSession,
    refresh_token_str: str,
    *,
    ip_address: str = "",
    user_agent: str = "",
) -> dict[str, Any]:
    payload = decode_token(refresh_token_str, expected_type="refresh")
    if payload is None:
        raise UnauthorizedError("刷新令牌无效或已过期", code="INVALID_REFRESH")
    user_id = payload.get("user_id")
    jti = payload.get("jti")
    if not user_id or not jti:
        raise UnauthorizedError("刷新令牌无效", code="INVALID_REFRESH")

    active_refresh = await redis_manager.get_active_refresh_jti(user_id)
    if active_refresh is not None and active_refresh != jti:
        raise UnauthorizedError("账号已在其他地方登录，请重新登录", code="SESSION_REVOKED")
    if active_refresh is None:
        revoked_row = (
            await db.execute(
                select(UserSession.is_revoked).where(
                    UserSession.user_id == user_id,
                    UserSession.refresh_jti_hash == hash_token_jti(jti),
                )
            )
        ).scalar_one_or_none()
        if revoked_row is True:
            raise UnauthorizedError("登录会话已失效，请重新登录", code="SESSION_REVOKED")

    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not user or not user.is_active:
        raise UnauthorizedError("用户不存在或已禁用", code="UNAUTHORIZED")

    return await issue_tokens(db, user, ip_address=ip_address, user_agent=user_agent)


async def logout(user_id: str) -> None:
    await redis_manager.remove_user_session(user_id)


async def create_user_account(
    db: AsyncSession,
    *,
    username: str,
    password: str,
    role: str = "employee",
    display_name: str = "",
    employee_id: str | None = None,
    phone: str = "",
    department: str = "默认部门",
    avatar_url: str = "",
    permissions: list[str] | None = None,
    monthly_token_quota: int | None = None,
    quota_enforce: bool = False,
) -> dict[str, Any]:
    username = username.strip()
    if not USERNAME_RE.match(username):
        raise BadRequestError("用户名需为 3-50 位字母、数字、下划线或连字符")
    pw_err = validate_password_policy(password)
    if pw_err:
        raise BadRequestError(pw_err)
    if display_name and len(display_name) > 100:
        raise BadRequestError("显示名称不超过 100 个字符")
    validate_avatar_url(avatar_url)

    quota_val: int | None = None
    if monthly_token_quota is not None:
        quota_val = int(monthly_token_quota)
        if quota_val < 1_000 or quota_val > 1_000_000_000:
            raise BadRequestError("个人月度 Token 配额须在 1,000 到 1,000,000,000 之间")

    existing = (await db.execute(select(User).where(User.username == username))).scalar_one_or_none()
    if existing:
        raise BadRequestError("用户名已存在")

    if employee_id:
        employee_id = employee_id.strip()
        if not validate_employee_id(employee_id):
            raise BadRequestError("工号格式须为 EMP-XXXXXX 或 ADM-XXXXXX（6位数字）")
        dup = (
            await db.execute(select(User).where(User.employee_id == employee_id))
        ).scalar_one_or_none()
        if dup:
            raise BadRequestError("工号已存在")
    else:
        prefix = "ADM" if role in ("admin", "super_admin") else "EMP"
        while True:
            candidate = generate_employee_id(prefix)
            dup = (
                await db.execute(select(User).where(User.employee_id == candidate))
            ).scalar_one_or_none()
            if not dup:
                employee_id = candidate
                break

    if role not in ("employee", "admin", "super_admin"):
        role = "employee"

    user = User(
        id=str(uuid.uuid4()),
        username=username,
        password_hash=await hash_password(password),
        role=role,
        display_name=display_name.strip() or username,
        employee_id=employee_id,
        avatar_url=avatar_url,
        phone=phone.strip(),
        department=(department or "默认部门").strip()[:100],
        monthly_token_quota=quota_val,
        quota_enforce=bool(quota_enforce) if quota_val is not None else False,
        permissions=expand_permissions(permissions or []),
        is_active=True,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user_to_public(user)


async def seed_defaults() -> None:
    """Idempotently create default super admin and default public knowledge base."""
    async with AsyncSessionLocal() as db:
        admin = (
            await db.execute(select(User).where(User.username == settings.default_admin_username))
        ).scalar_one_or_none()
        if not admin:
            admin = User(
                id=str(uuid.uuid4()),
                username=settings.default_admin_username,
                password_hash=await hash_password(settings.default_admin_password),
                role="super_admin",
                display_name=settings.default_admin_display_name,
                employee_id=settings.default_admin_employee_id,
                is_active=True,
                permissions=[],
                preferences={},
            )
            db.add(admin)
            await db.commit()
            await db.refresh(admin)
        else:
            changed = False
            if admin.role != "super_admin":
                admin.role = "super_admin"
                changed = True
            if not admin.display_name:
                admin.display_name = settings.default_admin_display_name
                changed = True
            if not admin.employee_id or admin.employee_id.startswith("EMP-"):
                admin.employee_id = settings.default_admin_employee_id
                changed = True
            if changed:
                await db.commit()

        # Ensure default public knowledge base exists
        kb = (
            await db.execute(select(KnowledgeBase).limit(1))
        ).scalar_one_or_none()
        if not kb:
            db.add(
                KnowledgeBase(
                    id=str(uuid.uuid4()),
                    name="企业公共知识库",
                    description="全员可访问的默认企业公共知识库，用于存放制度、手册与常见问题文档。",
                    visibility="public",
                    chunk_size=settings.chunk_size,
                    chunk_overlap=settings.chunk_overlap,
                    embedding_model=settings.embedding_model,
                    created_by=admin.id,
                )
            )
            await db.commit()
