"""Authentication, session management (Access + Refresh rotation), and default seed service."""

from __future__ import annotations

import hashlib
import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.exceptions import (
    BadRequestError,
    ConflictError,
    NotFoundError,
    TooManyRequestsError,
    UnauthorizedError,
)
from app.core.permissions import expand_permissions
from app.core.redis import LOGIN_IP_RL_PREFIX, redis_manager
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
from app.core.storage import get_avatar_storage
from app.models.knowledge import KnowledgeBase
from app.models.user import User, UserSession

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_RE = re.compile(r"^[+\d\-\s()]{5,30}$")
LOCAL_AVATAR_PREFIX = "/api/files/avatars/"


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
        "email": getattr(user, "email", "") or "",
        "title": getattr(user, "title", "") or "",
        "bio": getattr(user, "bio", "") or "",
        "department": user.department or "默认部门",
        "tokens_30d": int(tokens_30d),
        "monthly_token_quota": (
            int(user.monthly_token_quota) if user.monthly_token_quota is not None else None
        ),
        "quota_enforce": bool(user.quota_enforce),
        "password_updated_at": (
            user.password_updated_at.isoformat()
            if getattr(user, "password_updated_at", None)
            else None
        ),
        "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
        "is_active": bool(user.is_active),
        "is_online": is_online,
        "is_super_admin": user.role == "super_admin",
        "permissions": perms,
    }


def validate_avatar_url(avatar_url: str) -> None:
    if avatar_url and not (
        avatar_url.startswith(LOCAL_AVATAR_PREFIX)
        or avatar_url.startswith("http://")
        or avatar_url.startswith("https://")
    ):
        raise BadRequestError("头像链接仅支持 http(s):// 地址或系统上传的头像")


def validate_email(email: str) -> str:
    cleaned = (email or "").strip()
    if not cleaned:
        return ""
    if len(cleaned) > 160 or not EMAIL_RE.match(cleaned):
        raise BadRequestError("邮箱格式无效")
    return cleaned


def validate_phone(phone: str) -> str:
    cleaned = (phone or "").strip()
    if not cleaned:
        return ""
    if len(cleaned) > 30 or not PHONE_RE.match(cleaned):
        raise BadRequestError("电话号码格式无效")
    return cleaned


def validate_avatar_image_bytes(content: bytes, ext: str) -> None:
    """Validate uploaded avatar magic bytes match allowed image formats."""
    if not content:
        raise BadRequestError("上传文件为空")
    ext_l = (ext or "").lower()
    if ext_l == ".png":
        valid = content.startswith(b"\x89PNG\r\n\x1a\n")
    elif ext_l in (".jpg", ".jpeg"):
        valid = content.startswith(b"\xff\xd8\xff")
    elif ext_l == ".gif":
        valid = content.startswith((b"GIF87a", b"GIF89a"))
    elif ext_l == ".webp":
        valid = len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WEBP"
    else:
        valid = False
    if not valid:
        raise BadRequestError("上传文件不是有效的图片内容")


async def cleanup_local_avatar(avatar_url: str | None) -> None:
    """Best-effort delete of a replaced or removed local avatar file."""
    if not avatar_url or not avatar_url.startswith(LOCAL_AVATAR_PREFIX):
        return
    key = avatar_url[len(LOCAL_AVATAR_PREFIX) :].split("?", 1)[0].strip()
    if not key:
        return
    try:
        await get_avatar_storage().delete(key)
    except Exception:
        pass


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


def _login_lock_key(identifier: str, ip_address: str) -> str:
    raw = f"{identifier.strip().lower()}|{(ip_address or 'unknown').strip()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _mask_ip(ip: str) -> str:
    cleaned = (ip or "").strip()
    if not cleaned:
        return ""
    if cleaned in ("127.0.0.1", "::1"):
        return cleaned
    if "." in cleaned and ":" not in cleaned:
        parts = cleaned.split(".")
        if len(parts) == 4:
            return f"{parts[0]}.{parts[1]}.*.*"
    if ":" in cleaned:
        parts = [p for p in cleaned.split(":") if p]
        if len(parts) >= 2:
            return f"{parts[0]}:{parts[1]}::*"
    return "***"


def _parse_user_agent_summary(ua: str) -> str:
    raw = (ua or "").strip()
    if not raw:
        return "未知设备"
    lower = raw.lower()
    if "windows" in lower:
        os_name = "Windows"
    elif "mac os" in lower or "macintosh" in lower:
        os_name = "macOS"
    elif "iphone" in lower or "ipad" in lower:
        os_name = "iOS"
    elif "android" in lower:
        os_name = "Android"
    elif "linux" in lower:
        os_name = "Linux"
    else:
        os_name = "未知设备"

    if "edg/" in lower:
        browser = "Edge"
    elif "chrome/" in lower:
        browser = "Chrome"
    elif "firefox/" in lower:
        browser = "Firefox"
    elif "safari/" in lower and "chrome/" not in lower:
        browser = "Safari"
    elif "curl" in lower or "python" in lower or "httpx" in lower:
        browser = "API 客户端"
    else:
        browser = "浏览器"
    return f"{browser} · {os_name}"


async def _find_user_for_login(db: AsyncSession, identifier: str) -> User | None:
    if not identifier:
        return None
    user = (
        await db.execute(
            select(User).where(or_(User.username == identifier, User.employee_id == identifier))
        )
    ).scalar_one_or_none()
    if user is not None:
        return user
    if "@" in identifier:
        rows = (
            await db.execute(
                select(User).where(func.lower(User.email) == identifier.lower()).limit(2)
            )
        ).scalars().all()
        if len(rows) == 1:
            return rows[0]
    return None


async def _get_active_session_summary(db: AsyncSession, user_id: str) -> dict[str, str] | None:
    row: UserSession | None = None
    active_jti = await redis_manager.get_active_access_jti(user_id)
    if active_jti:
        row = (
            await db.execute(
                select(UserSession)
                .where(
                    UserSession.user_id == user_id,
                    UserSession.access_jti_hash == hash_token_jti(active_jti),
                )
                .limit(1)
            )
        ).scalar_one_or_none()
    if row is None:
        row = (
            await db.execute(
                select(UserSession)
                .where(UserSession.user_id == user_id, UserSession.is_revoked.is_(False))
                .order_by(UserSession.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
    if row is None:
        return None
    return {
        "device_label": _parse_user_agent_summary(row.user_agent),
        "ip_masked": _mask_ip(row.ip_address),
        "logged_in_at": row.created_at.isoformat() if row.created_at else "",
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
    rl = await redis_manager.check_rate_limit_with_info(
        f"{LOGIN_IP_RL_PREFIX}{ip_address or 'unknown'}",
        settings.login_ip_rate_limit_per_min,
        60,
    )
    if not rl["allowed"]:
        retry_after = int(rl["retry_after"])
        raise TooManyRequestsError(
            "登录请求过于频繁，请稍后再试",
            code="RATE_LIMITED",
            headers={"Retry-After": str(retry_after)},
            meta={"retry_after_seconds": retry_after},
        )

    lock_key = _login_lock_key(identifier, ip_address)
    lock_ttl = await redis_manager.get_login_lock_ttl(lock_key)
    if lock_ttl > 0:
        locked_user = await _find_user_for_login(db, identifier)
        exc = TooManyRequestsError(
            f"连续登录失败次数过多，请 {lock_ttl} 秒后重试",
            code="LOGIN_LOCKED",
            headers={"Retry-After": str(lock_ttl)},
            meta={
                "retry_after_seconds": lock_ttl,
                "max_attempts": settings.login_max_attempts,
            },
        )
        if locked_user is not None:
            exc._audit_user = {"id": locked_user.id, "username": locked_user.username}  # type: ignore[attr-defined]
        raise exc

    user = await _find_user_for_login(db, identifier)
    password_ok = bool(user is not None and await verify_password(password, user.password_hash))
    if not password_ok:
        fail_info = await redis_manager.record_login_failure(
            lock_key,
            settings.login_max_attempts,
            settings.login_attempt_window_seconds,
            settings.login_lockout_seconds,
        )
        if fail_info["locked"]:
            retry_after = int(fail_info["retry_after"])
            exc = TooManyRequestsError(
                f"连续登录失败次数过多，请 {retry_after} 秒后重试",
                code="LOGIN_LOCKED",
                headers={"Retry-After": str(retry_after)},
                meta={
                    "retry_after_seconds": retry_after,
                    "max_attempts": settings.login_max_attempts,
                    "just_locked": True,
                },
            )
            if user is not None:
                exc._audit_user = {"id": user.id, "username": user.username}  # type: ignore[attr-defined]
            raise exc
        err = UnauthorizedError(
            "用户名或密码错误",
            code="INVALID_CREDENTIALS",
            meta={
                "remaining_attempts": int(fail_info["remaining_attempts"]),
                "max_attempts": settings.login_max_attempts,
            },
        )
        if user is not None:
            err._audit_user = {"id": user.id, "username": user.username}  # type: ignore[attr-defined]
        raise err

    assert user is not None
    if not user.is_active:
        await redis_manager.clear_login_failures(lock_key)
        disabled_err = UnauthorizedError("该账号已被停用，请联系管理员", code="ACCOUNT_DISABLED")
        disabled_err._audit_user = {"id": user.id, "username": user.username}  # type: ignore[attr-defined]
        raise disabled_err

    await redis_manager.clear_login_failures(lock_key)

    if not force and await redis_manager.has_active_session(user.id):
        from app.services import workspace_service

        ws = await workspace_service.get_effective_workspace(db, user.id)
        sso_enabled = bool(ws.sso_conflict_enabled)
        if sso_enabled:
            active_session = await _get_active_session_summary(db, user.id)
            raise ConflictError(
                "该账号已在别处登录，是否强制登录？",
                code="SESSION_CONFLICT",
                meta={"active_session": active_session} if active_session else None,
            )

    return await issue_tokens(db, user, ip_address=ip_address, user_agent=user_agent)


async def get_public_login_config(db: AsyncSession) -> dict[str, Any]:
    from app.services import workspace_service

    rows = await workspace_service.ensure_default_workspaces(db)
    default_ws = next((w for w in rows if w.is_default), rows[0])
    return {
        "app_name": settings.app_name,
        "app_version": settings.app_version,
        "workspace_name": default_ws.name,
        "sso_conflict_enabled": bool(default_ws.sso_conflict_enabled),
        "supported_identifiers": ["username", "employee_id", "email"],
        "access_token_expire_minutes": settings.access_token_expire_minutes,
        "refresh_token_expire_days": settings.refresh_token_expire_days,
        "login_max_attempts": settings.login_max_attempts,
        "login_lockout_seconds": settings.login_lockout_seconds,
        "password_min_length": 8,
        "password_max_length": 128,
    }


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


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


async def logout(user_id: str, db: AsyncSession | None = None) -> None:
    await redis_manager.remove_user_session(user_id)
    if db is not None:
        await db.execute(
            update(UserSession)
            .where(UserSession.user_id == user_id, UserSession.is_revoked.is_(False))
            .values(is_revoked=True)
        )
        await db.commit()


async def list_user_sessions(
    db: AsyncSession,
    user_id: str,
    current_access_jti: str | None = None,
    limit: int = 20,
) -> list[dict[str, Any]]:
    rows = (
        await db.execute(
            select(UserSession)
            .where(UserSession.user_id == user_id)
            .order_by(UserSession.created_at.desc())
            .limit(limit)
        )
    ).scalars().all()

    active_jti = await redis_manager.get_active_access_jti(user_id)
    active_hash = hash_token_jti(active_jti) if active_jti else ""
    current_hash = hash_token_jti(current_access_jti) if current_access_jti else ""
    now = datetime.now(UTC)

    out: list[dict[str, Any]] = []
    for row in rows:
        is_current = bool(current_hash and row.access_jti_hash == current_hash)
        exp = _ensure_utc(row.expires_at)
        is_expired = bool(exp and exp <= now)
        if row.is_revoked:
            status = "revoked"
        elif is_expired:
            status = "expired"
        elif (active_hash and row.access_jti_hash == active_hash) or (
            not active_hash and is_current
        ):
            status = "active"
        else:
            status = "replaced"
        out.append(
            {
                "id": row.id,
                "ip_address": row.ip_address or "",
                "user_agent": row.user_agent or "",
                "created_at": row.created_at.isoformat() if row.created_at else "",
                "expires_at": exp.isoformat() if exp else "",
                "is_revoked": bool(row.is_revoked),
                "is_current": is_current,
                "status": status,
            }
        )
    return out


async def revoke_user_session(
    db: AsyncSession, user_id: str, session_id: str
) -> dict[str, Any]:
    row = (
        await db.execute(
            select(UserSession).where(UserSession.id == session_id, UserSession.user_id == user_id)
        )
    ).scalar_one_or_none()
    if not row:
        raise NotFoundError("会话不存在")
    row.is_revoked = True
    await db.commit()

    active_jti = await redis_manager.get_active_access_jti(user_id)
    revoked_active = bool(active_jti and hash_token_jti(active_jti) == row.access_jti_hash)
    if revoked_active:
        await redis_manager.remove_user_session(user_id)
    return {
        "status": "ok",
        "session_id": session_id,
        "revoked_active": revoked_active,
    }


async def revoke_other_sessions(
    db: AsyncSession, user_id: str, current_access_jti: str | None = None
) -> dict[str, Any]:
    stmt = update(UserSession).where(
        UserSession.user_id == user_id,
        UserSession.is_revoked.is_(False),
    )
    if current_access_jti:
        stmt = stmt.where(UserSession.access_jti_hash != hash_token_jti(current_access_jti))
    res = await db.execute(stmt.values(is_revoked=True))
    await db.commit()
    return {"status": "ok", "revoked_count": int(res.rowcount or 0)}


async def change_user_password(
    db: AsyncSession,
    user_id: str,
    current_password: str,
    new_password: str,
    *,
    current_access_jti: str | None = None,
    revoke_others: bool = True,
) -> dict[str, Any]:
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not user:
        raise NotFoundError("用户不存在")
    if not await verify_password(current_password, user.password_hash):
        raise BadRequestError("当前密码不正确")
    if new_password == current_password:
        raise BadRequestError("新密码不能与当前密码相同")
    pw_err = validate_password_policy(new_password)
    if pw_err:
        raise BadRequestError(pw_err)
    now = datetime.now(UTC)
    user.password_hash = await hash_password(new_password)
    user.password_updated_at = now
    await db.commit()

    revoked_count = 0
    if revoke_others:
        res = await revoke_other_sessions(db, user_id, current_access_jti=current_access_jti)
        revoked_count = int(res.get("revoked_count", 0))
    return {
        "status": "ok",
        "password_updated_at": now.isoformat(),
        "revoked_other_sessions": revoked_count,
    }


async def create_user_account(
    db: AsyncSession,
    *,
    username: str,
    password: str,
    role: str = "employee",
    display_name: str = "",
    employee_id: str | None = None,
    phone: str = "",
    email: str = "",
    title: str = "",
    bio: str = "",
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
    cleaned_phone = validate_phone(phone)
    cleaned_email = validate_email(email)
    cleaned_title = (title or "").strip()[:100]
    cleaned_bio = (bio or "").strip()[:500]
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
        phone=cleaned_phone,
        email=cleaned_email,
        title=cleaned_title,
        bio=cleaned_bio,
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
