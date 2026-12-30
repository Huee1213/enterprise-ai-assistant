"""Workspace management, quota calculation, and security policy settings."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BadRequestError, NotFoundError
from app.models.audit import LlmUsageLog
from app.models.platform import Workspace
from app.models.user import User

_SLUG_CLEAN_RE = re.compile(r"[^a-z0-9-]+")
_SLUG_DASH_RE = re.compile(r"-{2,}")


def _now() -> datetime:
    return datetime.now(UTC)


def _normalize_slug(raw: str | None) -> str:
    if not raw:
        return ""
    cleaned = _SLUG_CLEAN_RE.sub("-", raw.strip().lower())
    cleaned = _SLUG_DASH_RE.sub("-", cleaned).strip("-")
    return cleaned[:80]


def _serialize_workspace(w: Workspace) -> dict[str, Any]:
    return {
        "id": w.id,
        "name": w.name,
        "slug": w.slug,
        "monthly_token_quota": int(w.monthly_token_quota),
        "quota_enforce": bool(w.quota_enforce),
        "monthly_budget_usd": float(w.monthly_budget_usd)
        if w.monthly_budget_usd is not None
        else None,
        "quota_alert_threshold": int(w.quota_alert_threshold or 80),
        "sso_conflict_enabled": bool(w.sso_conflict_enabled),
        "fernet_mask_enabled": True,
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
        quota_enforce=False,
        monthly_budget_usd=None,
        quota_alert_threshold=80,
        sso_conflict_enabled=True,
        fernet_mask_enabled=True,
        hitl_enforced=True,
        is_default=True,
    )
    db.add(default_ws)
    await db.commit()
    await db.refresh(default_ws)
    return [default_ws]


async def get_effective_workspace(
    db: AsyncSession, user_id: str | None = None
) -> Workspace:
    rows = await ensure_default_workspaces(db)
    if user_id:
        user_row = (
            await db.execute(select(User).where(User.id == user_id))
        ).scalar_one_or_none()
        prefs = user_row.preferences if (user_row and isinstance(user_row.preferences, dict)) else {}
        pref_ws_id = str(prefs.get("active_workspace_id") or "")
        if pref_ws_id:
            matched = next((w for w in rows if w.id == pref_ws_id), None)
            if matched is not None:
                return matched
    return next((w for w in rows if w.is_default), rows[0])


async def get_workspaces_payload(db: AsyncSession, current_user: dict[str, Any]) -> dict[str, Any]:
    rows = await ensure_default_workspaces(db)
    user_id = current_user.get("user_id") or current_user.get("id")
    active_ws = await get_effective_workspace(db, str(user_id) if user_id else None)

    cutoff_30d = _now() - timedelta(days=30)
    ws_agg = (
        await db.execute(
            select(
                func.coalesce(func.sum(LlmUsageLog.total_tokens), 0),
                func.coalesce(func.sum(LlmUsageLog.cost_usd_micros), 0),
            ).where(LlmUsageLog.created_at >= cutoff_30d)
        )
    ).one()
    used_tokens = int(ws_agg[0] or 0)
    used_cost_usd_30d = round(int(ws_agg[1] or 0) / 1_000_000, 4)
    quota_total = max(1, int(active_ws.monthly_token_quota or 68_000_000))
    pct = min(100, round((used_tokens / quota_total) * 100))
    budget_limit = (
        float(active_ws.monthly_budget_usd) if active_ws.monthly_budget_usd is not None else None
    )
    budget_pct = (
        min(100, round((used_cost_usd_30d / max(0.0001, budget_limit)) * 100))
        if budget_limit is not None
        else None
    )
    alert_threshold = max(50, min(99, int(active_ws.quota_alert_threshold or 80)))

    user_row = (
        (await db.execute(select(User).where(User.id == str(user_id)))).scalar_one_or_none()
        if user_id
        else None
    )
    personal_used = 0
    if user_id:
        personal_used = (
            await db.execute(
                select(func.coalesce(func.sum(LlmUsageLog.total_tokens), 0)).where(
                    LlmUsageLog.user_id == str(user_id),
                    LlmUsageLog.created_at >= cutoff_30d,
                )
            )
        ).scalar() or 0
    personal_limit = (
        int(user_row.monthly_token_quota)
        if (user_row is not None and user_row.monthly_token_quota is not None)
        else None
    )
    personal_pct = (
        min(100, round((int(personal_used) / max(1, personal_limit)) * 100))
        if personal_limit is not None
        else None
    )

    return {
        "active_workspace_id": active_ws.id,
        "items": [_serialize_workspace(w) for w in rows],
        "quota": {
            "used_tokens_30d": used_tokens,
            "monthly_token_quota": quota_total,
            "percent": pct,
            "used_cost_usd_30d": used_cost_usd_30d,
            "monthly_budget_usd": budget_limit,
            "budget_percent": budget_pct,
            "quota_enforce": bool(active_ws.quota_enforce),
            "alert_threshold": alert_threshold,
        },
        "personal_quota": {
            "used_tokens_30d": int(personal_used),
            "monthly_token_quota": personal_limit,
            "quota_enforce": bool(user_row.quota_enforce) if user_row is not None else False,
            "percent": personal_pct,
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


async def create_workspace(db: AsyncSession, data: dict[str, Any]) -> dict[str, Any]:
    await ensure_default_workspaces(db)
    name = str(data.get("name") or "").strip()
    if not name:
        raise BadRequestError("工作空间名称不能为空")
    dup_name = (
        await db.execute(select(Workspace).where(Workspace.name == name))
    ).scalar_one_or_none()
    if dup_name:
        raise BadRequestError("工作空间名称已存在")

    raw_slug = data.get("slug")
    explicit_slug = bool(raw_slug and str(raw_slug).strip())
    slug = _normalize_slug(str(raw_slug) if explicit_slug else name)
    if not slug:
        slug = f"ws-{uuid.uuid4().hex[:8]}"

    dup_slug = (
        await db.execute(select(Workspace).where(Workspace.slug == slug))
    ).scalar_one_or_none()
    if dup_slug:
        if explicit_slug:
            raise BadRequestError("工作空间标识已存在")
        slug = f"{slug[:70]}-{uuid.uuid4().hex[:6]}"

    raw_budget = data.get("monthly_budget_usd")
    ws = Workspace(
        id=f"ws-{uuid.uuid4().hex[:10]}",
        name=name,
        slug=slug,
        monthly_token_quota=int(data.get("monthly_token_quota") or 68_000_000),
        quota_enforce=bool(data.get("quota_enforce", False)),
        monthly_budget_usd=float(raw_budget) if raw_budget is not None else None,
        quota_alert_threshold=max(50, min(99, int(data.get("quota_alert_threshold") or 80))),
        sso_conflict_enabled=bool(data.get("sso_conflict_enabled", True)),
        fernet_mask_enabled=True,
        hitl_enforced=bool(data.get("hitl_enforced", True)),
        is_default=False,
    )
    db.add(ws)
    await db.commit()
    await db.refresh(ws)
    return _serialize_workspace(ws)


async def update_workspace_settings(
    db: AsyncSession, workspace_id: str, updates: dict[str, Any]
) -> dict[str, Any]:
    await ensure_default_workspaces(db)
    ws = (await db.execute(select(Workspace).where(Workspace.id == workspace_id))).scalar_one_or_none()
    if not ws:
        raise NotFoundError("工作空间不存在")

    if updates.get("name") is not None:
        new_name = str(updates["name"]).strip()
        if not new_name:
            raise BadRequestError("工作空间名称不能为空")
        dup = (
            await db.execute(
                select(Workspace).where(Workspace.name == new_name, Workspace.id != workspace_id)
            )
        ).scalar_one_or_none()
        if dup:
            raise BadRequestError("工作空间名称已存在")
        ws.name = new_name

    if updates.get("is_default") is True:
        await db.execute(
            update(Workspace).where(Workspace.id != workspace_id).values(is_default=False)
        )
        ws.is_default = True
    elif updates.get("is_default") is False and ws.is_default:
        raise BadRequestError("至少需要保留一个默认工作空间，请将其他空间设为默认")

    for field in (
        "monthly_token_quota",
        "quota_enforce",
        "sso_conflict_enabled",
        "hitl_enforced",
    ):
        if updates.get(field) is not None:
            setattr(ws, field, updates[field])

    if updates.get("clear_monthly_budget_usd"):
        ws.monthly_budget_usd = None
    elif updates.get("monthly_budget_usd") is not None:
        ws.monthly_budget_usd = float(updates["monthly_budget_usd"])

    if updates.get("quota_alert_threshold") is not None:
        ws.quota_alert_threshold = max(50, min(99, int(updates["quota_alert_threshold"])))

    # Security baseline: Fernet encryption and response masking cannot be disabled
    ws.fernet_mask_enabled = True

    await db.commit()
    await db.refresh(ws)
    return _serialize_workspace(ws)


async def delete_workspace(db: AsyncSession, workspace_id: str) -> None:
    rows = await ensure_default_workspaces(db)
    ws = next((w for w in rows if w.id == workspace_id), None)
    if not ws:
        raise NotFoundError("工作空间不存在")
    if ws.is_default or len(rows) <= 1:
        raise BadRequestError("默认工作空间不可删除")
    await db.delete(ws)
    await db.commit()
