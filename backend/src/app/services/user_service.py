"""User management and per-user conversation/memory administration service."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    BadRequestError,
    ForbiddenError,
    NotFoundError,
    TooManyRequestsError,
)
from app.core.permissions import expand_permissions
from app.core.redis import redis_manager
from app.core.security import hash_password, validate_employee_id, validate_password_policy
from app.models.audit import LlmUsageLog
from app.models.chat import Conversation, ConversationSummary, MemoryFact, Message
from app.models.knowledge import Document, KBMember, KnowledgeBase
from app.models.user import User, UserSession
from app.services.auth_service import (
    cleanup_local_avatar,
    create_user_account,
    user_to_public,
    validate_avatar_url,
    validate_email,
    validate_phone,
)

_IMPORT_HEADER_MAP: dict[str, str] = {
    "employee_id": "employee_id",
    "employeeid": "employee_id",
    "工号": "employee_id",
    "id": "employee_id",
    "username": "username",
    "用户名": "username",
    "账号": "username",
    "login": "username",
    "user": "username",
    "display_name": "display_name",
    "displayname": "display_name",
    "姓名": "display_name",
    "显示名称": "display_name",
    "name": "display_name",
    "department": "department",
    "部门": "department",
    "所属部门": "department",
    "phone": "phone",
    "手机号": "phone",
    "电话": "phone",
    "password": "password",
    "密码": "password",
    "初始密码": "password",
    "pwd": "password",
    "monthly_token_quota": "monthly_token_quota",
    "月配额": "monthly_token_quota",
    "30日配额": "monthly_token_quota",
    "配额": "monthly_token_quota",
    "quota": "monthly_token_quota",
    "quota_enforce": "quota_enforce",
    "超额硬限流": "quota_enforce",
    "硬限流": "quota_enforce",
}

_KB_ROLE_RANK = {"super_admin": -1, "owner": 0, "editor": 1, "viewer": 2, "public": 3}


def _normalize_import_row(item: dict[str, Any]) -> dict[str, Any]:
    normalized: dict[str, Any] = {}
    for raw_k, val in item.items():
        key = str(raw_k or "").strip().lower()
        mapped = _IMPORT_HEADER_MAP.get(key) or _IMPORT_HEADER_MAP.get(str(raw_k or "").strip())
        if mapped:
            normalized[mapped] = val
    return normalized


def _parse_quota_value(raw: Any) -> int | None:
    if raw is None:
        return None
    s = str(raw).strip().replace(",", "").replace(" ", "")
    if not s:
        return None
    upper = s.upper()
    multiplier = 1
    if upper.endswith("M"):
        multiplier = 1_000_000
        upper = upper[:-1]
    elif upper.endswith("K"):
        multiplier = 1_000
        upper = upper[:-1]
    try:
        val = int(round(float(upper) * multiplier))
    except ValueError as exc:
        raise BadRequestError(f"月配额格式无效: {raw}") from exc
    if val < 1_000 or val > 1_000_000_000:
        raise BadRequestError("个人月度 Token 配额须在 1,000 到 1,000,000,000 之间")
    return val


def _parse_bool_flag(raw: Any) -> bool:
    if isinstance(raw, bool):
        return raw
    return str(raw or "").strip().lower() in ("1", "true", "yes", "y", "是", "开启")


async def get_user_tokens_30d(db: AsyncSession, user_id: str) -> int:
    cutoff = datetime.now(UTC) - timedelta(days=30)
    total = (
        await db.execute(
            select(func.coalesce(func.sum(LlmUsageLog.total_tokens), 0)).where(
                LlmUsageLog.user_id == user_id, LlmUsageLog.created_at >= cutoff
            )
        )
    ).scalar() or 0
    return int(total)


async def list_users(db: AsyncSession) -> list[dict[str, Any]]:
    cutoff = datetime.now(UTC) - timedelta(days=30)
    tok_rows = (
        await db.execute(
            select(LlmUsageLog.user_id, func.coalesce(func.sum(LlmUsageLog.total_tokens), 0))
            .where(LlmUsageLog.created_at >= cutoff, LlmUsageLog.user_id.is_not(None))
            .group_by(LlmUsageLog.user_id)
        )
    ).all()
    tok_map = {str(r[0]): int(r[1]) for r in tok_rows}

    rows = (await db.execute(select(User).order_by(User.created_at.desc()))).scalars().all()
    out = []
    for u in rows:
        online = await redis_manager.is_user_online(u.id)
        out.append(user_to_public(u, is_online=online, tokens_30d=tok_map.get(u.id, 0)))
    return out


async def list_admins(db: AsyncSession) -> list[dict[str, Any]]:
    rows = (
        await db.execute(
            select(User)
            .where(User.role.in_(["admin", "super_admin"]))
            .order_by(User.created_at.desc())
        )
    ).scalars().all()
    out = []
    for u in rows:
        online = await redis_manager.is_user_online(u.id)
        out.append(user_to_public(u, is_online=online))
    return out


async def update_user(
    db: AsyncSession,
    user_id: str,
    *,
    display_name: str | None = None,
    password: str | None = None,
    employee_id: str | None = None,
    avatar_url: str | None = None,
    phone: str | None = None,
    email: str | None = None,
    title: str | None = None,
    bio: str | None = None,
    department: str | None = None,
    role: str | None = None,
    is_active: bool | None = None,
    monthly_token_quota: int | None = None,
    clear_monthly_token_quota: bool = False,
    quota_enforce: bool | None = None,
    actor_user_id: str | None = None,
    actor_is_super_admin: bool | None = None,
) -> dict[str, Any]:
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not user:
        raise NotFoundError("用户不存在")

    # Enforce privilege hierarchy when invoked from admin routes
    if actor_is_super_admin is not None:
        if user.role == "super_admin" and actor_user_id != user.id:
            raise ForbiddenError("不能修改系统超级管理员账号")
        if user.role == "admin" and not actor_is_super_admin and actor_user_id != user.id:
            raise ForbiddenError("只有超级管理员可以修改管理员账号")
        if is_active is False and (user.id == actor_user_id or user.role == "super_admin"):
            raise BadRequestError("不能停用当前登录账号或超级管理员")

    old_avatar_url = user.avatar_url or ""
    avatar_changed = False

    if display_name is not None:
        cleaned_name = display_name.strip()[:100]
        user.display_name = cleaned_name or user.username
    if password is not None and password != "":
        pw_err = validate_password_policy(password)
        if pw_err:
            raise BadRequestError(pw_err)
        user.password_hash = await hash_password(password)
        user.password_updated_at = datetime.now(UTC)
    if employee_id is not None and employee_id.strip():
        eid = employee_id.strip()
        if not validate_employee_id(eid):
            raise BadRequestError("工号格式须为 EMP-XXXXXX 或 ADM-XXXXXX（6位数字）")
        dup = (
            await db.execute(select(User).where(User.employee_id == eid, User.id != user_id))
        ).scalar_one_or_none()
        if dup:
            raise BadRequestError("工号已被使用")
        user.employee_id = eid
    if avatar_url is not None:
        validate_avatar_url(avatar_url)
        if avatar_url != old_avatar_url:
            user.avatar_url = avatar_url
            avatar_changed = True
    if phone is not None:
        user.phone = validate_phone(phone)
    if email is not None:
        user.email = validate_email(email)
    if title is not None:
        user.title = title.strip()[:100]
    if bio is not None:
        user.bio = bio.strip()[:500]
    if department is not None:
        user.department = department.strip()[:100] or "默认部门"
    if role in ("employee", "admin") and user.role != "super_admin":
        if role == "employee" and user.role == "admin":
            user.permissions = []
        user.role = role
    if is_active is not None and user.role != "super_admin":
        user.is_active = is_active
        if not is_active:
            await redis_manager.remove_user_session(user.id)
            await db.execute(
                update(UserSession)
                .where(UserSession.user_id == user.id, UserSession.is_revoked.is_(False))
                .values(is_revoked=True)
            )
    if clear_monthly_token_quota:
        user.monthly_token_quota = None
        user.quota_enforce = False
    elif monthly_token_quota is not None:
        quota_val = int(monthly_token_quota)
        if quota_val < 1_000 or quota_val > 1_000_000_000:
            raise BadRequestError("个人月度 Token 配额须在 1,000 到 1,000,000,000 之间")
        user.monthly_token_quota = quota_val
    if quota_enforce is not None:
        user.quota_enforce = bool(quota_enforce) if user.monthly_token_quota is not None else False
    elif user.monthly_token_quota is None:
        user.quota_enforce = False

    await db.commit()
    if avatar_changed and old_avatar_url:
        await cleanup_local_avatar(old_avatar_url)
    await db.refresh(user)
    return user_to_public(
        user,
        is_online=await redis_manager.is_user_online(user.id),
        tokens_30d=await get_user_tokens_30d(db, user.id),
    )


async def update_admin_permissions(
    db: AsyncSession, user_id: str, permissions: list[str]
) -> dict[str, Any]:
    user = (
        await db.execute(select(User).where(User.id == user_id, User.role == "admin"))
    ).scalar_one_or_none()
    if not user:
        raise NotFoundError("管理员不存在")
    user.permissions = expand_permissions(permissions)
    await db.commit()
    await db.refresh(user)
    return user_to_public(
        user,
        is_online=await redis_manager.is_user_online(user.id),
        tokens_30d=await get_user_tokens_30d(db, user.id),
    )


async def delete_user(
    db: AsyncSession,
    user_id: str,
    *,
    is_super_admin: bool = False,
    actor_user_id: str | None = None,
) -> bool:
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not user:
        return False
    if actor_user_id and user.id == actor_user_id:
        raise BadRequestError("不能删除当前登录账号")
    if user.role == "super_admin":
        raise BadRequestError("不能删除系统超级管理员")
    if user.role == "admin" and not is_super_admin:
        raise BadRequestError("只有超级管理员可以删除管理员账号")
    await db.delete(user)
    await db.commit()
    await redis_manager.remove_user_session(user_id)
    return True


async def batch_delete_users(
    db: AsyncSession,
    user_ids: list[str],
    *,
    is_super_admin: bool = False,
    actor_user_id: str | None = None,
) -> int:
    if not user_ids:
        return 0
    query = select(User.id).where(User.id.in_(user_ids), User.role != "super_admin")
    if actor_user_id:
        query = query.where(User.id != actor_user_id)
    if not is_super_admin:
        query = query.where(User.role != "admin")
    deletable_ids = list((await db.execute(query)).scalars().all())
    if not deletable_ids:
        return 0
    res = await db.execute(delete(User).where(User.id.in_(deletable_ids)))
    await db.commit()
    for uid in deletable_ids:
        await redis_manager.remove_user_session(uid)
    return int(res.rowcount or 0)


async def batch_update_users(
    db: AsyncSession,
    user_ids: list[str],
    *,
    actor_user_id: str,
    actor_is_super_admin: bool,
    is_active: bool | None = None,
    department: str | None = None,
    monthly_token_quota: int | None = None,
    clear_monthly_token_quota: bool = False,
    quota_enforce: bool | None = None,
) -> int:
    if not user_ids:
        return 0
    rows = (await db.execute(select(User).where(User.id.in_(user_ids)))).scalars().all()
    revoked_ids: list[str] = []
    updated = 0
    for u in rows:
        if u.role == "super_admin":
            continue
        if u.role == "admin" and not actor_is_super_admin:
            continue
        if is_active is False and u.id == actor_user_id:
            continue
        changed = False
        if department is not None and department.strip():
            u.department = department.strip()[:100]
            changed = True
        if is_active is not None:
            u.is_active = is_active
            changed = True
            if not is_active:
                revoked_ids.append(u.id)
        if clear_monthly_token_quota:
            u.monthly_token_quota = None
            u.quota_enforce = False
            changed = True
        elif monthly_token_quota is not None:
            u.monthly_token_quota = int(monthly_token_quota)
            changed = True
        if quota_enforce is not None:
            u.quota_enforce = bool(quota_enforce) if u.monthly_token_quota is not None else False
            changed = True
        if changed:
            updated += 1
    if revoked_ids:
        await db.execute(
            update(UserSession)
            .where(UserSession.user_id.in_(revoked_ids), UserSession.is_revoked.is_(False))
            .values(is_revoked=True)
        )
    await db.commit()
    for uid in revoked_ids:
        await redis_manager.remove_user_session(uid)
    return updated


async def force_logout_user(
    db: AsyncSession,
    user_id: str,
    *,
    actor_user_id: str,
    actor_is_super_admin: bool,
) -> dict[str, Any]:
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not user:
        raise NotFoundError("用户不存在")
    if user.id == actor_user_id:
        raise BadRequestError("不能强制下线当前登录账号")
    if user.role == "super_admin" or (user.role == "admin" and not actor_is_super_admin):
        raise ForbiddenError("无权强制下线该账号")
    await redis_manager.remove_user_session(user_id)
    await db.execute(
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.is_revoked.is_(False))
        .values(is_revoked=True)
    )
    await db.commit()
    return {"status": "ok", "user_id": user_id}


async def list_user_knowledge_bases(db: AsyncSession, user_id: str) -> list[dict[str, Any]]:
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not user:
        raise NotFoundError("用户不存在")

    member_rows = (
        await db.execute(
            select(KnowledgeBase, KBMember.role)
            .join(KBMember, KBMember.kb_id == KnowledgeBase.id)
            .where(KBMember.user_id == user_id)
        )
    ).all()
    public_kbs = (
        await db.execute(select(KnowledgeBase).where(KnowledgeBase.visibility == "public"))
    ).scalars().all()
    dept_kbs = (
        await db.execute(select(KnowledgeBase).where(KnowledgeBase.visibility == "department"))
    ).scalars().all()
    user_dept = (user.department or "默认部门").strip() or "默认部门"

    doc_counts_rows = (
        await db.execute(select(Document.kb_id, func.count(Document.id)).group_by(Document.kb_id))
    ).all()
    doc_counts = {str(r[0]): int(r[1]) for r in doc_counts_rows}

    entries: dict[str, dict[str, Any]] = {}
    for kb, role in member_rows:
        entries[kb.id] = {
            "kb_id": kb.id,
            "kb_name": kb.name,
            "visibility": kb.visibility,
            "role": role,
            "doc_count": doc_counts.get(kb.id, 0),
        }
    for kb in dept_kbs:
        allowed_depts = {
            str(d).strip()
            for d in (kb.allowed_departments if isinstance(kb.allowed_departments, list) else [])
            if str(d).strip()
        }
        if kb.id not in entries and user_dept in allowed_depts:
            entries[kb.id] = {
                "kb_id": kb.id,
                "kb_name": kb.name,
                "visibility": kb.visibility,
                "role": "department",
                "doc_count": doc_counts.get(kb.id, 0),
            }
    for kb in public_kbs:
        if kb.id not in entries:
            entries[kb.id] = {
                "kb_id": kb.id,
                "kb_name": kb.name,
                "visibility": kb.visibility,
                "role": "public",
                "doc_count": doc_counts.get(kb.id, 0),
            }
    if user.role == "super_admin":
        all_kbs = (await db.execute(select(KnowledgeBase))).scalars().all()
        for kb in all_kbs:
            if kb.id not in entries:
                entries[kb.id] = {
                    "kb_id": kb.id,
                    "kb_name": kb.name,
                    "visibility": kb.visibility,
                    "role": "super_admin",
                    "doc_count": doc_counts.get(kb.id, 0),
                }

    return sorted(
        entries.values(),
        key=lambda item: (_KB_ROLE_RANK.get(item["role"], 9), item["kb_name"]),
    )


async def check_user_token_quota(db: AsyncSession, user_id: str, role: str) -> None:
    if role == "super_admin":
        return
    row = (
        await db.execute(
            select(User.monthly_token_quota, User.quota_enforce).where(User.id == user_id)
        )
    ).one_or_none()
    if not row:
        return
    quota, enforce = row[0], bool(row[1])
    if quota is not None and enforce:
        used = await get_user_tokens_30d(db, user_id)
        if used >= int(quota):
            raise TooManyRequestsError(
                f"当前账号近 30 日 Token 用量（{used:,}）已达到个人配额上限（{int(quota):,}），请联系管理员调整配额",
                code="QUOTA_EXCEEDED",
            )


async def check_employee_ids(db: AsyncSession, employee_ids: list[str]) -> list[dict[str, Any]]:
    if not employee_ids:
        return []
    rows = (
        await db.execute(select(User.employee_id).where(User.employee_id.in_(employee_ids)))
    ).all()
    existing = {r[0] for r in rows}
    return [{"employee_id": eid, "registered": eid in existing} for eid in employee_ids]


async def batch_import_users(
    db: AsyncSession, users_data: list[dict[str, Any]], default_password: str
) -> dict[str, Any]:
    created = 0
    processed = 0
    failed: list[dict[str, str]] = []
    results: list[dict[str, Any]] = []
    for raw_item in users_data:
        if not any(str(v if v is not None else "").strip() for v in raw_item.values()):
            continue
        processed += 1
        item = _normalize_import_row(raw_item)
        eid = str(item.get("employee_id") or "").strip()
        username = str(item.get("username") or eid).strip()
        if not username:
            msg = "用户名和工号均为空"
            failed.append({"username": "", "error": msg})
            results.append({"employee_id": eid, "username": "", "status": "failed", "reason": msg})
            continue
        try:
            quota_val = _parse_quota_value(item.get("monthly_token_quota"))
            quota_enforce = (
                _parse_bool_flag(item.get("quota_enforce")) if quota_val is not None else False
            )
            pub = await create_user_account(
                db,
                username=username,
                password=str(item.get("password") or default_password),
                role="employee",
                display_name=str(item.get("display_name") or username),
                employee_id=eid or None,
                phone=str(item.get("phone") or ""),
                department=str(item.get("department") or "默认部门").strip() or "默认部门",
                monthly_token_quota=quota_val,
                quota_enforce=quota_enforce,
            )
            created += 1
            results.append(
                {
                    "employee_id": pub.get("employee_id") or eid,
                    "username": username,
                    "status": "created",
                }
            )
        except Exception as exc:
            await db.rollback()
            detail = getattr(exc, "detail", str(exc))
            failed.append({"username": username, "error": str(detail)})
            results.append(
                {
                    "employee_id": eid,
                    "username": username,
                    "status": "failed",
                    "reason": str(detail),
                }
            )
    return {
        "total": processed,
        "created": created,
        "failed": len(failed),
        "errors": failed,
        "results": results,
    }


# ── User Data Management (Admin) ──────────────────────────────────────────


async def assert_can_manage_user_data(
    db: AsyncSession,
    user_id: str,
    *,
    actor_user_id: str,
    actor_is_super_admin: bool,
) -> User:
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not user:
        raise NotFoundError("用户不存在")
    if user.role == "super_admin" and actor_user_id != user.id:
        raise ForbiddenError("不能管理超级管理员的对话与记忆数据")
    if user.role == "admin" and not actor_is_super_admin and actor_user_id != user.id:
        raise ForbiddenError("只有超级管理员可以管理其他管理员的数据")
    return user


async def get_user_data_stats(db: AsyncSession, user_id: str) -> dict[str, Any]:
    conv_cnt = (
        await db.execute(
            select(func.count()).select_from(Conversation).where(Conversation.user_id == user_id)
        )
    ).scalar() or 0
    msg_cnt = (
        await db.execute(
            select(func.count()).select_from(Message).where(Message.user_id == user_id)
        )
    ).scalar() or 0
    fact_cnt = (
        await db.execute(
            select(func.count()).select_from(MemoryFact).where(MemoryFact.user_id == user_id)
        )
    ).scalar() or 0
    sum_cnt = (
        await db.execute(
            select(func.count())
            .select_from(ConversationSummary)
            .where(ConversationSummary.user_id == user_id)
        )
    ).scalar() or 0
    return {
        "conversation_count": conv_cnt,
        "message_count": msg_cnt,
        "fact_count": fact_cnt,
        "summary_count": sum_cnt,
    }


async def clear_user_data(db: AsyncSession, user_id: str) -> None:
    for tbl in (Message, ConversationSummary, MemoryFact, Conversation):
        await db.execute(delete(tbl).where(tbl.user_id == user_id))
    await db.commit()
