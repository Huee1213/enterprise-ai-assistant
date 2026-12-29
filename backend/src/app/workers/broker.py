"""Taskiq broker configuration (RedisStreamBroker for production, InMemoryBroker for tests)."""

from __future__ import annotations

import asyncio
import os
import socket
import time
from datetime import UTC, datetime

import structlog
from taskiq import InMemoryBroker, TaskiqEvents, TaskiqState

from app.core.config import settings
from app.core.redis import redis_manager

logger = structlog.get_logger(__name__)

_heartbeat_task: asyncio.Task[None] | None = None
_worker_hostname = socket.gethostname()
_worker_pid = os.getpid()
_worker_node_id = f"{_worker_hostname}-{_worker_pid}"
_worker_started_at = time.time()
_worker_started_iso = datetime.now(UTC).isoformat()
_active_tasks = 0
_completed_tasks = 0
_failed_tasks = 0


def record_worker_task_start() -> None:
    global _active_tasks
    _active_tasks += 1


def record_worker_task_end(ok: bool) -> None:
    global _active_tasks, _completed_tasks, _failed_tasks
    _active_tasks = max(0, _active_tasks - 1)
    if ok:
        _completed_tasks += 1
    else:
        _failed_tasks += 1


def get_worker_runtime_info() -> dict[str, object]:
    return {
        "node_id": _worker_node_id,
        "service": "taskiq-worker",
        "hostname": _worker_hostname,
        "pid": _worker_pid,
        "started_at": _worker_started_iso,
        "uptime_seconds": max(0, int(time.time() - _worker_started_at)),
        "active_tasks": _active_tasks,
        "completed_tasks": _completed_tasks,
        "failed_tasks": _failed_tasks,
    }


def _build_broker():
    if settings.taskiq_inmemory or settings.testing:
        return InMemoryBroker()
    from taskiq_redis import RedisAsyncResultBackend, RedisStreamBroker

    result_backend = RedisAsyncResultBackend(redis_url=settings.redis_url)
    return RedisStreamBroker(url=settings.redis_url).with_result_backend(result_backend)


broker = _build_broker()


@broker.on_event(TaskiqEvents.WORKER_STARTUP)
async def _on_worker_startup(_state: TaskiqState) -> None:
    global _heartbeat_task, _worker_started_at, _worker_started_iso
    from app.services import config_service

    _worker_started_at = time.time()
    _worker_started_iso = datetime.now(UTC).isoformat()
    redis_manager.start_config_listener(config_service.on_remote_invalidate)

    async def _heartbeat_loop() -> None:
        while True:
            await redis_manager.set_worker_node_heartbeat(
                _worker_node_id,
                get_worker_runtime_info(),
                ttl=45,
            )
            await asyncio.sleep(15)

    _heartbeat_task = asyncio.create_task(_heartbeat_loop())
    logger.info("taskiq_worker_started", node_id=_worker_node_id)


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
    logger.info("taskiq_worker_stopped", node_id=_worker_node_id)


# Ensure task definitions are imported when worker starts
import app.workers.tasks  # noqa: E402, F401
