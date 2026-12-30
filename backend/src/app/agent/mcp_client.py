"""MCP tool client adapter supporting Streamable HTTP and SSE transports, capability discovery, tool invocation, and concurrent loading."""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import dataclass
from typing import Any

import structlog
from langchain_core.tools import BaseTool

from app.core.security import decrypt_secret
from app.models.config import McpServer

logger = structlog.get_logger(__name__)

MAX_TOOL_OUTPUT_CHARS = 65_536


@dataclass
class LoadedMcpTool:
    tool: BaseTool
    server_id: str
    server_name: str
    require_approval: bool
    original_name: str = ""


def format_effective_tool_name(tool_name: str, tool_prefix: str = "") -> str:
    prefix = (tool_prefix or "").strip()
    if prefix:
        return f"{prefix}__{tool_name}"
    return tool_name


def _apply_tool_prefix(tool: BaseTool, prefix: str) -> BaseTool:
    clean_prefix = (prefix or "").strip()
    if not clean_prefix:
        return tool
    effective_name = f"{clean_prefix}__{tool.name}"
    if hasattr(tool, "model_copy"):
        try:
            return tool.model_copy(update={"name": effective_name})
        except Exception:
            pass
    return tool


def parse_server_headers(server: McpServer) -> dict[str, str]:
    raw = decrypt_secret(getattr(server, "headers_encrypted", "") or "")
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


def _extract_server_info(init_result: Any) -> dict[str, Any]:
    if init_result is None:
        return {}
    info_obj = getattr(init_result, "serverInfo", None) or getattr(
        init_result, "server_info", None
    )
    caps_obj = getattr(init_result, "capabilities", None)
    caps_out: list[str] = []
    if caps_obj is not None:
        for cap_name in ("tools", "resources", "prompts", "logging", "completions"):
            if getattr(caps_obj, cap_name, None) is not None:
                caps_out.append(cap_name)
    out: dict[str, Any] = {
        "name": str(getattr(info_obj, "name", "") or "") if info_obj else "",
        "version": str(getattr(info_obj, "version", "") or "") if info_obj else "",
        "protocol_version": str(
            getattr(init_result, "protocolVersion", "")
            or getattr(init_result, "protocol_version", "")
            or ""
        ),
        "capabilities": caps_out,
    }
    return {k: v for k, v in out.items() if v}


def _serialize_schema_obj(schema: Any) -> dict[str, Any]:
    if isinstance(schema, dict):
        return schema
    if hasattr(schema, "model_json_schema"):
        try:
            return dict(schema.model_json_schema())
        except Exception:
            return {}
    return {}


def _serialize_annotations(ann: Any) -> dict[str, Any]:
    if ann is None:
        return {}
    if isinstance(ann, dict):
        return ann
    out: dict[str, Any] = {}
    for attr in ("title", "readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint"):
        val = getattr(ann, attr, None)
        if val is not None:
            out[attr] = val
    return out


async def discover_server_capabilities(server: McpServer) -> dict[str, Any]:
    """Connect to one MCP server and discover tools (with schemas), resources, prompts, and server_info."""
    from langchain_mcp_adapters.client import MultiServerMCPClient

    conn = _build_connection(server)
    timeout = max(5, int(getattr(server, "timeout_seconds", 30) or 30))
    client = MultiServerMCPClient({server.name: conn})

    tools_out: list[dict[str, Any]] = []
    resources_out: list[dict[str, Any]] = []
    prompts_out: list[dict[str, Any]] = []
    server_info_out: dict[str, Any] = {}

    if hasattr(client, "session"):
        try:
            async with client.session(server.name) as session:
                init_res = getattr(session, "_init_result", None)
                server_info_out = _extract_server_info(init_res)

                t_res = await asyncio.wait_for(session.list_tools(), timeout=timeout)
                raw_tools = getattr(t_res, "tools", None) or []
                for t in raw_tools:
                    schema = _serialize_schema_obj(
                        getattr(t, "inputSchema", None) or getattr(t, "input_schema", None)
                    )
                    item: dict[str, Any] = {
                        "name": str(getattr(t, "name", "")),
                        "description": str(getattr(t, "description", "") or "")[:400],
                        "input_schema": schema,
                    }
                    ann = _serialize_annotations(getattr(t, "annotations", None))
                    if ann:
                        item["annotations"] = ann
                    tools_out.append(item)

                try:
                    r_res = await asyncio.wait_for(session.list_resources(), timeout=timeout)
                    for r in getattr(r_res, "resources", None) or []:
                        resources_out.append(
                            {
                                "uri": str(getattr(r, "uri", "")),
                                "name": str(getattr(r, "name", "")),
                                "description": str(getattr(r, "description", "") or "")[:300],
                                "mime_type": str(
                                    getattr(r, "mimeType", "")
                                    or getattr(r, "mime_type", "")
                                    or ""
                                ),
                            }
                        )
                except Exception:
                    pass

                try:
                    p_res = await asyncio.wait_for(session.list_prompts(), timeout=timeout)
                    for p in getattr(p_res, "prompts", None) or []:
                        args_out = [
                            {
                                "name": str(getattr(a, "name", "")),
                                "description": str(getattr(a, "description", "") or "")[:200],
                                "required": bool(getattr(a, "required", False)),
                            }
                            for a in (getattr(p, "arguments", None) or [])
                        ]
                        prompts_out.append(
                            {
                                "name": str(getattr(p, "name", "")),
                                "description": str(getattr(p, "description", "") or "")[:300],
                                "arguments": args_out,
                            }
                        )
                except Exception:
                    pass

            if not server_info_out and hasattr(client, "get_server_info"):
                try:
                    info_map = await asyncio.wait_for(
                        client.get_server_info(server_name=server.name), timeout=timeout
                    )
                    if isinstance(info_map, dict) and server.name in info_map:
                        server_info_out = _extract_server_info(info_map[server.name])
                except Exception:
                    pass

            return {
                "tools": tools_out,
                "resources": resources_out,
                "prompts": prompts_out,
                "server_info": server_info_out,
            }
        except Exception as exc:
            logger.debug("mcp_session_discovery_failed", server=server.name, error=str(exc))
            raise

    # Fallback path for legacy adapters or test mocks that only implement get_tools()
    tools = await asyncio.wait_for(client.get_tools(), timeout=timeout)
    for t in tools:
        schema = _serialize_schema_obj(getattr(t, "args_schema", None))
        tools_out.append(
            {
                "name": t.name,
                "description": (t.description or "")[:400],
                "input_schema": schema,
            }
        )
    return {
        "tools": tools_out,
        "resources": [],
        "prompts": [],
        "server_info": {},
    }


async def discover_server_tools(server: McpServer) -> list[dict[str, Any]]:
    """Backward-compatible helper returning only serializable tool metadata list."""
    caps = await discover_server_capabilities(server)
    return list(caps.get("tools") or [])


def _normalize_content_blocks(raw_content: Any) -> tuple[list[dict[str, Any]], str]:
    blocks: list[dict[str, Any]] = []
    texts: list[str] = []
    if raw_content is None:
        return blocks, ""
    if isinstance(raw_content, str):
        return [{"type": "text", "text": raw_content}], raw_content
    if not isinstance(raw_content, list):
        txt = str(raw_content)
        return [{"type": "text", "text": txt}], txt

    for item in raw_content:
        if isinstance(item, dict):
            b_type = str(item.get("type") or "text")
            if b_type == "text":
                t_val = str(item.get("text") or "")
                blocks.append({"type": "text", "text": t_val})
                texts.append(t_val)
            else:
                blocks.append(item)
                texts.append(json.dumps(item, ensure_ascii=False))
            continue
        b_type = str(getattr(item, "type", "text") or "text")
        if hasattr(item, "text") and getattr(item, "text", None) is not None:
            t_val = str(item.text)
            blocks.append({"type": b_type, "text": t_val})
            texts.append(t_val)
        elif hasattr(item, "model_dump"):
            dumped = item.model_dump(mode="json")
            blocks.append(dumped)
            texts.append(json.dumps(dumped, ensure_ascii=False))
        else:
            t_val = str(item)
            blocks.append({"type": b_type, "text": t_val})
            texts.append(t_val)
    return blocks, "\n".join(t for t in texts if t)


async def invoke_server_tool(
    server: McpServer, tool_name: str, arguments: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Execute one tool on an MCP server and normalize the result for admin playground debugging."""
    from langchain_mcp_adapters.client import MultiServerMCPClient

    timeout = max(5, int(getattr(server, "timeout_seconds", 30) or 30))
    args = arguments if isinstance(arguments, dict) else {}
    client = MultiServerMCPClient({server.name: _build_connection(server)})
    started = time.perf_counter()

    try:
        content_blocks: list[dict[str, Any]] = []
        structured_content: Any = None
        is_error = False
        output_text = ""

        if hasattr(client, "session"):
            async with client.session(server.name) as session:
                res = await asyncio.wait_for(
                    session.call_tool(tool_name, args), timeout=timeout
                )
            is_error = bool(getattr(res, "isError", False) or getattr(res, "is_error", False))
            raw_content = getattr(res, "content", None)
            content_blocks, output_text = _normalize_content_blocks(raw_content)
            structured_content = getattr(res, "structuredContent", None) or getattr(
                res, "structured_content", None
            )
            if not output_text and structured_content is not None:
                output_text = json.dumps(structured_content, ensure_ascii=False, indent=2)
        else:
            tools = await asyncio.wait_for(client.get_tools(), timeout=timeout)
            target = next((t for t in tools if t.name == tool_name), None)
            if target is None:
                raise ValueError(f"工具「{tool_name}」在目标 MCP 服务上不存在")
            raw_out = await asyncio.wait_for(target.ainvoke(args), timeout=timeout)
            content_blocks, output_text = _normalize_content_blocks(raw_out)

        truncated = False
        if len(output_text) > MAX_TOOL_OUTPUT_CHARS:
            output_text = output_text[:MAX_TOOL_OUTPUT_CHARS]
            truncated = True

        duration_ms = max(1, int((time.perf_counter() - started) * 1000))
        return {
            "ok": not is_error,
            "is_error": is_error,
            "tool_name": tool_name,
            "server_id": getattr(server, "id", ""),
            "server_name": server.name,
            "duration_ms": duration_ms,
            "output_text": output_text,
            "content_blocks": content_blocks,
            "structured_content": structured_content,
            "truncated": truncated,
            "error": output_text if is_error else "",
        }
    except Exception as exc:
        duration_ms = max(1, int((time.perf_counter() - started) * 1000))
        err_msg = str(exc)[:500]
        return {
            "ok": False,
            "is_error": True,
            "tool_name": tool_name,
            "server_id": getattr(server, "id", ""),
            "server_name": server.name,
            "duration_ms": duration_ms,
            "output_text": "",
            "content_blocks": [],
            "structured_content": None,
            "truncated": False,
            "error": err_msg,
        }


async def _load_one_server_tools(srv: McpServer) -> list[LoadedMcpTool]:
    from langchain_mcp_adapters.client import MultiServerMCPClient

    timeout = max(5, int(getattr(srv, "timeout_seconds", 30) or 30))
    client = MultiServerMCPClient({srv.name: _build_connection(srv)})
    tools = await asyncio.wait_for(client.get_tools(), timeout=timeout)
    hitl_raw = getattr(srv, "hitl_tools", None)
    hitl_set = set(hitl_raw) if isinstance(hitl_raw, list) else set()
    disabled_raw = getattr(srv, "disabled_tools", None)
    disabled_set = set(disabled_raw) if isinstance(disabled_raw, list) else set()
    prefix = str(getattr(srv, "tool_prefix", "") or "").strip()

    out: list[LoadedMcpTool] = []
    for t in tools:
        orig_name = str(t.name)
        if orig_name in disabled_set:
            continue
        exposed_tool = _apply_tool_prefix(t, prefix)
        out.append(
            LoadedMcpTool(
                tool=exposed_tool,
                server_id=srv.id,
                server_name=srv.name,
                require_approval=bool(getattr(srv, "require_approval", False))
                or (orig_name in hitl_set),
                original_name=orig_name,
            )
        )
    return out


async def load_enabled_mcp_tools(
    servers: list[McpServer], *, allowed_server_ids: list[str] | None = None
) -> list[LoadedMcpTool]:
    """Load tools from all enabled MCP servers concurrently, isolating per-server failures."""
    if not servers:
        return []
    allowed_set = set(allowed_server_ids) if allowed_server_ids else None
    active = [
        srv
        for srv in servers
        if getattr(srv, "enabled", False) and (allowed_set is None or srv.id in allowed_set)
    ]
    if not active:
        return []

    results = await asyncio.gather(
        *[_load_one_server_tools(srv) for srv in active], return_exceptions=True
    )
    loaded: list[LoadedMcpTool] = []
    for srv, res in zip(active, results, strict=True):
        if isinstance(res, BaseException):
            logger.warning("mcp_load_server_failed", server=srv.name, error=str(res))
            continue
        loaded.extend(res)
    return loaded
