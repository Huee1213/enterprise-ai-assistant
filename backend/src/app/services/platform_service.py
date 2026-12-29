"""Platform services: Folders, Agent Profiles, API Keys, Background Jobs, and Evaluations."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.models.chat import Conversation, ConversationFolder
from app.models.platform import AgentProfile


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(dt: datetime | None) -> str:
    return dt.isoformat() if dt else ""


# ── Conversation Folders ──────────────────────────────────────────────────


def _serialize_folder(f: ConversationFolder) -> dict[str, Any]:
    return {
        "id": f.id,
        "name": f.name,
        "sort_order": f.sort_order,
        "created_at": _iso(f.created_at),
        "updated_at": _iso(f.updated_at),
    }


async def list_folders(db: AsyncSession, user_id: str) -> list[dict[str, Any]]:
    rows = (
        await db.execute(
            select(ConversationFolder)
            .where(ConversationFolder.user_id == user_id)
            .order_by(ConversationFolder.sort_order.asc(), ConversationFolder.created_at.asc())
        )
    ).scalars().all()
    return [_serialize_folder(f) for f in rows]


async def create_folder(
    db: AsyncSession, *, user_id: str, name: str, sort_order: int = 0
) -> dict[str, Any]:
    f = ConversationFolder(
        id=str(uuid.uuid4()), user_id=user_id, name=name.strip()[:120], sort_order=sort_order
    )
    db.add(f)
    await db.commit()
    await db.refresh(f)
    return _serialize_folder(f)


async def update_folder(
    db: AsyncSession, folder_id: str, *, user_id: str, updates: dict[str, Any]
) -> dict[str, Any]:
    f = (
        await db.execute(
            select(ConversationFolder).where(
                ConversationFolder.id == folder_id, ConversationFolder.user_id == user_id
            )
        )
    ).scalar_one_or_none()
    if not f:
        raise NotFoundError("文件夹不存在")
    if updates.get("name") is not None:
        f.name = str(updates["name"]).strip()[:120]
    if updates.get("sort_order") is not None:
        f.sort_order = int(updates["sort_order"])
    await db.commit()
    await db.refresh(f)
    return _serialize_folder(f)


async def delete_folder(db: AsyncSession, folder_id: str, *, user_id: str) -> None:
    f = (
        await db.execute(
            select(ConversationFolder).where(
                ConversationFolder.id == folder_id, ConversationFolder.user_id == user_id
            )
        )
    ).scalar_one_or_none()
    if not f:
        raise NotFoundError("文件夹不存在")
    await db.delete(f)
    await db.commit()


async def assign_conversation_folder(
    db: AsyncSession, conv_id: str, *, user_id: str, folder_id: str | None
) -> dict[str, Any]:
    conv = (
        await db.execute(
            select(Conversation).where(Conversation.id == conv_id, Conversation.user_id == user_id)
        )
    ).scalar_one_or_none()
    if not conv:
        raise NotFoundError("对话不存在")
    if folder_id:
        folder = (
            await db.execute(
                select(ConversationFolder).where(
                    ConversationFolder.id == folder_id, ConversationFolder.user_id == user_id
                )
            )
        ).scalar_one_or_none()
        if not folder:
            raise NotFoundError("目标文件夹不存在")
    conv.folder_id = folder_id
    await db.commit()
    return {"conversation_id": conv.id, "folder_id": conv.folder_id}


# ── Agent Profiles ────────────────────────────────────────────────────────


def _serialize_agent(a: AgentProfile) -> dict[str, Any]:
    return {
        "id": a.id,
        "name": a.name,
        "role_label": a.role_label,
        "description": a.description,
        "model": a.model,
        "temperature": a.temperature,
        "max_rounds": a.max_rounds,
        "retrieval_mode": a.retrieval_mode,
        "top_k": a.top_k,
        "vector_weight": float(a.vector_weight if a.vector_weight is not None else 0.65),
        "rrf_k": a.rrf_k,
        "use_rerank": a.use_rerank,
        "rerank_model": a.rerank_model or "bge-reranker-v2-m3",
        "system_prompt": a.system_prompt,
        "kb_ids": a.kb_ids if isinstance(a.kb_ids, list) else [],
        "mcp_ids": a.mcp_ids if isinstance(a.mcp_ids, list) else [],
        "tools": a.tools if isinstance(a.tools, list) else [],
        "hitl_tools": a.hitl_tools if isinstance(a.hitl_tools, list) else [],
        "visibility": a.visibility or "全员默认",
        "require_hitl": a.require_hitl,
        "status": a.status,
        "is_default": a.is_default,
        "created_at": _iso(a.created_at),
        "updated_at": _iso(a.updated_at),
    }


async def list_agent_profiles(db: AsyncSession) -> list[dict[str, Any]]:
    from app.services import config_service

    rows = (await db.execute(select(AgentProfile).order_by(AgentProfile.created_at.asc()))).scalars().all()
    if not rows:
        cfg = await config_service.get_effective_config(db)
        default_model = str(cfg.get("llm_model") or "gpt-4.1").strip() or "gpt-4.1"
        default_profile = AgentProfile(
            id=str(uuid.uuid4()),
            name="企业全能知识助手",
            role_label="Default · 全员默认",
            description="自动路由多知识库混合检索、元搜索与已授权 MCP 工具，平衡准确率与响应速度。",
            model=default_model,
            temperature=0.35,
            max_rounds=5,
            retrieval_mode="hybrid",
            top_k=8,
            vector_weight=0.65,
            rrf_k=60,
            use_rerank=True,
            rerank_model="bge-reranker-v2-m3",
            system_prompt="你是企业 AI 知识助手。优先依据知识库混合检索回答并标注引用切片，外发邮件或审批类操作必须触发 HITL 确认。",
            kb_ids=[],
            mcp_ids=[],
            tools=["kb_hybrid_search", "searxng_web_search"],
            hitl_tools=[],
            visibility="全员默认",
            require_hitl=True,
            status="active",
            is_default=True,
        )
        db.add(default_profile)
        await db.commit()
        await db.refresh(default_profile)
        rows = [default_profile]
    return [_serialize_agent(a) for a in rows]


async def create_agent_profile(
    db: AsyncSession, data: dict[str, Any], *, user_id: str | None
) -> dict[str, Any]:
    from app.services import config_service

    raw_model = str(data.get("model") or "").strip()
    if not raw_model:
        cfg = await config_service.get_effective_config(db)
        raw_model = str(cfg.get("llm_model") or "gpt-4.1").strip() or "gpt-4.1"
    profile = AgentProfile(
        id=str(uuid.uuid4()),
        name=str(data["name"]).strip()[:120],
        role_label=str(data.get("role_label") or "Custom")[:80],
        description=str(data.get("description") or ""),
        model=raw_model,
        temperature=float(data.get("temperature", 0.4)),
        max_rounds=int(data.get("max_rounds", 5)),
        retrieval_mode=str(data.get("retrieval_mode") or "hybrid"),
        top_k=int(data.get("top_k", 6)),
        vector_weight=float(data.get("vector_weight", 0.65)),
        rrf_k=int(data.get("rrf_k", 60)),
        use_rerank=bool(data.get("use_rerank", True)),
        rerank_model=str(data.get("rerank_model") or "bge-reranker-v2-m3"),
        system_prompt=str(data.get("system_prompt") or ""),
        kb_ids=list(data.get("kb_ids") or []),
        mcp_ids=list(data.get("mcp_ids") or []),
        tools=list(data.get("tools") or []),
        hitl_tools=list(data.get("hitl_tools") or []),
        visibility=str(data.get("visibility") or "部门内部"),
        require_hitl=bool(data.get("require_hitl", True)),
        status=str(data.get("status") or "active"),
        is_default=bool(data.get("is_default", False)),
        created_by=user_id,
    )
    db.add(profile)
    await db.commit()
    await db.refresh(profile)
    return _serialize_agent(profile)


async def update_agent_profile(
    db: AsyncSession, agent_id: str, updates: dict[str, Any]
) -> dict[str, Any]:
    a = (
        await db.execute(select(AgentProfile).where(AgentProfile.id == agent_id))
    ).scalar_one_or_none()
    if not a:
        raise NotFoundError("智能体配置不存在")
    for field in (
        "name",
        "role_label",
        "description",
        "model",
        "temperature",
        "max_rounds",
        "retrieval_mode",
        "top_k",
        "vector_weight",
        "rrf_k",
        "use_rerank",
        "rerank_model",
        "system_prompt",
        "kb_ids",
        "mcp_ids",
        "tools",
        "hitl_tools",
        "visibility",
        "require_hitl",
        "status",
        "is_default",
    ):
        if updates.get(field) is not None:
            setattr(a, field, updates[field])
    await db.commit()
    await db.refresh(a)
    return _serialize_agent(a)


async def delete_agent_profile(db: AsyncSession, agent_id: str) -> None:
    a = (
        await db.execute(select(AgentProfile).where(AgentProfile.id == agent_id))
    ).scalar_one_or_none()
    if not a:
        raise NotFoundError("智能体配置不存在")
    await db.delete(a)
    await db.commit()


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

