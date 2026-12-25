"""MCP Server management service with encrypted headers and tool discovery."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.mcp_client import discover_server_tools, parse_server_headers
from app.core.exceptions import BadRequestError, NotFoundError
from app.core.security import encrypt_secret, is_masked, mask_secret
from app.models.config import McpServer


def _mask_headers(server: McpServer) -> dict[str, str]:
    plain_map = parse_server_headers(server)
    return {k: mask_secret(v) for k, v in plain_map.items()}


def server_to_out(server: McpServer) -> dict[str, Any]:
    return {
        "id": server.id,
        "name": server.name,
        "description": server.description,
        "transport": server.transport,
        "url": server.url,
        "headers_masked": _mask_headers(server),
        "enabled": bool(server.enabled),
        "require_approval": bool(server.require_approval),
        "timeout_seconds": int(server.timeout_seconds),
        "latency_ms": int(server.latency_ms or 0),
        "hitl_tools": server.hitl_tools if isinstance(server.hitl_tools, list) else [],
        "cached_tools": server.cached_tools if isinstance(server.cached_tools, list) else [],
        "last_status": server.last_status,
        "last_error": server.last_error,
        "last_checked_at": server.last_checked_at.isoformat() if server.last_checked_at else None,
        "created_at": server.created_at.isoformat() if server.created_at else "",
        "updated_at": server.updated_at.isoformat() if server.updated_at else "",
    }


async def list_servers(db: AsyncSession, *, enabled_only: bool = False) -> list[McpServer]:
    stmt = select(McpServer).order_by(McpServer.created_at.asc())
    if enabled_only:
        stmt = stmt.where(McpServer.enabled.is_(True))
    return list((await db.execute(stmt)).scalars().all())


async def create_server(db: AsyncSession, data: dict[str, Any]) -> dict[str, Any]:
    name = str(data["name"]).strip()
    dup = (await db.execute(select(McpServer).where(McpServer.name == name))).scalar_one_or_none()
    if dup:
        raise BadRequestError(f"MCP 服务名称已存在: {name}")
    transport = data.get("transport", "streamable_http")
    if transport not in ("streamable_http", "sse"):
        raise BadRequestError("transport 仅支持 streamable_http 或 sse")
    headers = data.get("headers") or {}
    headers_enc = encrypt_secret(json.dumps(headers, ensure_ascii=False)) if headers else ""
    srv = McpServer(
        id=str(uuid.uuid4()),
        name=name,
        description=str(data.get("description") or "").strip(),
        transport=transport,
        url=str(data["url"]).strip(),
        headers_encrypted=headers_enc,
        enabled=bool(data.get("enabled", True)),
        require_approval=bool(data.get("require_approval", False)),
        timeout_seconds=int(data.get("timeout_seconds", 30)),
        latency_ms=int(data.get("latency_ms", 0)),
        hitl_tools=list(data.get("hitl_tools") or []),
        cached_tools=list(data.get("cached_tools") or []),
    )
    db.add(srv)
    await db.commit()
    await db.refresh(srv)
    return server_to_out(srv)


async def update_server(db: AsyncSession, server_id: str, data: dict[str, Any]) -> dict[str, Any]:
    srv = (await db.execute(select(McpServer).where(McpServer.id == server_id))).scalar_one_or_none()
    if not srv:
        raise NotFoundError("MCP 服务不存在")
    if data.get("name") is not None:
        new_name = str(data["name"]).strip()
        dup = (
            await db.execute(
                select(McpServer).where(McpServer.name == new_name, McpServer.id != server_id)
            )
        ).scalar_one_or_none()
        if dup:
            raise BadRequestError(f"MCP 服务名称已存在: {new_name}")
        srv.name = new_name
    if data.get("description") is not None:
        srv.description = str(data["description"]).strip()
    if data.get("transport") in ("streamable_http", "sse"):
        srv.transport = str(data["transport"])
    if data.get("url") is not None:
        srv.url = str(data["url"]).strip()
    if data.get("headers") is not None:
        existing_headers = parse_server_headers(srv)
        merged: dict[str, str] = {}
        for k, v in data["headers"].items():
            val_str = str(v)
            if is_masked(val_str) and k in existing_headers:
                merged[k] = existing_headers[k]
            elif not is_masked(val_str) and val_str != "":
                merged[k] = val_str
        srv.headers_encrypted = (
            encrypt_secret(json.dumps(merged, ensure_ascii=False)) if merged else ""
        )
    if data.get("enabled") is not None:
        srv.enabled = bool(data["enabled"])
    if data.get("require_approval") is not None:
        srv.require_approval = bool(data["require_approval"])
    if data.get("timeout_seconds") is not None:
        srv.timeout_seconds = int(data["timeout_seconds"])
    if data.get("latency_ms") is not None:
        srv.latency_ms = int(data["latency_ms"])
    if data.get("hitl_tools") is not None:
        srv.hitl_tools = list(data["hitl_tools"])
    if data.get("cached_tools") is not None:
        srv.cached_tools = list(data["cached_tools"])

    await db.commit()
    await db.refresh(srv)
    return server_to_out(srv)


async def delete_server(db: AsyncSession, server_id: str) -> None:
    srv = (await db.execute(select(McpServer).where(McpServer.id == server_id))).scalar_one_or_none()
    if not srv:
        raise NotFoundError("MCP 服务不存在")
    await db.delete(srv)
    await db.commit()


async def test_server(db: AsyncSession, server_id: str) -> dict[str, Any]:
    import time

    srv = (await db.execute(select(McpServer).where(McpServer.id == server_id))).scalar_one_or_none()
    if not srv:
        raise NotFoundError("MCP 服务不存在")
    srv.last_checked_at = datetime.now(UTC)
    started = time.perf_counter()
    try:
        tools = await discover_server_tools(srv)
        srv.latency_ms = max(1, int((time.perf_counter() - started) * 1000))
        srv.cached_tools = tools
        srv.last_status = "connected"
        srv.last_error = ""
        await db.commit()
        await db.refresh(srv)
        return {
            "ok": True,
            "latency_ms": srv.latency_ms,
            "tools": tools,
            "server": server_to_out(srv),
        }
    except Exception as exc:
        srv.latency_ms = max(1, int((time.perf_counter() - started) * 1000))
        srv.last_status = "error"
        srv.last_error = str(exc)[:300]
        await db.commit()
        await db.refresh(srv)
        return {
            "ok": False,
            "latency_ms": srv.latency_ms,
            "error": srv.last_error,
            "tools": [],
            "server": server_to_out(srv),
        }
