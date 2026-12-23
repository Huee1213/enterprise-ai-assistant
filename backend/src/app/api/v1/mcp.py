"""MCP server management API routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_permission
from app.core.database import get_db
from app.core.permissions import PERM_MCP_MANAGE
from app.schemas import McpServerCreate, McpServerOut, McpServerUpdate
from app.services import audit_service, mcp_service

router = APIRouter(prefix="/mcp", tags=["MCP Servers"])


@router.get("/servers", response_model=list[McpServerOut])
async def list_servers(
    _admin: dict[str, Any] = Depends(require_permission(PERM_MCP_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    rows = await mcp_service.list_servers(db)
    return [mcp_service.server_to_out(r) for r in rows]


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
        action="mcp.server.create",
        user=admin_user,
        resource_type="mcp_server",
        resource_id=srv["id"],
        detail={"name": srv["name"], "url": srv["url"]},
        request=request,
    )
    return srv


@router.put("/servers/{server_id}", response_model=McpServerOut)
async def update_server(
    server_id: str,
    body: McpServerUpdate,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_MCP_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    srv = await mcp_service.update_server(db, server_id, body.model_dump(exclude_none=True))
    await audit_service.record_audit(
        db,
        action="mcp.server.update",
        user=admin_user,
        resource_type="mcp_server",
        resource_id=server_id,
        detail={"name": srv["name"], "enabled": srv["enabled"]},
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
        action="mcp.server.delete",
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
        action="mcp.server.test",
        user=admin_user,
        resource_type="mcp_server",
        resource_id=server_id,
        detail={"ok": res["ok"], "tool_count": len(res.get("tools", []))},
        request=request,
    )
    return res
