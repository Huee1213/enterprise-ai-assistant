"""User management and per-user conversation/memory administration service."""

from __future__ import annotations

from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BadRequestError, NotFoundError
from app.core.permissions import expand_permissions
from app.core.redis import redis_manager
from app.core.security import hash_password, validate_employee_id, validate_password_policy
from app.models.chat import Conversation, ConversationSummary, MemoryFact, Message
from app.models.user import User
from app.services.auth_service import create_user_account, user_to_public, validate_avatar_url


async def list_users(db: AsyncSession) -> list[dict[str, Any]]:
    from datetime import UTC, datetime, timedelta

    from app.models.audit import LlmUsageLog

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
    department: str | None = None,
    role: str | None = None,
    is_active: bool | None = None,
) -> dict[str, Any]:
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not user:
        raise NotFoundError("用户不存在")

    if display_name is not None:
        user.display_name = display_name.strip()[:100]
    if password is not None and password != "":
        pw_err = validate_password_policy(password)
        if pw_err:
            raise BadRequestError(pw_err)
        user.password_hash = await hash_password(password)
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
        user.avatar_url = avatar_url
    if phone is not None:
        user.phone = phone.strip()[:30]
    if department is not None:
        user.department = department.strip()[:100] or "默认部门"
    if role in ("employee", "admin") and user.role != "super_admin":
        user.role = role
    if is_active is not None and user.role != "super_admin":
        user.is_active = is_active
        if not is_active:
            await redis_manager.remove_user_session(user.id)

    await db.commit()
    await db.refresh(user)
    return user_to_public(user, is_online=await redis_manager.is_user_online(user.id))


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
    return user_to_public(user, is_online=await redis_manager.is_user_online(user.id))


async def delete_user(db: AsyncSession, user_id: str, *, is_super_admin: bool = False) -> bool:
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not user:
        return False
    if user.role == "super_admin":
        raise BadRequestError("不能删除系统超级管理员")
    if user.role == "admin" and not is_super_admin:
        raise BadRequestError("只有超级管理员可以删除管理员账号")
    await db.delete(user)
    await db.commit()
    await redis_manager.remove_user_session(user_id)
    return True


async def batch_delete_users(
    db: AsyncSession, user_ids: list[str], *, is_super_admin: bool = False
) -> int:
    if not user_ids:
        return 0
    stmt = delete(User).where(User.id.in_(user_ids), User.role != "super_admin")
    if not is_super_admin:
        stmt = stmt.where(User.role != "admin")
    res = await db.execute(stmt)
    await db.commit()
    for uid in user_ids:
        await redis_manager.remove_user_session(uid)
    return int(res.rowcount or 0)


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
    failed: list[dict[str, str]] = []
    results: list[dict[str, Any]] = []
    for item in users_data:
        eid = str(item.get("employee_id") or "").strip()
        username = str(item.get("username") or eid).strip()
        if not username:
            msg = "用户名和工号均为空"
            failed.append({"username": "", "error": msg})
            results.append({"employee_id": eid, "username": "", "status": "failed", "reason": msg})
            continue
        try:
            pub = await create_user_account(
                db,
                username=username,
                password=str(item.get("password") or default_password),
                role="employee",
                display_name=str(item.get("display_name") or username),
                employee_id=eid or None,
                phone=str(item.get("phone") or ""),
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
        "total": len(users_data),
        "created": created,
        "failed": len(failed),
        "errors": failed,
        "results": results,
    }


# ── User Data Management (Admin) ──────────────────────────────────────────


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
