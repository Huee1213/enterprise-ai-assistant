"""Async SQLAlchemy 2.0 engine, portable pgvector/JSONB/TSVECTOR types, and HNSW helper."""

from __future__ import annotations

import logging
from collections.abc import AsyncGenerator
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import JSON, Text, event, text
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.pool import StaticPool

from app.core.config import settings

logger = logging.getLogger(__name__)

# Portable column types: native PostgreSQL types in prod, JSON/Text in SQLite tests.
JSONBType = JSONB().with_variant(JSON(), "sqlite")
TSVectorType = TSVECTOR().with_variant(Text(), "sqlite")
VectorType = Vector().with_variant(JSON(), "sqlite")


class Base(DeclarativeBase):
    """Base ORM declarative class."""


def _register_pgvector_on_engine(async_engine: AsyncEngine) -> None:
    """Register pgvector codec for psycopg3 connections on PostgreSQL."""
    if not async_engine.url.drivername.startswith("postgresql"):
        return

    @event.listens_for(async_engine.sync_engine, "connect")
    def _on_connect(dbapi_connection: Any, _connection_record: Any) -> None:
        try:
            if hasattr(dbapi_connection, "run_async"):
                from pgvector.psycopg import register_vector_async

                dbapi_connection.run_async(register_vector_async)
            else:
                from pgvector.psycopg import register_vector

                register_vector(dbapi_connection)
        except Exception:
            # Extension may not exist yet prior to first Alembic migration.
            pass


def build_engine(database_url: str | None = None) -> AsyncEngine:
    url = database_url or settings.database_url
    kwargs: dict[str, Any] = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
        if ":memory:" in url:
            kwargs["poolclass"] = StaticPool
    else:
        kwargs["pool_size"] = settings.db_pool_size
        kwargs["max_overflow"] = settings.db_max_overflow
    eng = create_async_engine(url, **kwargs)
    _register_pgvector_on_engine(eng)
    return eng


engine: AsyncEngine = build_engine()
AsyncSessionLocal: async_sessionmaker[AsyncSession] = async_sessionmaker(
    engine, expire_on_commit=False, class_=AsyncSession
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session


def is_postgres_session(session: AsyncSession) -> bool:
    bind = session.get_bind()
    return bind is not None and bind.dialect.name == "postgresql"


async def ensure_hnsw_index(session: AsyncSession, dim: int) -> None:
    """Create a partial expression HNSW index for a validated vector dimension."""
    if not is_postgres_session(session):
        return
    dim_int = int(dim)
    if dim_int < 1 or dim_int > 4000:
        raise ValueError(f"Unsupported embedding dimension: {dim_int}")
    # PostgreSQL disallows bind parameters in vector(N) cast literals; dim_int is strictly validated int.
    idx_name = f"idx_doc_chunks_hnsw_d{dim_int}"
    sql = (
        f"CREATE INDEX IF NOT EXISTS {idx_name} "
        f"ON document_chunks USING hnsw ((embedding::vector({dim_int})) vector_cosine_ops) "
        f"WHERE embedding_dim = {dim_int} AND embedding IS NOT NULL"
    )
    try:
        async with session.begin_nested():
            await session.execute(text(sql))
    except Exception as exc:
        logger.warning("Failed to ensure HNSW index for dim=%s: %s", dim_int, exc)


async def enable_pgvector_extensions(session: AsyncSession) -> None:
    if not is_postgres_session(session):
        return
    await session.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    await session.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))


async def init_test_schema(target_engine: AsyncEngine | None = None) -> None:
    """Create all ORM tables (used only by automated tests on SQLite)."""
    import app.models  # noqa: F401

    eng = target_engine or engine
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
