"""Workspace management, quota calculation, and security policy settings."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.models.audit import LlmUsageLog
from app.models.platform import Workspace
from app.models.user import User


def _now() -> datetime:
    return datetime.now(UTC)


def _serialize_workspace(w: Workspace) -> dict[str, Any]:
    return {
        "id": w.id,
        "name": w.name,
        "slug": w.slug,
        "monthly_token_quota": int(w.monthly_token_quota),
        "sso_conflict_enabled": bool(w.sso_conflict_enabled),
        "fernet_mask_enabled": bool(w.fernet_mask_enabled),
        "hitl_enforced": bool(w.hitl_enforced),
        "is_default": bool(w.is_default),
        "created_at": w.created_at.isoformat() if w.created_at else "",
        "updated_at": w.updated_at.isoformat() if w.updated_at else "",
    }


async def ensure_default_workspaces(db: AsyncSession) -> list[Workspace]:
    rows = (await db.execute(select(Workspace).order_by(Workspace.created_at.asc()))).scalars().all()
    if rows:
        return list(rows)
    default_ws = Workspace(
        id="ws-default",
        name="默认企业空间",
        slug="default",
        monthly_token_quota=68_000_000,
        sso_conflict_enabled=True,
        fernet_mask_enabled=True,
        hitl_enforced=True,
        is_default=True,
    )
    db.add(default_ws)
    await db.commit()
    await db.refresh(default_ws)
    return [default_ws]


async def get_workspaces_payload(db: AsyncSession, current_user: dict[str, Any]) -> dict[str, Any]:
    rows = await ensure_default_workspaces(db)
    user_id = current_user.get("user_id") or current_user.get("id")
    user_row = (
        (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
        if user_id
        else None
    )
    prefs = user_row.preferences if (user_row and isinstance(user_row.preferences, dict)) else {}
    pref_ws_id = str(prefs.get("active_workspace_id") or "")
    active_ws = next((w for w in rows if w.id == pref_ws_id), None) or next(
        (w for w in rows if w.is_default), rows[0]
    )

    cutoff_30d = _now() - timedelta(days=30)
    used_tokens = (
        await db.execute(
            select(func.coalesce(func.sum(LlmUsageLog.total_tokens), 0)).where(
                LlmUsageLog.created_at >= cutoff_30d
            )
        )
    ).scalar() or 0
    quota_total = max(1, int(active_ws.monthly_token_quota or 68_000_000))
    pct = min(100, round((int(used_tokens) / quota_total) * 100))

    return {
        "active_workspace_id": active_ws.id,
        "items": [_serialize_workspace(w) for w in rows],
        "quota": {
            "used_tokens_30d": int(used_tokens),
            "monthly_token_quota": quota_total,
            "percent": pct,
        },
    }


async def set_active_workspace(
    db: AsyncSession, user_id: str, workspace_id: str
) -> dict[str, Any]:
    await ensure_default_workspaces(db)
    ws = (await db.execute(select(Workspace).where(Workspace.id == workspace_id))).scalar_one_or_none()
    if not ws:
        raise NotFoundError("工作空间不存在")
    user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not user:
        raise NotFoundError("用户不存在")
    prefs = dict(user.preferences) if isinstance(user.preferences, dict) else {}
    prefs["active_workspace_id"] = ws.id
    user.preferences = prefs
    await db.commit()
    return {"active_workspace_id": ws.id, "workspace": _serialize_workspace(ws)}


async def update_workspace_settings(
    db: AsyncSession, workspace_id: str, updates: dict[str, Any]
) -> dict[str, Any]:
    await ensure_default_workspaces(db)
    ws = (await db.execute(select(Workspace).where(Workspace.id == workspace_id))).scalar_one_or_none()
    if not ws:
        raise NotFoundError("工作空间不存在")
    for field in (
        "monthly_token_quota",
        "sso_conflict_enabled",
        "fernet_mask_enabled",
        "hitl_enforced",
    ):
        if updates.get(field) is not None:
            setattr(ws, field, updates[field])
    await db.commit()
    await db.refresh(ws)
    return _serialize_workspace(ws)
