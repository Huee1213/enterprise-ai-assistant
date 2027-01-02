"""FastAPI application factory and lifespan lifecycle manager."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.agent.checkpointer import close_checkpointer, init_checkpointer
from app.api.v1 import api_v1_router
from app.api.v1.health import router as health_router
from app.core.config import settings
from app.core.database import engine, init_test_schema
from app.core.exceptions import register_exception_handlers
from app.core.logging import RequestIdMiddleware, configure_logging
from app.core.redis import redis_manager
from app.core.telemetry import setup_telemetry
from app.services import auth_service, config_service

configure_logging()
logger = structlog.get_logger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None, None]:
    logger.info("app_starting", version=settings.app_version, environment=settings.environment)
    Path(settings.upload_dir).mkdir(parents=True, exist_ok=True)
    Path(settings.avatar_dir).mkdir(parents=True, exist_ok=True)

    # In SQLite test mode create schema directly; in PostgreSQL production Alembic handles migrations.
    if settings.testing and not settings.is_postgres:
        await init_test_schema()

    await auth_service.seed_defaults()
    from app.core.database import AsyncSessionLocal
    from app.services import workspace_service

    async with AsyncSessionLocal() as seed_db:
        await workspace_service.ensure_default_workspaces(seed_db)
    await init_checkpointer()
    redis_manager.start_config_listener(config_service.on_remote_invalidate)

    if not settings.testing and not settings.taskiq_inmemory:
        try:
            from app.workers.broker import broker

            await broker.startup()
        except Exception as exc:
            logger.warning("taskiq_broker_startup_skipped", error=str(exc))

    yield

    if not settings.testing and not settings.taskiq_inmemory:
        try:
            from app.workers.broker import broker

            await broker.shutdown()
        except Exception:
            pass
    await close_checkpointer()
    await redis_manager.close()
    await engine.dispose()
    logger.info("app_stopped")


def create_app() -> FastAPI:
    Path(settings.avatar_dir).mkdir(parents=True, exist_ok=True)
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="Modern Enterprise AI Knowledge Assistant & Agent Platform",
        lifespan=lifespan,
    )
    app.add_middleware(RequestIdMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials="*" not in settings.cors_origin_list,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    register_exception_handlers(app)
    setup_telemetry(app)

    app.mount("/api/files/avatars", StaticFiles(directory=settings.avatar_dir), name="avatars")

    app.include_router(health_router)
    app.include_router(api_v1_router)

    @app.get("/")
    async def root() -> dict[str, str]:
        return {
            "service": settings.app_name,
            "version": settings.app_version,
            "status": "running",
        }

    return app


app = create_app()
