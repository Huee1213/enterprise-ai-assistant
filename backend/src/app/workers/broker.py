"""Taskiq broker configuration (RedisStreamBroker for production, InMemoryBroker for tests)."""

from __future__ import annotations

import asyncio

import structlog
from taskiq import InMemoryBroker, TaskiqEvents, TaskiqState

from app.core.config import settings
from app.core.redis import redis_manager

logger = structlog.get_logger(__name__)

_heartbeat_task: asyncio.Task[None] | None = None


def _build_broker():
    if settings.taskiq_inmemory or settings.testing:
        return InMemoryBroker()
    from taskiq_redis import RedisAsyncResultBackend, RedisStreamBroker

    result_backend = RedisAsyncResultBackend(redis_url=settings.redis_url)
    return RedisStreamBroker(url=settings.redis_url).with_result_backend(result_backend)


broker = _build_broker()


@broker.on_event(TaskiqEvents.WORKER_STARTUP)
async def _on_worker_startup(_state: TaskiqState) -> None:
    global _heartbeat_task
    from app.services import config_service

    redis_manager.start_config_listener(config_service.on_remote_invalidate)

    async def _heartbeat_loop() -> None:
        while True:
            await redis_manager.set_worker_heartbeat({"service": "taskiq-worker"}, ttl=45)
            await asyncio.sleep(15)

    _heartbeat_task = asyncio.create_task(_heartbeat_loop())
    logger.info("taskiq_worker_started")


@broker.on_event(TaskiqEvents.WORKER_SHUTDOWN)
async def _on_worker_shutdown(_state: TaskiqState) -> None:
    global _heartbeat_task
    if _heartbeat_task is not None:
        _heartbeat_task.cancel()
        try:
            await _heartbeat_task
        except asyncio.CancelledError:
            pass
        _heartbeat_task = None
    await redis_manager.close()
    logger.info("taskiq_worker_stopped")


# Ensure task definitions are imported when worker starts
import app.workers.tasks  # noqa: E402, F401
