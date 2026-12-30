"""Comprehensive tests for Agent Orchestration (0013): ACL, versioning, runtime merge, chat/folder/OpenAI/trace integration."""

from __future__ import annotations

import json
import uuid
from typing import Any

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.agent.graph import _build_system_prompt, build_agent_graph
from app.agent.tools import build_builtin_tools
from app.core.database import AsyncSessionLocal
from app.models.audit import LlmUsageLog
from app.models.platform import AgentProfile
from app.services import agent_service, config_service
from tests.conftest import login_as


async def _auth_headers(
    client: AsyncClient, username: str = "admin", password: str = "Admin@123"
) -> dict[str, str]:
    tok = await login_as(client, username=username, password=password)
    return {"Authorization": f"Bearer {tok['access_token']}"}


def _parse_sse(text: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("data: "):
            raw = line[6:].strip()
            if raw and raw != "[DONE]":
                events.append(json.loads(raw))
    return events


@pytest.mark.asyncio
async def test_default_agent_protection_and_atomic_switch(client: AsyncClient) -> None:
    headers = await _auth_headers(client)

    meta = await client.get("/api/v1/agents/meta", headers=headers)
    assert meta.status_code == 200
    meta_data = meta.json()
    tool_ids = [t["id"] for t in meta_data["builtin_tools"]]
    assert set(tool_ids) == {
        "knowledge_search",
        "web_search",
        "summarize_text",
        "get_current_time",
    }
    assert len(meta_data["templates"]) >= 6

    listing = await client.get("/api/v1/agents", headers=headers)
    assert listing.status_code == 200
    body = listing.json()
    assert len(body["items"]) >= 1
    assert "summary" in body
    default_agent = next(a for a in body["items"] if a["is_default"])
    default_id = default_agent["id"]

    # Cannot delete or disable default agent
    assert (await client.delete(f"/api/v1/agents/{default_id}", headers=headers)).status_code == 400
    assert (
        await client.post(
            f"/api/v1/agents/{default_id}/status",
            json={"status": "disabled"},
            headers=headers,
        )
    ).status_code == 400

    # Draft or private agent cannot become default
    draft_resp = await client.post(
        "/api/v1/agents",
        json={
            "name": "合规草稿",
            "status": "draft",
            "visibility": "public",
            "tools": ["kb_hybrid_search", "searxng_web_search"],
        },
        headers=headers,
    )
    assert draft_resp.status_code == 201
    draft_agent = draft_resp.json()
    assert draft_agent["current_version"] == 0
    # Legacy aliases normalized cleanly
    assert draft_agent["tools"] == ["knowledge_search", "web_search"]
    assert (
        await client.post(f"/api/v1/agents/{draft_agent['id']}/set-default", headers=headers)
    ).status_code == 400

    # Publish & make default atomically
    pub = await client.post(
        f"/api/v1/agents/{draft_agent['id']}/publish",
        json={"note": "上线 v1", "updates": {"visibility": "全员默认"}},
        headers=headers,
    )
    assert pub.status_code == 200
    assert pub.json()["agent"]["visibility"] == "public"
    assert pub.json()["agent"]["current_version"] == 1

    switched = await client.post(f"/api/v1/agents/{draft_agent['id']}/set-default", headers=headers)
    assert switched.status_code == 200
    assert switched.json()["is_default"] is True

    items_after = (await client.get("/api/v1/agents", headers=headers)).json()["items"]
    defaults = [a["id"] for a in items_after if a["is_default"]]
    assert defaults == [draft_agent["id"]]

    # Restore original default so later tests are clean
    await client.post(f"/api/v1/agents/{default_id}/set-default", headers=headers)
    del_resp = await client.delete(f"/api/v1/agents/{draft_agent['id']}", headers=headers)
    assert del_resp.status_code == 200


@pytest.mark.asyncio
async def test_versions_rollback_clone_and_import_export(client: AsyncClient) -> None:
    headers = await _auth_headers(client)

    kb_resp = await client.post(
        "/api/v1/knowledge/bases",
        json={"name": "研发规范库", "visibility": "public"},
        headers=headers,
    )
    assert kb_resp.status_code in (200, 201)
    kb_id = kb_resp.json()["id"]

    created = await client.post(
        "/api/v1/agents",
        json={
            "name": "版本测试助手",
            "status": "draft",
            "temperature": 0.2,
            "kb_ids": [kb_id],
            "tools": ["knowledge_search"],
            "system_prompt": "v1 prompt",
        },
        headers=headers,
    )
    assert created.status_code == 201
    aid = created.json()["id"]

    p1 = await client.post(
        f"/api/v1/agents/{aid}/publish", json={"note": "发布第一版"}, headers=headers
    )
    assert p1.status_code == 200
    assert p1.json()["version"]["version"] == 1

    p2 = await client.post(
        f"/api/v1/agents/{aid}/publish",
        json={"note": "调整提示词", "updates": {"system_prompt": "v2 prompt", "temperature": 0.9}},
        headers=headers,
    )
    assert p2.status_code == 200
    assert p2.json()["version"]["version"] == 2
    assert p2.json()["agent"]["system_prompt"] == "v2 prompt"

    vers = (await client.get(f"/api/v1/agents/{aid}/versions", headers=headers)).json()["items"]
    assert [v["version"] for v in vers] == [2, 1]

    rb = await client.post(f"/api/v1/agents/{aid}/versions/1/rollback", headers=headers)
    assert rb.status_code == 200
    assert rb.json()["agent"]["current_version"] == 3
    assert rb.json()["agent"]["system_prompt"] == "v1 prompt"
    assert abs(rb.json()["agent"]["temperature"] - 0.2) < 1e-6

    # Clone creates draft copy
    cloned = await client.post(f"/api/v1/agents/{aid}/clone", headers=headers)
    assert cloned.status_code == 201
    assert cloned.json()["status"] == "draft"
    assert cloned.json()["is_default"] is False
    assert "副本" in cloned.json()["name"]

    # Export and re-import with stale KB/MCP IDs
    exported = (await client.get(f"/api/v1/agents/{aid}/export", headers=headers)).json()
    exported["agent"]["kb_ids"].append("nonexistent-kb-id")
    exported["agent"]["mcp_ids"] = ["nonexistent-mcp-id"]
    exported["agent"]["name"] = "导入测试助手"

    imported = await client.post(
        "/api/v1/agents/import", json={"payload": exported}, headers=headers
    )
    assert imported.status_code == 201
    imp_data = imported.json()
    assert imp_data["agent"]["kb_ids"] == [kb_id]
    assert imp_data["agent"]["mcp_ids"] == []
    assert imp_data["agent"]["status"] == "draft"
    assert len(imp_data["warnings"]) == 2


@pytest.mark.asyncio
async def test_acl_visibility_and_runtime_security_boundaries(client: AsyncClient) -> None:
    admin_headers = await _auth_headers(client)

    # Create a regular user in "法务部"
    suffix = uuid.uuid4().hex[:6]
    uname = f"legal_{suffix}"
    u_resp = await client.post(
        "/api/v1/users",
        json={
            "username": uname,
            "password": "Password123!",
            "display_name": "法务测试员",
            "role": "user",
            "department": "法务部",
        },
        headers=admin_headers,
    )
    assert u_resp.status_code in (200, 201), u_resp.text
    member_headers = await _auth_headers(client, username=uname, password="Password123!")

    # Create private KB owned by admin and public KB
    priv_kb = (
        await client.post(
            "/api/v1/knowledge/bases",
            json={"name": f"绝密库-{suffix}", "visibility": "private"},
            headers=admin_headers,
        )
    ).json()["id"]
    pub_kb = (
        await client.post(
            "/api/v1/knowledge/bases",
            json={"name": f"公开库-{suffix}", "visibility": "public"},
            headers=admin_headers,
        )
    ).json()["id"]

    # Create public, dept(法务部), dept(财务部), private, and draft agents
    a_dept_ok = (
        await client.post(
            "/api/v1/agents",
            json={
                "name": "法务专员",
                "visibility": "department",
                "allowed_departments": ["法务部"],
                "kb_ids": [priv_kb, pub_kb],
                "tools": ["knowledge_search", "web_search", "get_current_time"],
                "hitl_tools": ["knowledge_search"],
                "strict_citation": True,
                "status": "active",
            },
            headers=admin_headers,
        )
    ).json()
    a_dept_no = (
        await client.post(
            "/api/v1/agents",
            json={
                "name": "财务专员",
                "visibility": "部门内部",
                "allowed_departments": ["财务部"],
                "status": "active",
            },
            headers=admin_headers,
        )
    ).json()
    a_priv = (
        await client.post(
            "/api/v1/agents",
            json={"name": "管理员私有", "visibility": "private", "status": "active"},
            headers=admin_headers,
        )
    ).json()

    member_agents = (await client.get("/api/v1/agents", headers=member_headers)).json()["items"]
    member_ids = {a["id"] for a in member_agents}
    assert a_dept_ok["id"] in member_ids
    assert a_dept_no["id"] not in member_ids
    assert a_priv["id"] not in member_ids

    # OpenAI /models respects agent ACL
    oai_models = (await client.get("/api/v1/openai/models", headers=member_headers)).json()["data"]
    oai_ids = {m["id"] for m in oai_models}
    assert f"agent:{a_dept_ok['id']}" in oai_ids
    assert f"agent:{a_dept_no['id']}" not in oai_ids
    assert f"agent:{a_priv['id']}" not in oai_ids

    # Runtime merge enforces KB ACL intersection & global tool cap & HITL on built-in tools
    async with AsyncSessionLocal() as db:
        ag_row = (
            await db.execute(select(AgentProfile).where(AgentProfile.id == a_dept_ok["id"]))
        ).scalar_one()
        base_cfg = await config_service.get_effective_config(db)
        base_cfg["enable_web_search"] = False
        member_me = (await client.get("/api/v1/auth/me", headers=member_headers)).json()
        member_dict = {**member_me, "user_id": member_me["id"]}

        merged_cfg, allowed_kbs, _meta = await agent_service.resolve_agent_runtime_config(
            db, base_cfg, ag_row, member_dict
        )
        assert pub_kb in allowed_kbs
        assert priv_kb not in allowed_kbs

        builtin_tools = build_builtin_tools(
            merged_cfg, allowed_kb_ids=allowed_kbs, captured_sources=[]
        )
        names = {t.name for t in builtin_tools}
        assert "knowledge_search" in names
        assert "get_current_time" in names
        assert "web_search" not in names  # capped by global toggle
        assert "summarize_text" not in names  # filtered by agent tools whitelist

        sys_prompt = _build_system_prompt(merged_cfg, "")
        assert "严格引用约束" in sys_prompt

        class _DummyLlm:
            async def ainvoke(self, _msgs: Any) -> Any:
                return None

        _g, tool_meta = build_agent_graph(
            llm=_DummyLlm(),
            builtin_tools=builtin_tools,
            mcp_tools=[],
            enable_hitl=True,
            use_checkpointer=False,
            hitl_tool_names=set(merged_cfg.get("agent_hitl_tools") or []),
        )
        assert tool_meta["knowledge_search"]["require_approval"] is True
        assert tool_meta["get_current_time"]["require_approval"] is False

        # Stateless OpenAI API excludes HITL-requiring tools
        api_cfg, _api_kbs, _api_meta = await agent_service.resolve_agent_runtime_config(
            db, base_cfg, ag_row, member_dict, stateless_api=True
        )
        api_tools = build_builtin_tools(api_cfg, allowed_kb_ids=allowed_kbs, captured_sources=[])
        assert "knowledge_search" not in {t.name for t in api_tools}


@pytest.mark.asyncio
async def test_chat_folder_playground_and_trace_integration(client: AsyncClient) -> None:
    headers = await _auth_headers(client)

    ag = (
        await client.post(
            "/api/v1/agents",
            json={
                "name": "全链路联动专员",
                "model": "gpt-4.1-mini",
                "temperature": 0.15,
                "status": "active",
                "visibility": "public",
                "welcome_message": "你好，我是联动专员",
                "starter_prompts": ["提问一"],
            },
            headers=headers,
        )
    ).json()
    aid = ag["id"]

    # Folder binds default_agent_id and new conversation inherits it
    folder = (
        await client.post(
            "/api/v1/folders",
            json={"name": "专员工作组", "default_agent_id": aid},
            headers=headers,
        )
    ).json()
    assert folder["default_agent_id"] == aid
    assert folder["default_agent_name"] == "全链路联动专员"

    conv = (
        await client.post(
            "/api/v1/chat/conversations",
            json={"folder_id": folder["id"], "create_artifact": False},
            headers=headers,
        )
    ).json()
    assert conv["agent_id"] == aid

    # Stream chat inherits agent and emits meta.agent_id
    sse_resp = await client.post(
        "/api/v1/chat/stream",
        json={"conversation_id": conv["conversation_id"], "message": "你好，测试联动"},
        headers=headers,
    )
    assert sse_resp.status_code == 200
    events = _parse_sse(sse_resp.text)
    meta_ev = next(e for e in events if e["event"] == "meta")
    assert meta_ev["data"]["agent_id"] == aid
    assert meta_ev["data"]["agent_name"] == "全链路联动专员"

    # Playground stream with draft_override
    pg_resp = await client.post(
        f"/api/v1/agents/{aid}/playground/stream",
        json={
            "message": "沙盒试跑验证",
            "draft_override": {"name": "未保存草稿名", "model": "gpt-4o-mini"},
        },
        headers=headers,
    )
    assert pg_resp.status_code == 200
    pg_events = _parse_sse(pg_resp.text)
    pg_meta = next(e for e in pg_events if e["event"] == "meta")
    assert pg_meta["data"]["agent_name"] == "未保存草稿名"
    assert pg_meta["data"]["model"] == "gpt-4o-mini"
    assert pg_meta["data"]["draft_override_applied"] is True

    # OpenAI compatible endpoint records agent_id
    oai_resp = await client.post(
        "/api/v1/openai/chat/completions",
        json={
            "model": f"agent:{aid}",
            "messages": [{"role": "user", "content": "OpenAI 兼容测试"}],
            "stream": False,
        },
        headers=headers,
    )
    assert oai_resp.status_code == 200

    # Traces filter by agent_id returns all 3 records (chat + playground + openai)
    traces = (await client.get(f"/api/v1/audit/traces?agent_id={aid}", headers=headers)).json()
    assert traces["total"] >= 3
    modes = {item["mode"] for item in traces["items"]}
    assert {"agent", "agent_playground", "openai"}.issubset(modes)
    assert all(item["agent_id"] == aid for item in traces["items"])

    # Agent detail returns 7d metrics and bindings
    detail = (await client.get(f"/api/v1/agents/{aid}", headers=headers)).json()
    assert detail["metrics_7d"]["calls"] >= 3
    assert detail["bindings"]["folder_count"] == 1
    assert detail["bindings"]["conversation_count"] == 1
    assert len(detail["metrics_7d"]["daily"]) == 7

    # Verify DB column populated
    async with AsyncSessionLocal() as db:
        cnt = len(
            (await db.execute(select(LlmUsageLog).where(LlmUsageLog.agent_id == aid)))
            .scalars()
            .all()
        )
        assert cnt >= 3
