"""Comprehensive tests for MCP & Connectors governance, capability discovery, telemetry, tool playground, and RBAC."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

from httpx import AsyncClient
from langchain_core.tools import tool
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.mcp_client import load_enabled_mcp_tools
from app.models.audit import AuditLog, LlmUsageLog
from app.models.config import McpServer
from app.models.platform import AgentProfile
from app.services import audit_service, config_service
from tests.conftest import login_as


def _make_fake_session_client(
    *,
    tools: list[Any] | None = None,
    resources: list[Any] | None = None,
    prompts: list[Any] | None = None,
    init_result: Any = None,
    call_result: Any = None,
    fail_with: Exception | None = None,
    seen_conns: list[dict[str, Any]] | None = None,
):
    class _FakeSession:
        def __init__(self) -> None:
            self._init_result = init_result

        async def list_tools(self):
            return SimpleNamespace(tools=tools or [])

        async def list_resources(self):
            return SimpleNamespace(resources=resources or [])

        async def list_prompts(self):
            return SimpleNamespace(prompts=prompts or [])

        async def call_tool(self, name: str, arguments: dict[str, Any] | None = None):
            if fail_with:
                raise fail_with
            if callable(call_result):
                return call_result(name, arguments or {})
            return call_result

    class _FakeClient:
        def __init__(self, connections: dict[str, Any]) -> None:
            if seen_conns is not None:
                seen_conns.append(connections)

        @asynccontextmanager
        async def session(self, _server_name: str):
            if fail_with:
                raise fail_with
            yield _FakeSession()

        async def get_tools(self):
            if fail_with:
                raise fail_with
            return tools or []

    return _FakeClient


async def test_mcp_url_ssrf_and_prefix_validation(client: AsyncClient) -> None:
    admin_auth = await login_as(client)
    hdr = {"Authorization": f"Bearer {admin_auth['access_token']}"}

    bad_urls = [
        "file:///etc/passwd",
        "ftp://example.com/mcp",
        "http://169.254.169.254/latest/meta-data/",
        "http://metadata.google.internal/computeMetadata/v1/",
        "http://[fe80::1]/mcp",
        "http:///no-host",
    ]
    for bad in bad_urls:
        resp = await client.post(
            "/api/v1/mcp/servers",
            headers=hdr,
            json={"name": f"bad-{hash(bad)}", "url": bad, "transport": "streamable_http"},
        )
        assert resp.status_code == 400, f"Expected 400 for {bad}, got {resp.status_code}"
        assert resp.json().get("code") == "INVALID_MCP_URL"

    bad_prefix = await client.post(
        "/api/v1/mcp/servers",
        headers=hdr,
        json={"name": "bad-prefix", "url": "http://mcp-svc:8080/mcp", "tool_prefix": "bad prefix!"},
    )
    assert bad_prefix.status_code == 400
    assert bad_prefix.json().get("code") == "INVALID_TOOL_PREFIX"

    ok_lan = await client.post(
        "/api/v1/mcp/servers",
        headers=hdr,
        json={
            "name": "lan-ok",
            "url": "http://mcp-internal:8080/mcp",
            "tool_prefix": "gh-v2",
            "category": "devtools",
            "auth_type": "bearer",
            "tags": ["git", " git ", "ci", ""],
            "headers": {"Authorization": "Bearer secret-token-12345"},
        },
    )
    assert ok_lan.status_code == 201
    data = ok_lan.json()
    assert data["tool_prefix"] == "gh-v2"
    assert data["category"] == "devtools"
    assert data["auth_type"] == "bearer"
    assert data["tags"] == ["git", "ci"]
    assert "secret-token-12345" not in str(data["headers_masked"])
    assert "•" in data["headers_masked"]["Authorization"]


async def test_mcp_capability_discovery_draft_test_and_batch_check(
    client: AsyncClient, db_session: AsyncSession, monkeypatch
) -> None:
    admin_auth = await login_as(client)
    hdr = {"Authorization": f"Bearer {admin_auth['access_token']}"}

    create_ok = await client.post(
        "/api/v1/mcp/servers",
        headers=hdr,
        json={
            "name": "docs-hub",
            "url": "https://docs.example.com/mcp",
            "auth_type": "bearer",
            "headers": {"Authorization": "Bearer super-secret-999"},
            "category": "collaboration",
            "tool_prefix": "docs",
        },
    )
    assert create_ok.status_code == 201
    srv_ok_id = create_ok.json()["id"]
    masked_auth = create_ok.json()["headers_masked"]["Authorization"]

    create_fail = await client.post(
        "/api/v1/mcp/servers",
        headers=hdr,
        json={
            "name": "broken-svc",
            "url": "https://broken.example.com/mcp",
            "category": "custom",
        },
    )
    assert create_fail.status_code == 201
    srv_fail_id = create_fail.json()["id"]

    seen_conns: list[dict[str, Any]] = []
    fake_init = SimpleNamespace(
        serverInfo=SimpleNamespace(name="DocsMCP", version="2.1.0"),
        protocolVersion="2025-03-26",
        capabilities=SimpleNamespace(tools={}, resources={}, prompts={}),
    )
    fake_tool = SimpleNamespace(
        name="search_docs",
        description="Search enterprise wiki",
        inputSchema={
            "type": "object",
            "properties": {"query": {"type": "string", "description": "Keyword"}},
            "required": ["query"],
        },
        annotations=SimpleNamespace(readOnlyHint=True),
    )
    fake_res = SimpleNamespace(
        uri="docs://handbook",
        name="员工手册",
        description="最新规章制度",
        mimeType="text/markdown",
    )
    fake_prompt = SimpleNamespace(
        name="summarize_policy",
        description="总结制度条款",
        arguments=[SimpleNamespace(name="topic", description="主题", required=True)],
    )

    class _DispatchClient:
        def __init__(self, connections: dict[str, Any]) -> None:
            seen_conns.append(connections)
            self._conn = next(iter(connections.values()))

        @asynccontextmanager
        async def session(self, _server_name: str):
            if "broken.example.com" in self._conn["url"]:
                raise RuntimeError("Connection refused")

            class _Sess:
                _init_result = fake_init

                async def list_tools(self):
                    return SimpleNamespace(tools=[fake_tool])

                async def list_resources(self):
                    return SimpleNamespace(resources=[fake_res])

                async def list_prompts(self):
                    return SimpleNamespace(prompts=[fake_prompt])

                async def call_tool(self, name: str, arguments: dict[str, Any] | None = None):
                    if name == "fail_tool":
                        return SimpleNamespace(
                            isError=True,
                            content=[SimpleNamespace(type="text", text="boom error")],
                        )
                    return SimpleNamespace(
                        isError=False,
                        content=[SimpleNamespace(type="text", text=f"result:{name}:{arguments}")],
                        structuredContent={"matched": 1},
                    )

            yield _Sess()

    monkeypatch.setattr("langchain_mcp_adapters.client.MultiServerMCPClient", _DispatchClient)

    # Draft test in edit mode preserves masked Authorization header
    draft_resp = await client.post(
        "/api/v1/mcp/servers/test-draft",
        headers=hdr,
        json={
            "server_id": srv_ok_id,
            "name": "docs-hub",
            "url": "https://docs.example.com/mcp",
            "auth_type": "bearer",
            "headers": {"Authorization": masked_auth},
        },
    )
    assert draft_resp.status_code == 200
    draft_data = draft_resp.json()
    assert draft_data["ok"] is True
    assert draft_data["server_info"]["name"] == "DocsMCP"
    assert len(draft_data["tools"]) == 1
    assert draft_data["tools"][0]["annotations"]["readOnlyHint"] is True
    assert len(draft_data["resources"]) == 1
    assert len(draft_data["prompts"]) == 1
    assert seen_conns[-1]["docs-hub"]["headers"]["Authorization"] == "Bearer super-secret-999"

    # Batch health check persists mixed outcomes
    batch_resp = await client.post(
        "/api/v1/mcp/servers/test-all", headers=hdr, json={"enabled_only": False}
    )
    assert batch_resp.status_code == 200
    batch = batch_resp.json()
    assert batch["total"] == 2
    assert batch["succeeded"] == 1
    assert batch["failed"] == 1

    # Verify DB persisted resources, prompts, server_info on ok server and error on broken server
    ok_row = (
        await db_session.execute(select(McpServer).where(McpServer.id == srv_ok_id))
    ).scalar_one()
    fail_row = (
        await db_session.execute(select(McpServer).where(McpServer.id == srv_fail_id))
    ).scalar_one()
    assert ok_row.last_status == "connected"
    assert len(ok_row.cached_resources) == 1
    assert len(ok_row.cached_prompts) == 1
    assert ok_row.server_info["version"] == "2.1.0"
    assert fail_row.last_status == "error"

    # Playground tool invocation (success and isError)
    inv_ok = await client.post(
        f"/api/v1/mcp/servers/{srv_ok_id}/tools/search_docs/invoke",
        headers=hdr,
        json={"arguments": {"query": "年假"}},
    )
    assert inv_ok.status_code == 200
    assert inv_ok.json()["ok"] is True
    assert "search_docs" in inv_ok.json()["output_text"]
    assert inv_ok.json()["structured_content"] == {"matched": 1}

    inv_err = await client.post(
        f"/api/v1/mcp/servers/{srv_ok_id}/tools/fail_tool/invoke",
        headers=hdr,
        json={"arguments": {}},
    )
    assert inv_err.status_code == 200
    assert inv_err.json()["ok"] is False
    assert inv_err.json()["is_error"] is True
    assert "boom error" in inv_err.json()["error"]

    # Audit logs recorded with unified mcp_server.* action names
    audits = (
        await db_session.execute(
            select(AuditLog.action).where(AuditLog.resource_type == "mcp_server")
        )
    ).scalars().all()
    assert "mcp_server.test_all" in audits
    assert "mcp_server.tool_invoke" in audits


async def test_mcp_tool_prefix_disabled_tools_and_concurrent_isolation(monkeypatch) -> None:
    @tool("lookup")
    async def lookup_tool(q: str) -> str:
        """Lookup record."""
        return q

    @tool("drop_all")
    async def drop_tool(confirm: bool) -> str:
        """Drop records."""
        return str(confirm)

    srv_a = SimpleNamespace(
        id="srv-a",
        name="svc-a",
        transport="streamable_http",
        url="http://a.local/mcp",
        headers_encrypted="",
        enabled=True,
        require_approval=False,
        timeout_seconds=10,
        tool_prefix="crm",
        hitl_tools=["lookup"],
        disabled_tools=["drop_all"],
    )
    srv_b = SimpleNamespace(
        id="srv-b",
        name="svc-b",
        transport="streamable_http",
        url="http://b.local/mcp",
        headers_encrypted="",
        enabled=True,
        require_approval=False,
        timeout_seconds=10,
        tool_prefix="",
        hitl_tools=[],
        disabled_tools=[],
    )
    srv_disabled = SimpleNamespace(
        id="srv-off",
        name="svc-off",
        transport="streamable_http",
        url="http://off.local/mcp",
        headers_encrypted="",
        enabled=False,
        require_approval=False,
        timeout_seconds=10,
        tool_prefix="",
        hitl_tools=[],
        disabled_tools=[],
    )

    class _MixedClient:
        def __init__(self, conns: dict[str, Any]) -> None:
            self._name = next(iter(conns.keys()))

        async def get_tools(self):
            if self._name == "svc-b":
                raise TimeoutError("unreachable")
            return [lookup_tool, drop_tool]

    monkeypatch.setattr("langchain_mcp_adapters.client.MultiServerMCPClient", _MixedClient)

    loaded = await load_enabled_mcp_tools([srv_a, srv_b, srv_disabled])
    assert len(loaded) == 1
    assert loaded[0].tool.name == "crm__lookup"
    assert loaded[0].original_name == "lookup"
    assert loaded[0].require_approval is True
    assert loaded[0].server_id == "srv-a"
    # Original tool object must remain unmutated
    assert lookup_tool.name == "lookup"

    # allowed_server_ids filters out srv_a
    assert await load_enabled_mcp_tools([srv_a, srv_b], allowed_server_ids=["srv-other"]) == []


async def test_mcp_conflicts_summary_detail_telemetry_and_rbac(
    client: AsyncClient, db_session: AsyncSession
) -> None:
    admin_auth = await login_as(client)
    hdr = {"Authorization": f"Bearer {admin_auth['access_token']}"}

    # Create two enabled servers with overlapping cached tool name "search"
    s1 = (
        await client.post(
            "/api/v1/mcp/servers",
            headers=hdr,
            json={
                "name": "search-a",
                "url": "https://a.example.com/mcp",
                "cached_tools": [{"name": "search", "description": "A search"}],
                "hitl_tools": ["search"],
            },
        )
    ).json()
    s2 = (
        await client.post(
            "/api/v1/mcp/servers",
            headers=hdr,
            json={
                "name": "search-b",
                "url": "https://b.example.com/mcp",
                "cached_tools": [{"name": "search", "description": "B search"}],
            },
        )
    ).json()

    # Bind agent to s1 via mcp_ids
    agent = AgentProfile(
        id="ag-mcp-test",
        name="研发助手",
        mcp_ids=[s1["id"]],
        tools=[],
        status="active",
        is_default=False,
    )
    db_session.add(agent)

    # Insert telemetry logs: 1 ok call within 7d + 1 error call 15d ago + 1 planning llm_call (must not double count)
    now = datetime.now(UTC)
    db_session.add_all(
        [
            LlmUsageLog(
                username="alice",
                request_id="trace-recent",
                tool_calls_count=1,
                status="ok",
                query_preview="查询研发进度",
                trace_detail={
                    "spans": [
                        {
                            "action": "llm_call",
                            "source": "mcp",
                            "server_id": s1["id"],
                            "server_name": "search-a",
                            "name": "search",
                            "duration_ms": 0,
                        },
                        {
                            "action": "tool_execution",
                            "source": "mcp",
                            "server_id": s1["id"],
                            "server_name": "search-a",
                            "name": "search",
                            "duration_ms": 120,
                            "output": "ok",
                        },
                    ]
                },
                created_at=now - timedelta(days=1),
            ),
            LlmUsageLog(
                username="bob",
                request_id="trace-old",
                tool_calls_count=1,
                status="ok",
                query_preview="历史查询",
                trace_detail={
                    "spans": [
                        {
                            "action": "tool_execution",
                            "source": "mcp",
                            "server_name": "search-a",
                            "name": "search",
                            "duration_ms": 280,
                            "output": "工具执行失败: timeout",
                        }
                    ]
                },
                created_at=now - timedelta(days=15),
            ),
        ]
    )
    await db_session.commit()

    # Summary reports conflict and enable_mcp_tools flag
    await config_service.save_config_overrides(
        db_session, {"enable_mcp_tools": False}, updated_by="admin"
    )
    summary_resp = await client.get("/api/v1/mcp/summary", headers=hdr)
    assert summary_resp.status_code == 200
    summary = summary_resp.json()
    assert summary["conflict_count"] == 1
    assert summary["conflicts"][0]["tool_name"] == "search"
    assert summary["enable_mcp_tools"] is False
    assert summary["calls_7d"] == 1
    assert summary["calls_30d"] == 2
    assert summary["errors_30d"] == 1
    assert summary["avg_latency_ms"] == 200
    assert summary["hitl_protected_tools"] == 1

    # Detail endpoint exposes bound agents, telemetry, and recent audits
    detail_resp = await client.get(f"/api/v1/mcp/servers/{s1['id']}/detail", headers=hdr)
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert len(detail["bound_agents"]) == 1
    assert detail["bound_agents"][0]["name"] == "研发助手"
    assert detail["stats"]["calls_7d"] == 1
    assert detail["stats"]["calls_30d"] == 2
    assert detail["stats"]["errors_30d"] == 1
    assert detail["stats"]["success_rate"] == 50.0
    assert detail["top_tools"][0]["name"] == "search"
    assert len(detail["recent_calls"]) == 2
    assert any(a["action"] == "mcp_server.create" for a in detail["recent_audits"])

    # Adding tool_prefix on s2 clears the conflict
    upd = await client.put(
        f"/api/v1/mcp/servers/{s2['id']}", headers=hdr, json={"tool_prefix": "kb2"}
    )
    assert upd.status_code == 200
    assert upd.json()["conflict_tools"] == []
    summary_after = (await client.get("/api/v1/mcp/summary", headers=hdr)).json()
    assert summary_after["conflict_count"] == 0

    # RBAC: agent.config-only user can list /servers, forbidden on mutations/detail/summary
    eng_create = await client.post(
        "/api/v1/users",
        headers=hdr,
        json={"username": "agent_eng", "password": "Password123!", "role": "admin"},
    )
    assert eng_create.status_code == 201
    eng_id = eng_create.json()["id"]
    perm_resp = await client.put(
        f"/api/v1/auth/admins/{eng_id}/permissions",
        headers=hdr,
        json={"permissions": ["agent.config"]},
    )
    assert perm_resp.status_code == 200
    eng_auth = await login_as(client, username="agent_eng", password="Password123!")
    eng_hdr = {"Authorization": f"Bearer {eng_auth['access_token']}"}
    assert (await client.get("/api/v1/mcp/servers", headers=eng_hdr)).status_code == 200
    assert (await client.get("/api/v1/mcp/summary", headers=eng_hdr)).status_code == 403
    assert (await client.get(f"/api/v1/mcp/servers/{s1['id']}/detail", headers=eng_hdr)).status_code == 403
    assert (
        await client.post(
            "/api/v1/mcp/servers",
            headers=eng_hdr,
            json={"name": "nope", "url": "https://x.example.com/mcp"},
        )
    ).status_code == 403

    # Plain employee cannot list MCP servers
    emp_create = await client.post(
        "/api/v1/users",
        headers=hdr,
        json={"username": "plain_emp", "password": "Password123!", "role": "user"},
    )
    assert emp_create.status_code == 201
    emp_auth = await login_as(client, username="plain_emp", password="Password123!")
    emp_hdr = {"Authorization": f"Bearer {emp_auth['access_token']}"}
    assert (await client.get("/api/v1/mcp/servers", headers=emp_hdr)).status_code == 403

    # Audit classification supports both unified and legacy action names
    cls_invoke = audit_service.classify_audit_action("mcp_server.tool_invoke", "mcp_server")
    assert cls_invoke["category"] == "config"
    assert cls_invoke["risk"] == "medium"
    assert cls_invoke["action_label"] == "在线试跑 MCP 工具"
    cls_legacy = audit_service.classify_audit_action("mcp.server.create", "mcp_server")
    assert cls_legacy["category"] == "config"
    assert cls_legacy["action_label"] == "创建 MCP 服务"
