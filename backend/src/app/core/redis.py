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
EVAL_PROGRESS_CHANNEL_PREFIX = "eval:progress:"
EVAL_CANCEL_KEY_PREFIX = "eval:cancel:"
JOBS_EVENTS_CHANNEL = "jobs:events"
JOB_CANCEL_KEY_PREFIX = "job:cancel:"
WORKER_NODE_PREFIX = "worker:node:"
API_KEY_RATELIMIT_PREFIX = "ratelimit:apikey:"
LOGIN_FAIL_PREFIX = "auth:login_fail:"
LOGIN_LOCK_PREFIX = "auth:login_lock:"
LOGIN_IP_RL_PREFIX = "ratelimit:login_ip:"
TELEMETRY_EVENTS_CHANNEL = "telemetry:events"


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

    async def ttl(self, key: str) -> int:
        self._purge_expired(key)
        item = self._data.get(key)
        if not item:
            return -2
        if item[1] is None:
            return -1
        return max(0, int(item[1] - time.time()))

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

    async def scan_prefix(self, prefix: str) -> list[str]:
        matched: list[str] = []
        for k in list(self._data.keys()):
            self._purge_expired(k)
            if k in self._data and k.startswith(prefix):
                matched.append(k)
        return matched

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

    # ── Login brute-force protection ──────────────────────────────────────

    async def get_login_lock_ttl(self, key_id: str) -> int:
        try:
            ttl = await self.get_client().ttl(f"{LOGIN_LOCK_PREFIX}{key_id}")
            return max(0, int(ttl)) if ttl is not None and int(ttl) > 0 else 0
        except Exception:
            return 0

    async def record_login_failure(
        self,
        key_id: str,
        max_attempts: int,
        window_seconds: int,
        lockout_seconds: int,
    ) -> dict[str, Any]:
        limit = max(1, int(max_attempts))
        window = max(1, int(window_seconds))
        lockout = max(1, int(lockout_seconds))
        fail_key = f"{LOGIN_FAIL_PREFIX}{key_id}"
        lock_key = f"{LOGIN_LOCK_PREFIX}{key_id}"
        try:
            r = self.get_client()
            count = int(await r.incr(fail_key))
            if count == 1 or int(await r.ttl(fail_key)) == -1:
                await r.expire(fail_key, window)
            if count >= limit:
                await r.setex(lock_key, lockout, "1")
                await r.delete(fail_key)
                return {
                    "locked": True,
                    "attempts": count,
                    "remaining_attempts": 0,
                    "retry_after": lockout,
                }
            return {
                "locked": False,
                "attempts": count,
                "remaining_attempts": max(0, limit - count),
                "retry_after": 0,
            }
        except Exception:
            return {
                "locked": False,
                "attempts": 0,
                "remaining_attempts": limit,
                "retry_after": 0,
            }

    async def clear_login_failures(self, key_id: str) -> None:
        try:
            await self.get_client().delete(
                f"{LOGIN_FAIL_PREFIX}{key_id}",
                f"{LOGIN_LOCK_PREFIX}{key_id}",
            )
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

    async def set_worker_node_heartbeat(
        self, node_id: str, info: dict[str, Any], ttl: int = 45
    ) -> None:
        payload = {"node_id": node_id, "ts": time.time(), **info}
        try:
            await self.get_client().setex(
                f"{WORKER_NODE_PREFIX}{node_id}", ttl, json.dumps(payload, ensure_ascii=False)
            )
            await self.set_worker_heartbeat(payload, ttl=ttl)
        except Exception as exc:
            logger.warning("worker_node_heartbeat_failed", node_id=node_id, error=str(exc))

    async def list_worker_nodes(self) -> list[dict[str, Any]]:
        nodes: list[dict[str, Any]] = []
        try:
            client = self.get_client()
            keys: list[str] = []
            if isinstance(client, InMemoryRedis):
                keys = await client.scan_prefix(WORKER_NODE_PREFIX)
            else:
                async for k in client.scan_iter(match=f"{WORKER_NODE_PREFIX}*"):
                    keys.append(str(k))
            for k in sorted(keys):
                raw = await client.get(k)
                if not raw:
                    continue
                try:
                    data = json.loads(raw)
                    if isinstance(data, dict):
                        nodes.append(data)
                except Exception:
                    continue
            if not nodes:
                legacy = await self.get_worker_heartbeat()
                if legacy and (time.time() - float(legacy.get("ts", 0))) < 60:
                    nodes.append(
                        {
                            "node_id": legacy.get("node_id") or "worker-default",
                            "service": legacy.get("service") or "taskiq-worker",
                            "hostname": legacy.get("hostname") or "unknown",
                            "pid": legacy.get("pid") or 0,
                            "uptime_seconds": legacy.get("uptime_seconds") or 0,
                            "active_tasks": legacy.get("active_tasks") or 0,
                            "completed_tasks": legacy.get("completed_tasks") or 0,
                            "failed_tasks": legacy.get("failed_tasks") or 0,
                            "ts": legacy.get("ts", 0),
                        }
                    )
        except Exception as exc:
            logger.debug("list_worker_nodes_failed", error=str(exc))
        return nodes

    # ── Job cancellation & events ─────────────────────────────────────────

    async def request_job_cancel(self, job_id: str, ttl: int = 600) -> None:
        try:
            await self.get_client().setex(f"{JOB_CANCEL_KEY_PREFIX}{job_id}", ttl, "1")
        except Exception as exc:
            logger.warning("job_cancel_flag_set_failed", job_id=job_id, error=str(exc))

    async def is_job_cancelled(self, job_id: str) -> bool:
        try:
            return bool(await self.get_client().exists(f"{JOB_CANCEL_KEY_PREFIX}{job_id}"))
        except Exception:
            return False

    async def clear_job_cancel(self, job_id: str) -> None:
        try:
            await self.get_client().delete(f"{JOB_CANCEL_KEY_PREFIX}{job_id}")
        except Exception as exc:
            logger.debug("job_cancel_flag_clear_failed", job_id=job_id, error=str(exc))

    async def publish_job_event(self, payload: dict[str, Any]) -> None:
        await self.publish_json(JOBS_EVENTS_CHANNEL, {"event": "job_update", "data": payload})

    async def publish_telemetry_event(self, event: str, payload: dict[str, Any]) -> None:
        await self.publish_json(TELEMETRY_EVENTS_CHANNEL, {"event": event, "data": payload})

    # ── Eval cancellation flags ───────────────────────────────────────────

    async def request_eval_cancel(self, run_id: str, ttl: int = 600) -> None:
        try:
            await self.get_client().setex(f"{EVAL_CANCEL_KEY_PREFIX}{run_id}", ttl, "1")
        except Exception as exc:
            logger.warning("eval_cancel_flag_set_failed", run_id=run_id, error=str(exc))

    async def is_eval_cancelled(self, run_id: str) -> bool:
        try:
            return bool(await self.get_client().exists(f"{EVAL_CANCEL_KEY_PREFIX}{run_id}"))
        except Exception:
            return False

    async def clear_eval_cancel(self, run_id: str) -> None:
        try:
            await self.get_client().delete(f"{EVAL_CANCEL_KEY_PREFIX}{run_id}")
        except Exception as exc:
            logger.debug("eval_cancel_flag_clear_failed", run_id=run_id, error=str(exc))

    # ── Rate limiter ──────────────────────────────────────────────────────

    async def check_rate_limit(self, key: str, max_requests: int, window_seconds: int) -> bool:
        try:
            r = self.get_client()
            count = await r.incr(key)
            if count == 1 or await r.ttl(key) == -1:
                await r.expire(key, window_seconds)
            return count <= max_requests
        except Exception:
            # Fail open when Redis is temporarily unreachable
            return True

    async def check_rate_limit_with_info(
        self, key: str, max_requests: int, window_seconds: int = 60
    ) -> dict[str, Any]:
        limit = max(1, int(max_requests))
        window = max(1, int(window_seconds))
        now = time.time()
        bucket = int(now // window)
        reset_at = (bucket + 1) * window
        retry_after = max(1, int(reset_at - now))
        bucket_key = f"{key}:{bucket}"
        try:
            r = self.get_client()
            count = int(await r.incr(bucket_key))
            if count == 1:
                await r.expire(bucket_key, window + 2)
            allowed = count <= limit
            remaining = max(0, limit - count)
            return {
                "allowed": allowed,
                "limit": limit,
                "used": count,
                "remaining": remaining,
                "reset_at": reset_at,
                "retry_after": retry_after,
            }
        except Exception:
            return {
                "allowed": True,
                "limit": limit,
                "used": 0,
                "remaining": limit,
                "reset_at": reset_at,
                "retry_after": retry_after,
            }

    async def get_rate_limit_usage(
        self, key: str, max_requests: int, window_seconds: int = 60
    ) -> dict[str, int]:
        limit = max(1, int(max_requests))
        window = max(1, int(window_seconds))
        now = time.time()
        bucket = int(now // window)
        reset_at = (bucket + 1) * window
        bucket_key = f"{key}:{bucket}"
        try:
            raw = await self.get_client().get(bucket_key)
            used = int(raw) if raw is not None else 0
        except Exception:
            used = 0
        return {
            "limit": limit,
            "used": max(0, used),
            "remaining": max(0, limit - max(0, used)),
            "reset_at": reset_at,
        }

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
