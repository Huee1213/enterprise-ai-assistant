"""Health check route monitoring PostgreSQL/pgvector, Valkey, Taskiq Worker, SearXNG, LLM, and Embedding."""

from __future__ import annotations

import asyncio
import time
from datetime import datetime

import httpx
from fastapi import APIRouter
from sqlalchemy import text

from app.core.config import settings
from app.core.database import AsyncSessionLocal, is_postgres_session
from app.core.redis import redis_manager
from app.schemas import HealthStatus, ServiceStatus
from app.services import config_service, embedding_service

_start_time = time.time()

router = APIRouter(tags=["Health"])


async def _check_db() -> tuple[bool, bool, str]:
    try:
        async with AsyncSessionLocal() as session:
            await session.execute(text("SELECT 1"))
            if is_postgres_session(session):
                res = await session.execute(
                    text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
                )
                ver = res.scalar_one_or_none()
                if ver:
                    return True, True, f"PostgreSQL + pgvector {ver}"
                return True, False, "PostgreSQL (pgvector 未启用)"
            return True, False, "SQLite (test mode)"
    except Exception as exc:
        return False, False, str(exc)[:80]


async def _check_redis() -> tuple[bool, str]:
    ok = await redis_manager.ping()
    if ok:
        mode = "in-memory" if (settings.use_inmemory_redis or settings.testing) else "connected"
        return True, mode
    return False, "unreachable"


async def _check_worker() -> tuple[bool, str]:
    if settings.taskiq_inmemory or settings.testing:
        return True, "in-memory broker"
    hb = await redis_manager.get_worker_heartbeat()
    if hb and (time.time() - float(hb.get("ts", 0))) < 60:
        return True, "heartbeat active"
    return False, "no recent heartbeat"


async def _check_searxng() -> tuple[bool, str]:
    try:
        async with httpx.AsyncClient(timeout=4.0) as client:
            resp = await client.get(
                f"{settings.searxng_url.rstrip('/')}/search",
                params={"q": "health", "format": "json"},
                headers={"User-Agent": "EnterpriseAI-HealthCheck/2.0"},
            )
            return resp.status_code == 200, f"HTTP {resp.status_code}"
    except Exception as exc:
        return False, str(exc)[:60]


@router.get("/health", response_model=HealthStatus)
async def health_check() -> HealthStatus:
    try:
        db_res, redis_res, worker_res, searx_res = await asyncio.wait_for(
            asyncio.gather(
                _check_db(),
                _check_redis(),
                _check_worker(),
                _check_searxng(),
            ),
            timeout=8.0,
        )
        db_ok, pgv_ok, db_info = db_res
        redis_ok, redis_info = redis_res
        worker_ok, worker_info = worker_res
        searx_ok, searx_info = searx_res
    except TimeoutError:
        db_ok = pgv_ok = redis_ok = worker_ok = searx_ok = False
        db_info = redis_info = worker_info = searx_info = "health check timed out"

    cfg = await config_service.get_effective_config()
    llm_ok = bool(cfg.get("llm_api_key")) or cfg.get("llm_provider") == "ollama"
    emb_status = embedding_service.get_embedding_status(cfg)
    emb_ok = bool(emb_status.get("ready"))

    uptime = round(time.time() - _start_time, 1)
    local_now = datetime.now().astimezone()
    tz_offset = local_now.strftime("%z")
    tz_name = time.tzname[0 if time.daylight == 0 else 1]
    now_str = f"{local_now.strftime('%Y-%m-%d %H:%M:%S')} {tz_name} (UTC{tz_offset[:3]}:{tz_offset[3:] or '00'})"

    services = [
        ServiceStatus(
            name="PostgreSQL / pgvector",
            status="connected" if db_ok else "disconnected",
            info=db_info,
        ),
        ServiceStatus(
            name="Valkey / Redis",
            status="connected" if redis_ok else "disconnected",
            info=redis_info,
        ),
        ServiceStatus(
            name="Taskiq Worker",
            status="connected" if worker_ok else "disconnected",
            info=worker_info,
        ),
        ServiceStatus(
            name="SearXNG",
            status="connected" if searx_ok else "disconnected",
            info=searx_info,
        ),
        ServiceStatus(
            name="LLM",
            status="configured" if llm_ok else "not configured",
            info=str(cfg.get("llm_model") or ""),
        ),
        ServiceStatus(
            name="Embedding",
            status="configured" if emb_ok else "not configured",
            info=str(cfg.get("embedding_model") or ""),
        ),
    ]

    return HealthStatus(
        status="healthy" if (db_ok and redis_ok) else "degraded",
        version=settings.app_version,
        server_time=now_str,
        uptime_seconds=uptime,
        services=services,
        db_connected=db_ok,
        pgvector_enabled=pgv_ok,
        redis_connected=redis_ok,
        worker_alive=worker_ok,
        llm_configured=llm_ok,
        embedding_ready=emb_ok,
    )
