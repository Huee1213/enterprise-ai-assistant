"""Conversation folder (Project-lite) service with aggregated stats and safe deletion."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import case, delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import BadRequestError, NotFoundError
from app.models.chat import (
    Artifact,
    Conversation,
    ConversationFolder,
    ConversationSummary,
    Message,
)

ALLOWED_FOLDER_ICONS: set[str] = {
    "folder",
    "briefcase",
    "code",
    "book-open",
    "database",
    "sparkles",
    "shield",
    "layers",
    "bookmark",
    "flask",
    "rocket",
    "compass",
}

ALLOWED_FOLDER_COLORS: set[str] = {
    "neutral",
    "stone",
    "emerald",
    "sky",
    "amber",
    "violet",
    "rose",
}

ALLOWED_DELETE_MODES: set[str] = {
    "uncategorize",
    "move_to_folder",
    "delete_conversations",
}


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _iso(dt: datetime | None) -> str:
    return dt.isoformat() if dt else ""


def _normalize_name(raw: str) -> str:
    name = (raw or "").strip()
    if not name:
        raise BadRequestError("文件夹名称不能为空", code="FOLDER_INVALID_NAME")
    return name[:120]


def _normalize_icon(raw: str | None) -> str:
    icon = (raw or "folder").strip().lower()
    if icon not in ALLOWED_FOLDER_ICONS:
        raise BadRequestError(f"不支持的文件夹图标: {icon}", code="FOLDER_INVALID_ICON")
    return icon


def _normalize_color(raw: str | None) -> str:
    color = (raw or "neutral").strip().lower()
    if color not in ALLOWED_FOLDER_COLORS:
        raise BadRequestError(f"不支持的文件夹色标: {color}", code="FOLDER_INVALID_COLOR")
    return color


def _normalize_default_mode(raw: str | None) -> str | None:
    if raw is None:
        return None
    mode = str(raw).strip().lower()
    if not mode:
        return None
    if mode not in {"agent", "rag"}:
        raise BadRequestError(f"不支持的默认对话模式: {mode}", code="FOLDER_INVALID_MODE")
    return mode


def _normalize_kb_ids(raw: list[str] | None) -> list[str]:
    if not raw:
        return []
    out: list[str] = []
    seen: set[str] = set()
    for item in raw:
        kb_id = str(item or "").strip()
        if kb_id and kb_id not in seen:
            seen.add(kb_id)
            out.append(kb_id)
    return out[:50]


def serialize_folder(
    f: ConversationFolder,
    stats: dict[str, Any] | None = None,
    *,
    agent_name_map: dict[str, str] | None = None,
) -> dict[str, Any]:
    s = stats or {}
    system_prompt = f.system_prompt or ""
    latest_dt: datetime | None = s.get("latest_activity_at")
    def_agent_id = getattr(f, "default_agent_id", None)
    return {
        "id": f.id,
        "name": f.name,
        "description": f.description or "",
        "icon": f.icon or "folder",
        "color": f.color or "neutral",
        "is_pinned": bool(f.is_pinned),
        "sort_order": int(f.sort_order or 0),
        "default_mode": f.default_mode,
        "default_agent_id": def_agent_id,
        "default_agent_name": (agent_name_map or {}).get(def_agent_id or "", "")
        if def_agent_id
        else "",
        "default_kb_ids": list(f.default_kb_ids) if isinstance(f.default_kb_ids, list) else [],
        "system_prompt": system_prompt,
        "has_instructions": bool(system_prompt.strip()),
        "conversation_count": int(s.get("conversation_count") or 0),
        "archived_count": int(s.get("archived_count") or 0),
        "pinned_count": int(s.get("pinned_count") or 0),
        "latest_activity_at": _iso(latest_dt) if latest_dt else None,
        "created_at": _iso(f.created_at),
        "updated_at": _iso(f.updated_at),
    }


async def _load_folder_stats_map(
    db: AsyncSession,
    user_id: str,
    folder_ids: list[str] | None = None,
) -> dict[str, dict[str, Any]]:
    if folder_ids is not None and not folder_ids:
        return {}
    stmt = (
        select(
            Conversation.folder_id,
            func.coalesce(func.sum(case((Conversation.is_archived.is_(False), 1), else_=0)), 0),
            func.coalesce(func.sum(case((Conversation.is_archived.is_(True), 1), else_=0)), 0),
            func.coalesce(
                func.sum(
                    case(
                        (
                            Conversation.is_archived.is_(False) & Conversation.is_pinned.is_(True),
                            1,
                        ),
                        else_=0,
                    )
                ),
                0,
            ),
            func.max(case((Conversation.is_archived.is_(False), Conversation.updated_at), else_=None)),
        )
        .where(
            Conversation.user_id == user_id,
            Conversation.folder_id.is_not(None),
        )
        .group_by(Conversation.folder_id)
    )
    if folder_ids is not None:
        stmt = stmt.where(Conversation.folder_id.in_(folder_ids))
    rows = (await db.execute(stmt)).all()
    stats_map: dict[str, dict[str, Any]] = {}
    for fid, active_cnt, archived_cnt, pinned_cnt, latest_at in rows:
        if fid:
            stats_map[str(fid)] = {
                "conversation_count": int(active_cnt or 0),
                "archived_count": int(archived_cnt or 0),
                "pinned_count": int(pinned_cnt or 0),
                "latest_activity_at": latest_at,
            }
    return stats_map


async def get_folder(
    db: AsyncSession,
    folder_id: str,
    *,
    user_id: str,
) -> ConversationFolder | None:
    return (
        await db.execute(
            select(ConversationFolder).where(
                ConversationFolder.id == folder_id,
                ConversationFolder.user_id == user_id,
            )
        )
    ).scalar_one_or_none()


async def _load_agent_name_map(
    db: AsyncSession, agent_ids: list[str]
) -> dict[str, str]:
    clean = [aid for aid in {str(x).strip() for x in agent_ids if x} if aid]
    if not clean:
        return {}
    from app.models.platform import AgentProfile

    rows = (
        await db.execute(select(AgentProfile.id, AgentProfile.name).where(AgentProfile.id.in_(clean)))
    ).all()
    return {str(aid): str(aname) for aid, aname in rows}


def _normalize_agent_id(raw: Any) -> str | None:
    if raw is None:
        return None
    clean = str(raw).strip()
    return clean or None


async def list_folders(db: AsyncSession, user_id: str) -> list[dict[str, Any]]:
    rows = (
        await db.execute(
            select(ConversationFolder)
            .where(ConversationFolder.user_id == user_id)
            .order_by(
                ConversationFolder.is_pinned.desc(),
                ConversationFolder.sort_order.asc(),
                ConversationFolder.created_at.asc(),
            )
        )
    ).scalars().all()
    stats_map = await _load_folder_stats_map(db, user_id, [f.id for f in rows])
    agent_map = await _load_agent_name_map(
        db, [str(f.default_agent_id) for f in rows if getattr(f, "default_agent_id", None)]
    )
    return [serialize_folder(f, stats_map.get(f.id), agent_name_map=agent_map) for f in rows]


async def create_folder(
    db: AsyncSession,
    *,
    user_id: str,
    name: str,
    description: str = "",
    icon: str = "folder",
    color: str = "neutral",
    is_pinned: bool = False,
    sort_order: int | None = None,
    default_mode: str | None = None,
    default_agent_id: str | None = None,
    default_kb_ids: list[str] | None = None,
    system_prompt: str = "",
) -> dict[str, Any]:
    clean_name = _normalize_name(name)
    clean_icon = _normalize_icon(icon)
    clean_color = _normalize_color(color)
    clean_mode = _normalize_default_mode(default_mode)
    clean_agent_id = _normalize_agent_id(default_agent_id)
    clean_kb_ids = _normalize_kb_ids(default_kb_ids)
    clean_desc = (description or "").strip()[:500]
    clean_prompt = (system_prompt or "").strip()[:4000]

    if sort_order is None:
        max_order = (
            await db.execute(
                select(func.max(ConversationFolder.sort_order)).where(
                    ConversationFolder.user_id == user_id
                )
            )
        ).scalar_one_or_none()
        resolved_order = (int(max_order) + 1) if max_order is not None else 0
    else:
        resolved_order = int(sort_order)

    folder = ConversationFolder(
        id=str(uuid.uuid4()),
        user_id=user_id,
        name=clean_name,
        description=clean_desc,
        icon=clean_icon,
        color=clean_color,
        is_pinned=bool(is_pinned),
        sort_order=resolved_order,
        default_mode=clean_mode,
        default_agent_id=clean_agent_id,
        default_kb_ids=clean_kb_ids,
        system_prompt=clean_prompt,
    )
    db.add(folder)
    await db.commit()
    await db.refresh(folder)
    agent_map = await _load_agent_name_map(db, [clean_agent_id] if clean_agent_id else [])
    return serialize_folder(folder, agent_name_map=agent_map)


async def update_folder(
    db: AsyncSession,
    folder_id: str,
    *,
    user_id: str,
    updates: dict[str, Any],
) -> dict[str, Any]:
    folder = await get_folder(db, folder_id, user_id=user_id)
    if not folder:
        raise NotFoundError("文件夹不存在")

    if "name" in updates and updates["name"] is not None:
        folder.name = _normalize_name(str(updates["name"]))
    if "description" in updates:
        folder.description = str(updates["description"] or "").strip()[:500]
    if "icon" in updates and updates["icon"] is not None:
        folder.icon = _normalize_icon(str(updates["icon"]))
    if "color" in updates and updates["color"] is not None:
        folder.color = _normalize_color(str(updates["color"]))
    if "is_pinned" in updates and updates["is_pinned"] is not None:
        folder.is_pinned = bool(updates["is_pinned"])
    if "sort_order" in updates and updates["sort_order"] is not None:
        folder.sort_order = int(updates["sort_order"])
    if "default_mode" in updates:
        folder.default_mode = _normalize_default_mode(updates["default_mode"])
    if "default_agent_id" in updates:
        folder.default_agent_id = _normalize_agent_id(updates["default_agent_id"])
    if "default_kb_ids" in updates:
        raw_kbs = updates["default_kb_ids"]
        folder.default_kb_ids = _normalize_kb_ids(raw_kbs if isinstance(raw_kbs, list) else [])
    if "system_prompt" in updates:
        folder.system_prompt = str(updates["system_prompt"] or "").strip()[:4000]

    folder.updated_at = _utcnow()
    await db.commit()
    await db.refresh(folder)
    stats_map = await _load_folder_stats_map(db, user_id, [folder.id])
    def_aid = getattr(folder, "default_agent_id", None)
    agent_map = await _load_agent_name_map(db, [str(def_aid)] if def_aid else [])
    return serialize_folder(folder, stats_map.get(folder.id), agent_name_map=agent_map)


async def reorder_folders(
    db: AsyncSession,
    *,
    user_id: str,
    folder_ids: list[str],
) -> list[dict[str, Any]]:
    rows = (
        await db.execute(
            select(ConversationFolder)
            .where(ConversationFolder.user_id == user_id)
            .order_by(ConversationFolder.sort_order.asc(), ConversationFolder.created_at.asc())
        )
    ).scalars().all()
    by_id = {f.id: f for f in rows}

    ordered_ids: list[str] = []
    seen: set[str] = set()
    for fid in folder_ids:
        clean_id = str(fid or "").strip()
        if clean_id in by_id and clean_id not in seen:
            seen.add(clean_id)
            ordered_ids.append(clean_id)
    for f in rows:
        if f.id not in seen:
            ordered_ids.append(f.id)

    now = _utcnow()
    for idx, fid in enumerate(ordered_ids):
        target = by_id[fid]
        target.sort_order = idx
        target.updated_at = now

    await db.commit()
    return await list_folders(db, user_id)


async def delete_folder(
    db: AsyncSession,
    folder_id: str,
    *,
    user_id: str,
    mode: str = "uncategorize",
    target_folder_id: str | None = None,
) -> dict[str, Any]:
    folder = await get_folder(db, folder_id, user_id=user_id)
    if not folder:
        raise NotFoundError("文件夹不存在")

    clean_mode = (mode or "uncategorize").strip().lower()
    if clean_mode not in ALLOWED_DELETE_MODES:
        raise BadRequestError(f"不支持的删除策略: {clean_mode}", code="FOLDER_INVALID_DELETE_MODE")

    resolved_target: str | None = None
    if clean_mode == "move_to_folder":
        resolved_target = (target_folder_id or "").strip() or None
        if not resolved_target:
            raise BadRequestError("请选择迁移目标文件夹", code="FOLDER_TARGET_REQUIRED")
        if resolved_target == folder_id:
            raise BadRequestError("目标文件夹不能与待删除文件夹相同", code="FOLDER_TARGET_INVALID")
        target = await get_folder(db, resolved_target, user_id=user_id)
        if not target:
            raise NotFoundError("目标文件夹不存在")

    conv_ids = [
        str(cid)
        for cid in (
            await db.execute(
                select(Conversation.id).where(
                    Conversation.user_id == user_id,
                    Conversation.folder_id == folder_id,
                )
            )
        ).scalars().all()
    ]

    if conv_ids:
        if clean_mode == "uncategorize":
            await db.execute(
                update(Conversation)
                .where(Conversation.user_id == user_id, Conversation.id.in_(conv_ids))
                .values(folder_id=None)
            )
        elif clean_mode == "move_to_folder":
            await db.execute(
                update(Conversation)
                .where(Conversation.user_id == user_id, Conversation.id.in_(conv_ids))
                .values(folder_id=resolved_target)
            )
        else:
            # Preserve saved canvas artifacts while explicitly cleaning conversation records
            await db.execute(
                update(Artifact)
                .where(Artifact.user_id == user_id, Artifact.conversation_id.in_(conv_ids))
                .values(conversation_id=None)
            )
            await db.execute(
                delete(Message).where(
                    Message.user_id == user_id, Message.conversation_id.in_(conv_ids)
                )
            )
            await db.execute(
                delete(ConversationSummary).where(
                    ConversationSummary.user_id == user_id,
                    ConversationSummary.conversation_id.in_(conv_ids),
                )
            )
            await db.execute(
                delete(Conversation).where(
                    Conversation.user_id == user_id, Conversation.id.in_(conv_ids)
                )
            )

    await db.delete(folder)
    await db.commit()
    return {
        "status": "deleted",
        "mode": clean_mode,
        "affected_conversations": len(conv_ids),
        "target_folder_id": resolved_target if clean_mode == "move_to_folder" else None,
    }


async def assign_conversation_folder(
    db: AsyncSession,
    conv_id: str,
    *,
    user_id: str,
    folder_id: str | None,
) -> dict[str, Any]:
    conv = (
        await db.execute(
            select(Conversation).where(Conversation.id == conv_id, Conversation.user_id == user_id)
        )
    ).scalar_one_or_none()
    if not conv:
        raise NotFoundError("对话不存在")
    if folder_id:
        folder = await get_folder(db, folder_id, user_id=user_id)
        if not folder:
            raise NotFoundError("目标文件夹不存在")
    conv.folder_id = folder_id
    conv.updated_at = _utcnow()
    await db.commit()
    return {"conversation_id": conv.id, "folder_id": conv.folder_id}
