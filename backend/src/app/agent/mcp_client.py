"""MCP tool client adapter supporting Streamable HTTP and SSE transports."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from typing import Any

import structlog
from langchain_core.tools import BaseTool

from app.core.security import decrypt_secret
from app.models.config import McpServer

logger = structlog.get_logger(__name__)


@dataclass
class LoadedMcpTool:
    tool: BaseTool
    server_id: str
    server_name: str
    require_approval: bool


def parse_server_headers(server: McpServer) -> dict[str, str]:
    raw = decrypt_secret(server.headers_encrypted or "")
    if not raw:
        return {}
    try:
        data = json.loads(raw)
        if isinstance(data, dict):
            return {str(k): str(v) for k, v in data.items()}
    except Exception:
        pass
    return {}


def _build_connection(server: McpServer) -> dict[str, Any]:
    headers = parse_server_headers(server)
    transport = "sse" if server.transport == "sse" else "streamable_http"
    conn: dict[str, Any] = {"transport": transport, "url": server.url}
    if headers:
        conn["headers"] = headers
    return conn


async def discover_server_tools(server: McpServer) -> list[dict[str, Any]]:
    """Connect to one MCP server and return serializable tool metadata list."""
    from langchain_mcp_adapters.client import MultiServerMCPClient

    conn = _build_connection(server)
    client = MultiServerMCPClient({server.name: conn})
    tools = await asyncio.wait_for(
        client.get_tools(), timeout=max(5, int(server.timeout_seconds or 30))
    )
    out: list[dict[str, Any]] = []
    for t in tools:
        schema: dict[str, Any] = {}
        try:
            args_schema = getattr(t, "args_schema", None)
            if isinstance(args_schema, dict):
                schema = args_schema
            elif hasattr(args_schema, "model_json_schema"):
                schema = args_schema.model_json_schema()
        except Exception:
            schema = {}
        out.append(
            {
                "name": t.name,
                "description": (t.description or "")[:300],
                "input_schema": schema,
            }
        )
    return out


async def load_enabled_mcp_tools(servers: list[McpServer]) -> list[LoadedMcpTool]:
    """Load tools from all enabled MCP servers, isolating per-server failures."""
    if not servers:
        return []

    from langchain_mcp_adapters.client import MultiServerMCPClient

    loaded: list[LoadedMcpTool] = []
    for srv in servers:
        if not srv.enabled:
            continue
        try:
            client = MultiServerMCPClient({srv.name: _build_connection(srv)})
            tools = await asyncio.wait_for(
                client.get_tools(), timeout=max(5, int(srv.timeout_seconds or 30))
            )
            hitl_set = set(srv.hitl_tools or []) if isinstance(srv.hitl_tools, list) else set()
            for t in tools:
                loaded.append(
                    LoadedMcpTool(
                        tool=t,
                        server_id=srv.id,
                        server_name=srv.name,
                        require_approval=bool(srv.require_approval) or (t.name in hitl_set),
                    )
                )
        except Exception as exc:
            logger.warning("mcp_load_server_failed", server=srv.name, error=str(exc))
    return loaded
