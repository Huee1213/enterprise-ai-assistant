"""MCP Server management service with encrypted headers, validation, capability discovery, telemetry, and tool playground."""

from __future__ import annotations

import asyncio
import ipaddress
import json
import re
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.mcp_client import (
    discover_server_capabilities,
    format_effective_tool_name,
    invoke_server_tool,
    parse_server_headers,
)
from app.core.exceptions import BadRequestError, NotFoundError
from app.core.security import encrypt_secret, is_masked, mask_secret
from app.models.audit import AuditLog, LlmUsageLog
from app.models.config import McpServer
from app.models.platform import AgentProfile
from app.services import config_service, workspace_service

VALID_TRANSPORTS = {"streamable_http", "sse"}
VALID_CATEGORIES = {"general", "collaboration", "devtools", "data", "search", "custom"}
VALID_AUTH_TYPES = {"none", "bearer", "api_key", "custom_headers"}
BLOCKED_METADATA_HOSTS = {
    "169.254.169.254",
    "metadata.google.internal",
    "metadata.goog",
    "100.100.100.200",
    "169.254.170.2",
}
_TOOL_PREFIX_RE = re.compile(r"^[a-zA-Z0-9_-]{1,32}$")


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def validate_mcp_url(raw_url: str) -> str:
    url = (raw_url or "").strip()
    if not url:
        raise BadRequestError("MCP 服务 URL 不能为空", code="INVALID_MCP_URL")
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise BadRequestError("MCP 服务 URL 仅支持 http:// 或 https:// 协议", code="INVALID_MCP_URL")
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise BadRequestError("MCP 服务 URL 缺少有效主机名", code="INVALID_MCP_URL")
    if host in BLOCKED_METADATA_HOSTS:
        raise BadRequestError("禁止连接云实例元数据地址", code="INVALID_MCP_URL")
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_link_local:
            raise BadRequestError("禁止连接链路本地地址（link-local / metadata）", code="INVALID_MCP_URL")
    except ValueError:
        pass
    return url


def validate_tool_prefix(raw_prefix: str | None) -> str:
    prefix = (raw_prefix or "").strip()
    if not prefix:
        return ""
    if not _TOOL_PREFIX_RE.fullmatch(prefix):
        raise BadRequestError(
            "工具前缀仅允许字母、数字、下划线或短横线，且长度不超过 32 位",
            code="INVALID_TOOL_PREFIX",
        )
    return prefix


def _normalize_transport(raw: str | None) -> str:
    val = (raw or "streamable_http").strip()
    if val not in VALID_TRANSPORTS:
        raise BadRequestError("transport 仅支持 streamable_http 或 sse", code="INVALID_MCP_TRANSPORT")
    return val


def _normalize_category(raw: str | None) -> str:
    val = (raw or "general").strip().lower()
    if val not in VALID_CATEGORIES:
        raise BadRequestError(f"不支持的连接器分类: {val}", code="INVALID_MCP_CATEGORY")
    return val


def _normalize_auth_type(raw: str | None) -> str:
    val = (raw or "none").strip().lower()
    if val not in VALID_AUTH_TYPES:
        raise BadRequestError(f"不支持的鉴权方式: {val}", code="INVALID_MCP_AUTH_TYPE")
    return val


def _normalize_tags(raw: list[Any] | None) -> list[str]:
    if not isinstance(raw, list):
        return []
    seen: set[str] = set()
    out: list[str] = []
    for item in raw:
        val = str(item or "").strip()[:32]
        if not val or val in seen:
            continue
        seen.add(val)
        out.append(val)
        if len(out) >= 12:
            break
    return out


def _normalize_str_list(raw: list[Any] | None) -> list[str]:
    if not isinstance(raw, list):
        return []
    seen: set[str] = set()
    out: list[str] = []
    for item in raw:
        val = str(item or "").strip()
        if not val or val in seen:
            continue
        seen.add(val)
        out.append(val)
    return out


def _mask_headers(server: McpServer) -> dict[str, str]:
    plain_map = parse_server_headers(server)
    return {k: mask_secret(v) for k, v in plain_map.items()}


def _compute_tool_conflicts(
    servers: list[McpServer],
) -> tuple[dict[str, list[str]], list[dict[str, Any]]]:
    """Detect effective non-disabled tool name collisions across enabled MCP servers."""
    owners: dict[str, list[tuple[str, str]]] = {}
    for srv in servers:
        if not srv.enabled:
            continue
        disabled_set = set(srv.disabled_tools) if isinstance(srv.disabled_tools, list) else set()
        cached_tools = srv.cached_tools if isinstance(srv.cached_tools, list) else []
        seen_in_server: set[str] = set()
        for tool in cached_tools:
            if not isinstance(tool, dict):
                continue
            orig_name = str(tool.get("name") or "").strip()
            if not orig_name or orig_name in disabled_set:
                continue
            eff_name = format_effective_tool_name(orig_name, srv.tool_prefix or "")
            if eff_name in seen_in_server:
                continue
            seen_in_server.add(eff_name)
            owners.setdefault(eff_name, []).append((srv.id, srv.name))

    per_server: dict[str, list[str]] = {}
    global_conflicts: list[dict[str, Any]] = []
    for eff_name, entries in sorted(owners.items()):
        if len(entries) <= 1:
            continue
        global_conflicts.append(
            {
                "tool_name": eff_name,
                "servers": [{"id": sid, "name": sname} for sid, sname in entries],
            }
        )
        for sid, _ in entries:
            per_server.setdefault(sid, []).append(eff_name)
    return per_server, global_conflicts


async def _load_bound_agents_map(
    db: AsyncSession, servers: list[McpServer]
) -> dict[str, list[dict[str, Any]]]:
    agents = list(
        (
            await db.execute(
                select(AgentProfile).order_by(
                    AgentProfile.is_default.desc(), AgentProfile.created_at.asc()
                )
            )
        )
        .scalars()
        .all()
    )
    known_ids = {s.id for s in servers}
    tool_to_servers: dict[str, set[str]] = {}
    for srv in servers:
        disabled_set = set(srv.disabled_tools) if isinstance(srv.disabled_tools, list) else set()
        for t in srv.cached_tools if isinstance(srv.cached_tools, list) else []:
            if not isinstance(t, dict):
                continue
            orig = str(t.get("name") or "").strip()
            if not orig or orig in disabled_set:
                continue
            eff = format_effective_tool_name(orig, srv.tool_prefix or "")
            tool_to_servers.setdefault(eff, set()).add(srv.id)

    out: dict[str, list[dict[str, Any]]] = {s.id: [] for s in servers}
    for agent in agents:
        matched: set[str] = set()
        mcp_ids = agent.mcp_ids if isinstance(agent.mcp_ids, list) else []
        for mid in mcp_ids:
            mid_str = str(mid or "")
            if mid_str in known_ids:
                matched.add(mid_str)
        agent_tools = agent.tools if isinstance(agent.tools, list) else []
        for tname in agent_tools:
            for sid in tool_to_servers.get(str(tname or ""), ()):
                matched.add(sid)
        for sid in matched:
            out.setdefault(sid, []).append(
                {
                    "id": agent.id,
                    "name": agent.name,
                    "status": agent.status,
                    "is_default": bool(agent.is_default),
                }
            )
    return out


async def _aggregate_mcp_telemetry(
    db: AsyncSession, servers: list[McpServer]
) -> dict[str, dict[str, Any]]:
    now = datetime.now(UTC)
    cutoff_7d = now - timedelta(days=7)
    cutoff_30d = now - timedelta(days=30)

    name_to_id = {s.name: s.id for s in servers}
    known_ids = {s.id for s in servers}

    logs = list(
        (
            await db.execute(
                select(LlmUsageLog)
                .where(LlmUsageLog.tool_calls_count > 0)
                .order_by(LlmUsageLog.created_at.desc())
                .limit(5000)
            )
        )
        .scalars()
        .all()
    )

    stats: dict[str, dict[str, Any]] = {}

    def _bucket(sid: str) -> dict[str, Any]:
        if sid not in stats:
            stats[sid] = {
                "calls_7d": 0,
                "calls_30d": 0,
                "errors_30d": 0,
                "latency_sum_30d": 0,
                "by_tool": {},
                "recent_calls": [],
            }
        return stats[sid]

    for log in logs:
        ts = _ensure_utc(log.created_at)
        if ts is None or ts < cutoff_30d:
            continue
        detail = log.trace_detail if isinstance(log.trace_detail, dict) else {}
        spans = detail.get("spans")
        if not isinstance(spans, list):
            continue
        for sp in spans:
            if not isinstance(sp, dict) or sp.get("source") != "mcp":
                continue
            if sp.get("action") == "llm_call":
                continue
            raw_sid = str(sp.get("server_id") or "").strip()
            raw_sname = str(sp.get("server_name") or "").strip()
            sid = ""
            if raw_sid and raw_sid in known_ids:
                sid = raw_sid
            elif raw_sname and raw_sname in name_to_id:
                sid = name_to_id[raw_sname]
            if not sid:
                continue

            dur = int(
                sp.get("duration_ms")
                if sp.get("duration_ms") is not None
                else sp.get("durationMs") or 0
            )
            out_text = str(sp.get("output") or "")
            is_err = (
                log.status != "ok"
                or bool(sp.get("is_error"))
                or out_text.startswith("工具执行失败:")
                or out_text.startswith("未找到工具:")
            )
            tool_name = str(sp.get("name") or "")

            b = _bucket(sid)
            b["calls_30d"] += 1
            if ts >= cutoff_7d:
                b["calls_7d"] += 1
            if is_err:
                b["errors_30d"] += 1
            b["latency_sum_30d"] += max(0, dur)

            if tool_name:
                tb = b["by_tool"].setdefault(
                    tool_name, {"name": tool_name, "calls": 0, "errors": 0, "latency_sum": 0}
                )
                tb["calls"] += 1
                if is_err:
                    tb["errors"] += 1
                tb["latency_sum"] += max(0, dur)

            if len(b["recent_calls"]) < 20:
                b["recent_calls"].append(
                    {
                        "trace_id": log.request_id or str(log.id),
                        "timestamp": ts.isoformat(),
                        "username": log.username or "",
                        "tool_name": tool_name,
                        "duration_ms": max(0, dur),
                        "status": "error" if is_err else "ok",
                        "query_preview": (log.query_preview or "")[:120],
                    }
                )
    return stats


def server_to_out(
    server: McpServer,
    *,
    conflicts: list[str] | None = None,
    bound_agent_count: int = 0,
    calls_7d: int = 0,
) -> dict[str, Any]:
    cached_tools = server.cached_tools if isinstance(server.cached_tools, list) else []
    cached_resources = server.cached_resources if isinstance(server.cached_resources, list) else []
    cached_prompts = server.cached_prompts if isinstance(server.cached_prompts, list) else []
    disabled_tools = server.disabled_tools if isinstance(server.disabled_tools, list) else []
    disabled_set = set(disabled_tools)
    effective_tool_count = sum(
        1 for t in cached_tools if isinstance(t, dict) and str(t.get("name") or "") not in disabled_set
    )
    return {
        "id": server.id,
        "name": server.name,
        "description": server.description,
        "transport": server.transport,
        "url": server.url,
        "headers_masked": _mask_headers(server),
        "category": server.category or "general",
        "auth_type": server.auth_type or "none",
        "tool_prefix": server.tool_prefix or "",
        "enabled": bool(server.enabled),
        "require_approval": bool(server.require_approval),
        "timeout_seconds": int(server.timeout_seconds),
        "latency_ms": int(server.latency_ms or 0),
        "hitl_tools": server.hitl_tools if isinstance(server.hitl_tools, list) else [],
        "disabled_tools": disabled_tools,
        "cached_tools": cached_tools,
        "cached_resources": cached_resources,
        "cached_prompts": cached_prompts,
        "server_info": server.server_info if isinstance(server.server_info, dict) else {},
        "tags": server.tags if isinstance(server.tags, list) else [],
        "effective_tool_count": effective_tool_count,
        "disabled_tool_count": len(cached_tools) - effective_tool_count,
        "resource_count": len(cached_resources),
        "prompt_count": len(cached_prompts),
        "bound_agent_count": int(bound_agent_count),
        "calls_7d": int(calls_7d),
        "conflict_tools": list(conflicts or []),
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


async def list_servers_out(db: AsyncSession) -> list[dict[str, Any]]:
    servers = await list_servers(db)
    if not servers:
        return []
    per_server_conflicts, _ = _compute_tool_conflicts(servers)
    bound_map = await _load_bound_agents_map(db, servers)
    telemetry = await _aggregate_mcp_telemetry(db, servers)
    return [
        server_to_out(
            srv,
            conflicts=per_server_conflicts.get(srv.id, []),
            bound_agent_count=len(bound_map.get(srv.id, [])),
            calls_7d=int(telemetry.get(srv.id, {}).get("calls_7d", 0)),
        )
        for srv in servers
    ]


async def get_mcp_summary(db: AsyncSession) -> dict[str, Any]:
    servers = await list_servers(db)
    _, global_conflicts = _compute_tool_conflicts(servers)
    telemetry = await _aggregate_mcp_telemetry(db, servers)
    cfg = await config_service.get_effective_config(db)
    ws = await workspace_service.get_effective_workspace(db)

    total_servers = len(servers)
    enabled_servers = sum(1 for s in servers if s.enabled)
    disabled_servers = total_servers - enabled_servers
    connected_servers = sum(1 for s in servers if s.enabled and s.last_status == "connected")
    error_servers = sum(1 for s in servers if s.enabled and s.last_status == "error")
    unknown_servers = sum(
        1 for s in servers if s.enabled and s.last_status not in ("connected", "error")
    )

    total_tools = 0
    effective_tools = 0
    disabled_tools_count = 0
    total_resources = 0
    total_prompts = 0
    hitl_protected_tools = 0

    for srv in servers:
        c_tools = srv.cached_tools if isinstance(srv.cached_tools, list) else []
        c_res = srv.cached_resources if isinstance(srv.cached_resources, list) else []
        c_prompts = srv.cached_prompts if isinstance(srv.cached_prompts, list) else []
        d_set = set(srv.disabled_tools) if isinstance(srv.disabled_tools, list) else set()
        h_set = set(srv.hitl_tools) if isinstance(srv.hitl_tools, list) else set()

        total_tools += len(c_tools)
        total_resources += len(c_res)
        total_prompts += len(c_prompts)
        eff_for_srv = 0
        for t in c_tools:
            if not isinstance(t, dict):
                continue
            tname = str(t.get("name") or "")
            if tname in d_set:
                disabled_tools_count += 1
                continue
            eff_for_srv += 1
            if srv.enabled and (srv.require_approval or tname in h_set):
                hitl_protected_tools += 1
        effective_tools += eff_for_srv

    calls_7d = sum(int(b["calls_7d"]) for b in telemetry.values())
    calls_30d = sum(int(b["calls_30d"]) for b in telemetry.values())
    errors_30d = sum(int(b["errors_30d"]) for b in telemetry.values())
    latency_sum_30d = sum(int(b["latency_sum_30d"]) for b in telemetry.values())
    avg_latency_ms = round(latency_sum_30d / calls_30d) if calls_30d > 0 else 0

    return {
        "total_servers": total_servers,
        "enabled_servers": enabled_servers,
        "disabled_servers": disabled_servers,
        "connected_servers": connected_servers,
        "error_servers": error_servers,
        "unknown_servers": unknown_servers,
        "total_tools": total_tools,
        "effective_tools": effective_tools,
        "disabled_tools": disabled_tools_count,
        "total_resources": total_resources,
        "total_prompts": total_prompts,
        "hitl_protected_tools": hitl_protected_tools,
        "conflict_count": len(global_conflicts),
        "conflicts": global_conflicts,
        "calls_7d": calls_7d,
        "calls_30d": calls_30d,
        "errors_30d": errors_30d,
        "avg_latency_ms": avg_latency_ms,
        "enable_mcp_tools": bool(cfg.get("enable_mcp_tools", True)),
        "hitl_enforced": bool(getattr(ws, "hitl_enforced", True)),
    }


def _merge_headers(existing: dict[str, str], incoming: dict[str, Any]) -> dict[str, str]:
    merged: dict[str, str] = {}
    for k, v in incoming.items():
        key = str(k).strip()
        if not key:
            continue
        val_str = str(v)
        if is_masked(val_str) and key in existing:
            merged[key] = existing[key]
        elif not is_masked(val_str) and val_str != "":
            merged[key] = val_str
    return merged


async def create_server(db: AsyncSession, data: dict[str, Any]) -> dict[str, Any]:
    name = str(data["name"]).strip()
    if not name:
        raise BadRequestError("MCP 服务名称不能为空")
    dup = (await db.execute(select(McpServer).where(McpServer.name == name))).scalar_one_or_none()
    if dup:
        raise BadRequestError(f"MCP 服务名称已存在: {name}")

    transport = _normalize_transport(data.get("transport"))
    url = validate_mcp_url(str(data["url"]))
    category = _normalize_category(data.get("category"))
    auth_type = _normalize_auth_type(data.get("auth_type"))
    tool_prefix = validate_tool_prefix(data.get("tool_prefix"))

    raw_headers = data.get("headers") or {}
    clean_headers = _merge_headers({}, raw_headers) if isinstance(raw_headers, dict) else {}
    headers_enc = encrypt_secret(json.dumps(clean_headers, ensure_ascii=False)) if clean_headers else ""

    srv = McpServer(
        id=str(uuid.uuid4()),
        name=name,
        description=str(data.get("description") or "").strip(),
        transport=transport,
        url=url,
        headers_encrypted=headers_enc,
        category=category,
        auth_type=auth_type,
        tool_prefix=tool_prefix,
        enabled=bool(data.get("enabled", True)),
        require_approval=bool(data.get("require_approval", False)),
        timeout_seconds=int(data.get("timeout_seconds", 30)),
        latency_ms=int(data.get("latency_ms", 0)),
        hitl_tools=_normalize_str_list(data.get("hitl_tools")),
        disabled_tools=_normalize_str_list(data.get("disabled_tools")),
        cached_tools=list(data.get("cached_tools") or []),
        cached_resources=list(data.get("cached_resources") or []),
        cached_prompts=list(data.get("cached_prompts") or []),
        server_info=dict(data.get("server_info") or {}),
        tags=_normalize_tags(data.get("tags")),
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
        if not new_name:
            raise BadRequestError("MCP 服务名称不能为空")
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
    if data.get("transport") is not None:
        srv.transport = _normalize_transport(str(data["transport"]))
    if data.get("url") is not None:
        srv.url = validate_mcp_url(str(data["url"]))
    if data.get("category") is not None:
        srv.category = _normalize_category(str(data["category"]))
    if data.get("auth_type") is not None:
        srv.auth_type = _normalize_auth_type(str(data["auth_type"]))
    if "tool_prefix" in data and data.get("tool_prefix") is not None:
        srv.tool_prefix = validate_tool_prefix(str(data["tool_prefix"]))
    if data.get("headers") is not None and isinstance(data["headers"], dict):
        existing_headers = parse_server_headers(srv)
        merged = _merge_headers(existing_headers, data["headers"])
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
        srv.hitl_tools = _normalize_str_list(data["hitl_tools"])
    if data.get("disabled_tools") is not None:
        srv.disabled_tools = _normalize_str_list(data["disabled_tools"])
    if data.get("cached_tools") is not None:
        srv.cached_tools = list(data["cached_tools"])
    if data.get("cached_resources") is not None:
        srv.cached_resources = list(data["cached_resources"])
    if data.get("cached_prompts") is not None:
        srv.cached_prompts = list(data["cached_prompts"])
    if data.get("server_info") is not None:
        srv.server_info = dict(data["server_info"])
    if data.get("tags") is not None:
        srv.tags = _normalize_tags(data["tags"])

    await db.commit()
    await db.refresh(srv)
    all_servers = await list_servers(db)
    per_server_conflicts, _ = _compute_tool_conflicts(all_servers)
    bound_map = await _load_bound_agents_map(db, all_servers)
    telemetry = await _aggregate_mcp_telemetry(db, [srv])
    return server_to_out(
        srv,
        conflicts=per_server_conflicts.get(srv.id, []),
        bound_agent_count=len(bound_map.get(srv.id, [])),
        calls_7d=int(telemetry.get(srv.id, {}).get("calls_7d", 0)),
    )


async def delete_server(db: AsyncSession, server_id: str) -> None:
    srv = (await db.execute(select(McpServer).where(McpServer.id == server_id))).scalar_one_or_none()
    if not srv:
        raise NotFoundError("MCP 服务不存在")
    await db.delete(srv)
    await db.commit()


async def _probe_server(srv: McpServer) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        caps = await discover_server_capabilities(srv)
        latency_ms = max(1, int((time.perf_counter() - started) * 1000))
        return {
            "ok": True,
            "latency_ms": latency_ms,
            "tools": list(caps.get("tools") or []),
            "resources": list(caps.get("resources") or []),
            "prompts": list(caps.get("prompts") or []),
            "server_info": dict(caps.get("server_info") or {}),
            "error": "",
        }
    except Exception as exc:
        latency_ms = max(1, int((time.perf_counter() - started) * 1000))
        return {
            "ok": False,
            "latency_ms": latency_ms,
            "tools": [],
            "resources": [],
            "prompts": [],
            "server_info": {},
            "error": str(exc)[:300],
        }


def _apply_probe_result(srv: McpServer, res: dict[str, Any]) -> None:
    srv.last_checked_at = datetime.now(UTC)
    srv.latency_ms = int(res["latency_ms"])
    if res["ok"]:
        srv.cached_tools = res["tools"]
        srv.cached_resources = res["resources"]
        srv.cached_prompts = res["prompts"]
        srv.server_info = res["server_info"]
        srv.last_status = "connected"
        srv.last_error = ""
    else:
        srv.last_status = "error"
        srv.last_error = res["error"]


async def test_server(db: AsyncSession, server_id: str) -> dict[str, Any]:
    srv = (await db.execute(select(McpServer).where(McpServer.id == server_id))).scalar_one_or_none()
    if not srv:
        raise NotFoundError("MCP 服务不存在")
    res = await _probe_server(srv)
    _apply_probe_result(srv, res)
    await db.commit()
    await db.refresh(srv)
    out: dict[str, Any] = {
        "ok": res["ok"],
        "latency_ms": srv.latency_ms,
        "tools": res["tools"],
        "resources": res["resources"],
        "prompts": res["prompts"],
        "server_info": res["server_info"],
        "server": server_to_out(srv),
    }
    if not res["ok"]:
        out["error"] = res["error"]
    return out


async def test_draft_server(db: AsyncSession, data: dict[str, Any]) -> dict[str, Any]:
    url = validate_mcp_url(str(data.get("url") or ""))
    transport = _normalize_transport(data.get("transport"))
    tool_prefix = validate_tool_prefix(data.get("tool_prefix"))
    _normalize_auth_type(data.get("auth_type"))

    existing_headers: dict[str, str] = {}
    server_id = str(data.get("server_id") or "").strip()
    if server_id:
        existing_srv = (
            await db.execute(select(McpServer).where(McpServer.id == server_id))
        ).scalar_one_or_none()
        if existing_srv:
            existing_headers = parse_server_headers(existing_srv)

    raw_headers = data.get("headers") or {}
    merged = _merge_headers(existing_headers, raw_headers) if isinstance(raw_headers, dict) else {}
    headers_enc = encrypt_secret(json.dumps(merged, ensure_ascii=False)) if merged else ""

    temp_srv = McpServer(
        id="draft",
        name=str(data.get("name") or "draft-probe").strip() or "draft-probe",
        transport=transport,
        url=url,
        headers_encrypted=headers_enc,
        tool_prefix=tool_prefix,
        timeout_seconds=max(5, min(180, int(data.get("timeout_seconds") or 30))),
    )
    res = await _probe_server(temp_srv)
    out: dict[str, Any] = {
        "ok": res["ok"],
        "latency_ms": res["latency_ms"],
        "tools": res["tools"],
        "resources": res["resources"],
        "prompts": res["prompts"],
        "server_info": res["server_info"],
    }
    if not res["ok"]:
        out["error"] = res["error"]
    return out


async def test_all_servers(db: AsyncSession, *, enabled_only: bool = False) -> dict[str, Any]:
    servers = await list_servers(db, enabled_only=enabled_only)
    if not servers:
        return {"total": 0, "succeeded": 0, "failed": 0, "results": []}

    probes = await asyncio.gather(*[_probe_server(srv) for srv in servers], return_exceptions=True)
    results: list[dict[str, Any]] = []
    succeeded = 0
    failed = 0
    for srv, outcome in zip(servers, probes, strict=True):
        if isinstance(outcome, BaseException):
            res = {
                "ok": False,
                "latency_ms": 1,
                "tools": [],
                "resources": [],
                "prompts": [],
                "server_info": {},
                "error": str(outcome)[:300],
            }
        else:
            res = outcome
        _apply_probe_result(srv, res)
        if res["ok"]:
            succeeded += 1
        else:
            failed += 1
        results.append(
            {
                "server_id": srv.id,
                "name": srv.name,
                "ok": res["ok"],
                "latency_ms": srv.latency_ms,
                "tool_count": len(res["tools"]),
                "resource_count": len(res["resources"]),
                "prompt_count": len(res["prompts"]),
                "error": res["error"],
            }
        )
    await db.commit()
    return {
        "total": len(servers),
        "succeeded": succeeded,
        "failed": failed,
        "results": results,
    }


async def get_server_detail(db: AsyncSession, server_id: str) -> dict[str, Any]:
    servers = await list_servers(db)
    srv = next((s for s in servers if s.id == server_id), None)
    if srv is None:
        raise NotFoundError("MCP 服务不存在")

    per_server_conflicts, global_conflicts = _compute_tool_conflicts(servers)
    srv_conflict_names = per_server_conflicts.get(srv.id, [])
    srv_conflicts = [c for c in global_conflicts if c["tool_name"] in srv_conflict_names]
    bound_map = await _load_bound_agents_map(db, servers)
    bound_agents = bound_map.get(srv.id, [])
    telemetry = await _aggregate_mcp_telemetry(db, servers)
    bucket = telemetry.get(
        srv.id,
        {
            "calls_7d": 0,
            "calls_30d": 0,
            "errors_30d": 0,
            "latency_sum_30d": 0,
            "by_tool": {},
            "recent_calls": [],
        },
    )
    calls_30d = int(bucket["calls_30d"])
    errors_30d = int(bucket["errors_30d"])
    success_rate = round(((calls_30d - errors_30d) / calls_30d) * 100, 1) if calls_30d > 0 else 100.0
    avg_latency_ms = round(int(bucket["latency_sum_30d"]) / calls_30d) if calls_30d > 0 else 0

    top_tools = sorted(
        [
            {
                "name": item["name"],
                "calls": item["calls"],
                "errors": item["errors"],
                "avg_latency_ms": round(item["latency_sum"] / item["calls"]) if item["calls"] > 0 else 0,
            }
            for item in bucket["by_tool"].values()
        ],
        key=lambda x: x["calls"],
        reverse=True,
    )[:10]

    audit_rows = list(
        (
            await db.execute(
                select(AuditLog)
                .where(AuditLog.resource_type == "mcp_server", AuditLog.resource_id == server_id)
                .order_by(AuditLog.created_at.desc())
                .limit(20)
            )
        )
        .scalars()
        .all()
    )
    recent_audits = [
        {
            "id": a.id,
            "action": a.action,
            "username": a.username,
            "detail": a.detail if isinstance(a.detail, dict) else {},
            "ip_address": a.ip_address,
            "created_at": (_ensure_utc(a.created_at) or datetime.now(UTC)).isoformat(),
        }
        for a in audit_rows
    ]

    return {
        "server": server_to_out(
            srv,
            conflicts=srv_conflict_names,
            bound_agent_count=len(bound_agents),
            calls_7d=int(bucket["calls_7d"]),
        ),
        "conflicts": srv_conflicts,
        "bound_agents": bound_agents,
        "stats": {
            "calls_7d": int(bucket["calls_7d"]),
            "calls_30d": calls_30d,
            "errors_30d": errors_30d,
            "success_rate": success_rate,
            "avg_latency_ms": avg_latency_ms,
        },
        "top_tools": top_tools,
        "recent_calls": bucket["recent_calls"],
        "recent_audits": recent_audits,
    }


async def invoke_tool(
    db: AsyncSession, server_id: str, tool_name: str, arguments: dict[str, Any] | None = None
) -> dict[str, Any]:
    srv = (await db.execute(select(McpServer).where(McpServer.id == server_id))).scalar_one_or_none()
    if not srv:
        raise NotFoundError("MCP 服务不存在")
    clean_tool = (tool_name or "").strip()
    if not clean_tool:
        raise BadRequestError("工具名称不能为空")
    return await invoke_server_tool(srv, clean_tool, arguments or {})
