"""LangGraph checkpointer lifecycle (AsyncPostgresSaver in prod, MemorySaver in tests/SQLite)."""

from __future__ import annotations

from typing import Any

import structlog
from langgraph.checkpoint.memory import MemorySaver

from app.core.config import settings

logger = structlog.get_logger(__name__)

_pool: Any | None = None
_saver: Any | None = None
_memory_saver = MemorySaver()


async def init_checkpointer() -> Any:
    global _pool, _saver
    if settings.testing or not settings.is_postgres:
        _saver = _memory_saver
        return _saver

    try:
        from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
        from psycopg.rows import dict_row
        from psycopg_pool import AsyncConnectionPool

        _pool = AsyncConnectionPool(
            conninfo=settings.psycopg_conninfo,
            min_size=1,
            max_size=10,
            kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
            open=False,
        )
        await _pool.open()
        _saver = AsyncPostgresSaver(_pool)
        await _saver.setup()
        logger.info("langgraph_postgres_checkpointer_ready")
        return _saver
    except Exception as exc:
        logger.warning("langgraph_checkpointer_fallback_memory", error=str(exc))
        _saver = _memory_saver
        return _saver


def get_checkpointer() -> Any:
    return _saver if _saver is not None else _memory_saver


async def close_checkpointer() -> None:
    global _pool, _saver
    if _pool is not None:
        try:
            await _pool.close()
        except Exception:
            pass
        _pool = None
    _saver = None


def make_thread_id(conversation_id: str, checkpoint_epoch: int = 0) -> str:
    """Derive a LangGraph thread_id isolated by checkpoint_epoch."""
    epoch = int(checkpoint_epoch or 0)
    return conversation_id if epoch <= 0 else f"{conversation_id}:ep{epoch}"


async def clear_thread_state(thread_id: str) -> None:
    """Best-effort cleanup of persisted checkpoints for a thread_id."""
    if not thread_id:
        return
    saver = get_checkpointer()
    try:
        adelete = getattr(saver, "adelete_thread", None)
        if callable(adelete):
            await adelete(thread_id)
            return
        sync_delete = getattr(saver, "delete_thread", None)
        if callable(sync_delete):
            sync_delete(thread_id)
    except Exception as exc:
        logger.debug("checkpointer_clear_thread_skipped", thread_id=thread_id, error=str(exc)[:120])

