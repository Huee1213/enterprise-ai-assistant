"""Valkey/Redis manager with InMemory fallback for testing, Pub/Sub, sessions, rate limiting, and worker heartbeat."""

from __future__ import annotations

import asyncio
import json
import time
from collections import defaultdict
from collections.abc import AsyncGenerator, Awaitable, Callable
from typing import Any

import structlog

from app.core.config import settings

logger = structlog.get_logger(__name__)

ACCESS_KEY_PREFIX = "session:access:"
REFRESH_KEY_PREFIX = "session:refresh:"
ONLINE_KEY_PREFIX = "online:"
WORKER_HEARTBEAT_KEY = "worker:heartbeat"
CONFIG_INVALIDATED_CHANNEL = "config:invalidated"
DOC_PROGRESS_CHANNEL_PREFIX = "doc:progress:"
REINDEX_PROGRESS_CHANNEL = "embed:reindex:progress"


class InMemoryRedis:
    """Minimal async Redis-compatible store for automated tests without Valkey."""

    def __init__(self) -> None:
        self._data: dict[str, tuple[str, float | None]] = {}
        self._subscribers: dict[str, list[asyncio.Queue[str]]] = defaultdict(list)

    def _purge_expired(self, key: str) -> None:
        item = self._data.get(key)
        if item and item[1] is not None and time.time() >= item[1]:
            del self._data[key]

    async def ping(self) -> bool:
        return True

    async def get(self, key: str) -> str | None:
        self._purge_expired(key)
        item = self._data.get(key)
        return item[0] if item else None

    async def set(self, key: str, value: str, ex: int | None = None) -> bool:
        exp = (time.time() + ex) if ex is not None else None
        self._data[key] = (str(value), exp)
        return True

    async def setex(self, key: str, ttl: int, value: str) -> bool:
        return await self.set(key, value, ex=ttl)

    async def delete(self, *keys: str) -> int:
        deleted = 0
        for key in keys:
            if key in self._data:
                del self._data[key]
                deleted += 1
        return deleted

    async def exists(self, key: str) -> int:
        self._purge_expired(key)
        return 1 if key in self._data else 0

    async def incr(self, key: str) -> int:
        self._purge_expired(key)
        current = int(self._data[key][0]) if key in self._data else 0
        exp = self._data[key][1] if key in self._data else None
        new_val = current + 1
        self._data[key] = (str(new_val), exp)
        return new_val

    async def expire(self, key: str, ttl: int) -> bool:
        self._purge_expired(key)
        if key not in self._data:
            return False
        self._data[key] = (self._data[key][0], time.time() + ttl)
        return True

    async def publish(self, channel: str, message: str) -> int:
        queues = list(self._subscribers.get(channel, []))
        for q in queues:
            await q.put(message)
        return len(queues)

    def subscribe_queue(self, channel: str) -> asyncio.Queue[str]:
        q: asyncio.Queue[str] = asyncio.Queue()
        self._subscribers[channel].append(q)
        return q

    def unsubscribe_queue(self, channel: str, q: asyncio.Queue[str]) -> None:
        if q in self._subscribers.get(channel, []):
            self._subscribers[channel].remove(q)

    async def aclose(self) -> None:
        return None


class RedisManager:
    def __init__(self) -> None:
        self._client: Any | None = None
        self._inmemory: InMemoryRedis | None = None
        self._pubsub_task: asyncio.Task[None] | None = None

    def get_client(self) -> Any:
        if settings.use_inmemory_redis or settings.testing:
            if self._inmemory is None:
                self._inmemory = InMemoryRedis()
            return self._inmemory
        if self._client is None:
            import redis.asyncio as aioredis

            self._client = aioredis.from_url(
                settings.redis_url,
                encoding="utf-8",
                decode_responses=True,
                socket_connect_timeout=5,
                socket_timeout=5,
            )
        return self._client

    def reset_inmemory(self) -> None:
        self._inmemory = InMemoryRedis()

    async def ping(self) -> bool:
        try:
            return bool(await self.get_client().ping())
        except Exception:
            return False

    # ── Session management (single active login with refresh rotation) ────

    async def set_user_session(
        self,
        user_id: str,
        access_jti: str,
        refresh_jti: str,
        access_ttl_seconds: int,
        refresh_ttl_seconds: int,
    ) -> None:
        r = self.get_client()
        await r.setex(f"{ACCESS_KEY_PREFIX}{user_id}", access_ttl_seconds, access_jti)
        await r.setex(f"{REFRESH_KEY_PREFIX}{user_id}", refresh_ttl_seconds, refresh_jti)
        await r.setex(f"{ONLINE_KEY_PREFIX}{user_id}", access_ttl_seconds, "1")

    async def get_active_access_jti(self, user_id: str) -> str | None:
        return await self.get_client().get(f"{ACCESS_KEY_PREFIX}{user_id}")

    async def get_active_refresh_jti(self, user_id: str) -> str | None:
        return await self.get_client().get(f"{REFRESH_KEY_PREFIX}{user_id}")

    async def has_active_session(self, user_id: str) -> bool:
        r = self.get_client()
        return bool(await r.exists(f"{ACCESS_KEY_PREFIX}{user_id}"))

    async def remove_user_session(self, user_id: str) -> None:
        r = self.get_client()
        await r.delete(
            f"{ACCESS_KEY_PREFIX}{user_id}",
            f"{REFRESH_KEY_PREFIX}{user_id}",
            f"{ONLINE_KEY_PREFIX}{user_id}",
        )

    async def is_user_online(self, user_id: str) -> bool:
        try:
            return bool(await self.get_client().exists(f"{ONLINE_KEY_PREFIX}{user_id}"))
        except Exception:
            return False

    async def touch_user_online(self, user_id: str, ttl_seconds: int = 300) -> None:
        try:
            await self.get_client().setex(f"{ONLINE_KEY_PREFIX}{user_id}", ttl_seconds, "1")
        except Exception:
            pass

    # ── Worker heartbeat ──────────────────────────────────────────────────

    async def set_worker_heartbeat(self, info: dict[str, Any] | None = None, ttl: int = 45) -> None:
        payload = {"ts": time.time(), **(info or {})}
        try:
            await self.get_client().setex(WORKER_HEARTBEAT_KEY, ttl, json.dumps(payload))
        except Exception as exc:
            logger.warning("worker_heartbeat_failed", error=str(exc))

    async def get_worker_heartbeat(self) -> dict[str, Any] | None:
        try:
            raw = await self.get_client().get(WORKER_HEARTBEAT_KEY)
            if not raw:
                return None
            return json.loads(raw)
        except Exception:
            return None

    # ── Rate limiter ──────────────────────────────────────────────────────

    async def check_rate_limit(self, key: str, max_requests: int, window_seconds: int) -> bool:
        try:
            r = self.get_client()
            count = await r.incr(key)
            if count == 1:
                await r.expire(key, window_seconds)
            return count <= max_requests
        except Exception:
            # Fail open when Redis is temporarily unreachable
            return True

    # ── Pub/Sub ───────────────────────────────────────────────────────────

    async def publish_json(self, channel: str, payload: dict[str, Any]) -> None:
        try:
            await self.get_client().publish(channel, json.dumps(payload, ensure_ascii=False))
        except Exception as exc:
            logger.debug("redis_publish_failed", channel=channel, error=str(exc))

    async def subscribe_json(
        self, channel: str, timeout: float = 1.0
    ) -> AsyncGenerator[dict[str, Any] | None, None]:
        client = self.get_client()
        if isinstance(client, InMemoryRedis):
            q = client.subscribe_queue(channel)
            try:
                while True:
                    try:
                        raw = await asyncio.wait_for(q.get(), timeout=timeout)
                        yield json.loads(raw)
                    except TimeoutError:
                        yield None
            finally:
                client.unsubscribe_queue(channel, q)
        else:
            pubsub = client.pubsub()
            await pubsub.subscribe(channel)
            try:
                while True:
                    msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=timeout)
                    if msg and msg.get("data"):
                        try:
                            yield json.loads(msg["data"])
                        except Exception:
                            yield None
                    else:
                        yield None
            finally:
                await pubsub.unsubscribe(channel)
                await pubsub.aclose()

    def start_config_listener(self, on_invalidate: Callable[[], Awaitable[None]]) -> None:
        if self._pubsub_task is not None and not self._pubsub_task.done():
            return

        async def _listen() -> None:
            while True:
                try:
                    async for payload in self.subscribe_json(
                        CONFIG_INVALIDATED_CHANNEL, timeout=5.0
                    ):
                        if payload is not None:
                            await on_invalidate()
                except asyncio.CancelledError:
                    return
                except Exception as exc:
                    logger.warning("config_pubsub_listener_error", error=str(exc))
                    await asyncio.sleep(2.0)

        self._pubsub_task = asyncio.create_task(_listen())

    async def close(self) -> None:
        if self._pubsub_task is not None:
            self._pubsub_task.cancel()
            try:
                await self._pubsub_task
            except asyncio.CancelledError:
                pass
            self._pubsub_task = None
        if self._client is not None:
            await self._client.aclose()
            self._client = None


redis_manager = RedisManager()
