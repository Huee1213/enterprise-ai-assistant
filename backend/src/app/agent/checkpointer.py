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
