"""Runtime configuration service with Fernet secret encryption and Redis Pub/Sub cross-worker invalidation."""

from __future__ import annotations

import copy
from typing import Any

import structlog
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.redis import CONFIG_INVALIDATED_CHANNEL, redis_manager
from app.core.security import decrypt_secret, encrypt_secret, is_masked, mask_secret
from app.models.config import SystemConfig

logger = structlog.get_logger(__name__)

SECRET_FIELDS = {"llm_api_key", "embedding_api_key", "rerank_api_key"}

SECTION_KEYS: dict[str, list[str]] = {
    "llm": [
        "llm_provider",
        "llm_api_key",
        "llm_api_base",
        "llm_model",
        "llm_temperature",
        "llm_max_tokens",
    ],
    "embed": [
        "embedding_provider",
        "embedding_model",
        "embedding_api_key",
        "embedding_api_base",
        "embedding_download_provider",
    ],
    "retrieval": [
        "retrieval_mode",
        "top_k",
        "score_threshold",
        "rrf_vector_weight",
        "rrf_keyword_weight",
        "rerank_provider",
        "rerank_model",
        "rerank_api_key",
        "rerank_api_base",
        "rerank_top_n",
        "chunk_size",
        "chunk_overlap",
    ],
    "agent": [
        "system_prompt",
        "enable_knowledge_search",
        "enable_web_search",
        "enable_summarize",
        "enable_time_tool",
        "enable_mcp_tools",
        "enable_checkpointer",
        "enable_hitl",
        "max_tool_rounds",
    ],
}

ALL_CONFIG_KEYS = {k for keys in SECTION_KEYS.values() for k in keys}

CONFIG_ROW_KEY = "runtime_overrides"

_cache: dict[str, Any] | None = None


def get_env_defaults() -> dict[str, Any]:
    return {
        # LLM
        "llm_provider": settings.llm_provider,
        "llm_api_key": settings.llm_api_key,
        "llm_api_base": settings.llm_api_base,
        "llm_model": settings.llm_model,
        "llm_temperature": settings.llm_temperature,
        "llm_max_tokens": settings.llm_max_tokens,
        # Embedding
        "embedding_provider": settings.embedding_provider,
        "embedding_model": settings.embedding_model,
        "embedding_api_key": settings.embedding_api_key,
        "embedding_api_base": settings.embedding_api_base,
        "embedding_download_provider": settings.hf_endpoint,
        # Retrieval
        "retrieval_mode": settings.retrieval_mode,
        "top_k": settings.top_k,
        "score_threshold": settings.score_threshold,
        "rrf_vector_weight": settings.rrf_vector_weight,
        "rrf_keyword_weight": settings.rrf_keyword_weight,
        "rerank_provider": settings.rerank_provider,
        "rerank_model": settings.rerank_model,
        "rerank_api_key": settings.rerank_api_key,
        "rerank_api_base": settings.rerank_api_base,
        "rerank_top_n": settings.rerank_top_n,
        "chunk_size": settings.chunk_size,
        "chunk_overlap": settings.chunk_overlap,
        # Agent
        "system_prompt": settings.system_prompt,
        "enable_knowledge_search": settings.enable_knowledge_search,
        "enable_web_search": settings.enable_web_search,
        "enable_summarize": settings.enable_summarize,
        "enable_time_tool": settings.enable_time_tool,
        "enable_mcp_tools": settings.enable_mcp_tools,
        "enable_checkpointer": settings.enable_checkpointer,
        "enable_hitl": settings.enable_hitl,
        "max_tool_rounds": settings.max_tool_rounds,
    }


def invalidate_local_cache() -> None:
    global _cache
    _cache = None


async def on_remote_invalidate() -> None:
    invalidate_local_cache()
    logger.debug("runtime_config_cache_invalidated_via_pubsub")


async def _broadcast_invalidation() -> None:
    invalidate_local_cache()
    await redis_manager.publish_json(CONFIG_INVALIDATED_CHANNEL, {"event": "invalidate"})


def _mask_config(cfg: dict[str, Any]) -> dict[str, Any]:
    out = copy.deepcopy(cfg)
    for field in SECRET_FIELDS:
        if field in out:
            out[field] = mask_secret(str(out[field] or ""))
    return out


async def _load_overrides(db: AsyncSession) -> dict[str, Any]:
    row = (
        await db.execute(select(SystemConfig).where(SystemConfig.key == CONFIG_ROW_KEY))
    ).scalar_one_or_none()
    if row and isinstance(row.value, dict):
        return copy.deepcopy(row.value)
    return {}


async def get_effective_config(db: AsyncSession | None = None, *, use_cache: bool = True) -> dict[str, Any]:
    global _cache
    if use_cache and _cache is not None and not settings.testing:
        return copy.deepcopy(_cache)

    defaults = get_env_defaults()
    if db is not None:
        overrides = await _load_overrides(db)
    else:
        async with AsyncSessionLocal() as session:
            overrides = await _load_overrides(session)

    merged = {**defaults}
    for k, v in overrides.items():
        if k not in ALL_CONFIG_KEYS or v is None:
            continue
        if k in SECRET_FIELDS:
            merged[k] = decrypt_secret(str(v))
        else:
            merged[k] = v

    if not settings.testing:
        _cache = copy.deepcopy(merged)
    return merged


async def get_config_payload(db: AsyncSession) -> dict[str, Any]:
    defaults = get_env_defaults()
    effective = await get_effective_config(db, use_cache=False)
    return {
        "config": _mask_config(effective),
        "defaults": _mask_config(defaults),
        "sections": SECTION_KEYS,
    }


async def save_config_overrides(
    db: AsyncSession, updates: dict[str, Any], updated_by: str | None = None
) -> dict[str, Any]:
    current_row = (
        await db.execute(select(SystemConfig).where(SystemConfig.key == CONFIG_ROW_KEY))
    ).scalar_one_or_none()
    stored: dict[str, Any] = copy.deepcopy(current_row.value) if current_row and isinstance(current_row.value, dict) else {}

    for k, v in updates.items():
        if k not in ALL_CONFIG_KEYS:
            continue
        if k in SECRET_FIELDS:
            val_str = str(v or "")
            if is_masked(val_str):
                # Preserve existing encrypted secret when UI submits masked placeholder
                continue
            if val_str == "":
                stored.pop(k, None)
            else:
                stored[k] = encrypt_secret(val_str)
        else:
            stored[k] = v

    if current_row:
        current_row.value = stored
        current_row.updated_by = updated_by
    else:
        db.add(SystemConfig(key=CONFIG_ROW_KEY, value=stored, updated_by=updated_by))
    await db.commit()
    await _broadcast_invalidation()
    return await get_config_payload(db)


async def reset_config_overrides(
    db: AsyncSession, section: str | None = None, updated_by: str | None = None
) -> dict[str, Any]:
    if section and section in SECTION_KEYS:
        current_row = (
            await db.execute(select(SystemConfig).where(SystemConfig.key == CONFIG_ROW_KEY))
        ).scalar_one_or_none()
        if current_row and isinstance(current_row.value, dict):
            stored = copy.deepcopy(current_row.value)
            for k in SECTION_KEYS[section]:
                stored.pop(k, None)
            current_row.value = stored
            current_row.updated_by = updated_by
            await db.commit()
    else:
        await db.execute(delete(SystemConfig).where(SystemConfig.key == CONFIG_ROW_KEY))
        await db.commit()

    await _broadcast_invalidation()
    return await get_config_payload(db)
