"""MCP server management, capability discovery, batch health check, and tool playground API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_any_permission, require_permission
from app.core.database import get_db
from app.core.permissions import PERM_AGENT_CONFIG, PERM_MCP_MANAGE
from app.schemas import (
    McpBatchTestRequest,
    McpDraftTestRequest,
    McpServerCreate,
    McpServerOut,
    McpServerUpdate,
    McpToolInvokeRequest,
)
from app.services import audit_service, mcp_service

router = APIRouter(prefix="/mcp", tags=["MCP Servers"])


@router.get("/summary")
async def get_summary(
    _admin: dict[str, Any] = Depends(require_permission(PERM_MCP_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    return await mcp_service.get_mcp_summary(db)


@router.get("/servers", response_model=list[McpServerOut])
async def list_servers(
    _admin: dict[str, Any] = Depends(require_any_permission(PERM_MCP_MANAGE, PERM_AGENT_CONFIG)),
    db: AsyncSession = Depends(get_db),
):
    return await mcp_service.list_servers_out(db)


@router.post("/servers/test-draft")
async def test_draft_server(
    body: McpDraftTestRequest,
    _admin: dict[str, Any] = Depends(require_permission(PERM_MCP_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    return await mcp_service.test_draft_server(db, body.model_dump())


@router.post("/servers/test-all")
async def test_all_servers(
    request: Request,
    body: McpBatchTestRequest | None = None,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_MCP_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    enabled_only = bool(body.enabled_only) if body else False
    res = await mcp_service.test_all_servers(db, enabled_only=enabled_only)
    await audit_service.record_audit(
        db,
        action="mcp_server.test_all",
        user=admin_user,
        resource_type="mcp_server",
        resource_id="batch",
        detail={
            "enabled_only": enabled_only,
            "total": res["total"],
            "succeeded": res["succeeded"],
            "failed": res["failed"],
        },
        request=request,
    )
    return res


@router.post("/servers", response_model=McpServerOut, status_code=201)
async def create_server(
    body: McpServerCreate,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_MCP_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    srv = await mcp_service.create_server(db, body.model_dump())
    await audit_service.record_audit(
        db,
        action="mcp_server.create",
        user=admin_user,
        resource_type="mcp_server",
        resource_id=srv["id"],
        detail={
            "name": srv["name"],
            "url": srv["url"],
            "transport": srv["transport"],
            "category": srv["category"],
            "auth_type": srv["auth_type"],
            "tool_prefix": srv["tool_prefix"],
        },
        request=request,
    )
    return srv


@router.get("/servers/{server_id}/detail")
async def get_server_detail(
    server_id: str,
    _admin: dict[str, Any] = Depends(require_permission(PERM_MCP_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    return await mcp_service.get_server_detail(db, server_id)


@router.put("/servers/{server_id}", response_model=McpServerOut)
async def update_server(
    server_id: str,
    body: McpServerUpdate,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_MCP_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    payload = body.model_dump(exclude_none=True)
    srv = await mcp_service.update_server(db, server_id, payload)
    await audit_service.record_audit(
        db,
        action="mcp_server.update",
        user=admin_user,
        resource_type="mcp_server",
        resource_id=server_id,
        detail={
            "name": srv["name"],
            "enabled": srv["enabled"],
            "fields": sorted(k for k in payload if k != "headers"),
            "headers_updated": "headers" in payload,
        },
        request=request,
    )
    return srv


@router.delete("/servers/{server_id}")
async def delete_server(
    server_id: str,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_MCP_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    await mcp_service.delete_server(db, server_id)
    await audit_service.record_audit(
        db,
        action="mcp_server.delete",
        user=admin_user,
        resource_type="mcp_server",
        resource_id=server_id,
        request=request,
    )
    return {"status": "deleted"}


@router.post("/servers/{server_id}/test")
async def test_server(
    server_id: str,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_MCP_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    res = await mcp_service.test_server(db, server_id)
    await audit_service.record_audit(
        db,
        action="mcp_server.test",
        user=admin_user,
        resource_type="mcp_server",
        resource_id=server_id,
        detail={
            "ok": res["ok"],
            "latency_ms": res["latency_ms"],
            "tool_count": len(res.get("tools", [])),
            "resource_count": len(res.get("resources", [])),
            "prompt_count": len(res.get("prompts", [])),
        },
        request=request,
    )
    return res


@router.post("/servers/{server_id}/tools/{tool_name}/invoke")
async def invoke_tool(
    server_id: str,
    tool_name: str,
    body: McpToolInvokeRequest,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_MCP_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    res = await mcp_service.invoke_tool(db, server_id, tool_name, body.arguments)
    await audit_service.record_audit(
        db,
        action="mcp_server.tool_invoke",
        user=admin_user,
        resource_type="mcp_server",
        resource_id=server_id,
        detail={
            "tool_name": tool_name,
            "ok": res["ok"],
            "is_error": res["is_error"],
            "duration_ms": res["duration_ms"],
            "arg_keys": sorted(body.arguments.keys()),
        },
        request=request,
    )
    return res
