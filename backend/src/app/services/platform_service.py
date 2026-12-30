"""Platform services: Folders, Agent Profiles, API Keys, Background Jobs, and Evaluations."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.services import folder_service


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(dt: datetime | None) -> str:
    return dt.isoformat() if dt else ""


# ── Conversation Folders (delegated to folder_service) ───────────────────


async def list_folders(db: AsyncSession, user_id: str) -> list[dict[str, Any]]:
    return await folder_service.list_folders(db, user_id)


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
    return await folder_service.create_folder(
        db,
        user_id=user_id,
        name=name,
        description=description,
        icon=icon,
        color=color,
        is_pinned=is_pinned,
        sort_order=sort_order,
        default_mode=default_mode,
        default_agent_id=default_agent_id,
        default_kb_ids=default_kb_ids,
        system_prompt=system_prompt,
    )


async def update_folder(
    db: AsyncSession, folder_id: str, *, user_id: str, updates: dict[str, Any]
) -> dict[str, Any]:
    return await folder_service.update_folder(db, folder_id, user_id=user_id, updates=updates)


async def delete_folder(
    db: AsyncSession,
    folder_id: str,
    *,
    user_id: str,
    mode: str = "uncategorize",
    target_folder_id: str | None = None,
) -> dict[str, Any]:
    return await folder_service.delete_folder(
        db, folder_id, user_id=user_id, mode=mode, target_folder_id=target_folder_id
    )


async def assign_conversation_folder(
    db: AsyncSession, conv_id: str, *, user_id: str, folder_id: str | None
) -> dict[str, Any]:
    return await folder_service.assign_conversation_folder(
        db, conv_id, user_id=user_id, folder_id=folder_id
    )


# ── Agent Profiles (delegated to agent_service for modularity) ────────────
from app.services.agent_service import (  # noqa: E402, F401
    create_agent_profile,
    delete_agent_profile,
    list_agent_profiles,
    update_agent_profile,
)
from app.services.agent_service import (  # noqa: E402, F401
    serialize_agent as _serialize_agent,
)

# ── API Keys (delegated to api_key_service for modularity) ────────────────
from app.services.api_key_service import (  # noqa: E402, F401
    _serialize_api_key,
    batch_delete_api_keys,
    batch_revoke_api_keys,
    check_api_key_token_quota,
    create_api_key,
    delete_api_key,
    ensure_api_key_model_allowed,
    get_api_key_detail,
    get_scopes_metadata,
    list_api_keys,
    revoke_api_key,
    rotate_api_key,
    toggle_api_key,
    update_api_key,
    verify_api_key,
)

# ── Background Jobs (delegated to job_service for modularity) ─────────────
# ── Evaluations (delegated to eval_service for modularity) ───────────────
from app.services.eval_service import (  # noqa: E402, F401
    DEFAULT_EVAL_CASES,
    create_and_run_eval,
    create_dataset,
    delete_dataset,
    delete_eval_run,
    execute_eval_run,
    get_eval_run,
    list_datasets,
    list_eval_runs,
)
from app.services.job_service import (  # noqa: E402, F401
    _serialize_job,
    get_job,
    list_jobs,
    retry_job,
    upsert_job,
)

