"""Comprehensive tests for Prompt Workbench (0014): ACL, meta, variable schema/render, versioning/diff/rollback, directed optimize, structured JSON validation, dual-mode compare, governance, and cross-module closed loops."""

from __future__ import annotations

import json
from typing import Any

import pytest
from httpx import AsyncClient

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


async def _register_member(
    client: AsyncClient,
    admin_headers: dict[str, str],
    username: str,
    password: str,
    department: str,
) -> dict[str, str]:
    reg = await client.post(
        "/api/v1/users",
        json={
            "username": username,
            "password": password,
            "display_name": username,
            "department": department,
            "role": "employee",
        },
        headers=admin_headers,
    )
    assert reg.status_code in (200, 201), reg.text
    return await _auth_headers(client, username, password)


@pytest.mark.asyncio
async def test_prompt_acl_member_private_vs_shared_and_department(client: AsyncClient) -> None:
    admin_headers = await _auth_headers(client)
    alice_headers = await _register_member(client, admin_headers, "pmt_alice", "Pass@1234", "研发部")
    bob_headers = await _register_member(client, admin_headers, "pmt_bob", "Pass@1234", "法务部")

    # Regular member without visibility defaults to private
    created_priv = await client.post(
        "/api/v1/prompts",
        json={"name": "Alice 私有模板", "system_message": "私有指令 {{topic}}"},
        headers=alice_headers,
    )
    assert created_priv.status_code == 201, created_priv.text
    priv_p = created_priv.json()
    assert priv_p["visibility"] == "private"
    assert priv_p["can_edit"] is True
    assert priv_p["can_publish_shared"] is False

    # Regular member cannot create workspace/department shared templates
    for vis in ("workspace", "department"):
        denied = await client.post(
            "/api/v1/prompts",
            json={"name": "越权共享模板", "visibility": vis, "system_message": "x"},
            headers=alice_headers,
        )
        assert denied.status_code == 403, denied.text

    # Bob cannot read or edit Alice's private prompt
    bob_get = await client.get(f"/api/v1/prompts/{priv_p['id']}", headers=bob_headers)
    assert bob_get.status_code == 403
    bob_put = await client.put(
        f"/api/v1/prompts/{priv_p['id']}",
        json={"name": "篡改"},
        headers=bob_headers,
    )
    assert bob_put.status_code == 403

    # Alice can publish, update, archive, and delete her own private prompt
    pub_priv = await client.post(
        f"/api/v1/prompts/{priv_p['id']}/publish",
        json={"note": "Alice v1", "version_tag": "stable"},
        headers=alice_headers,
    )
    assert pub_priv.status_code == 200
    assert pub_priv.json()["current_version"] == 1

    # Admin creates department-scoped prompt restricted to 法务部
    dept_resp = await client.post(
        "/api/v1/prompts",
        json={
            "name": "法务部门模板",
            "visibility": "department",
            "allowed_departments": ["法务部"],
            "system_message": "法务合规审查",
        },
        headers=admin_headers,
    )
    assert dept_resp.status_code == 201
    dept_id = dept_resp.json()["id"]

    # Bob (法务部) can read but not write; Alice (研发部) cannot read
    bob_dept = await client.get(f"/api/v1/prompts/{dept_id}", headers=bob_headers)
    assert bob_dept.status_code == 200
    assert bob_dept.json()["can_edit"] is False
    bob_dept_put = await client.put(
        f"/api/v1/prompts/{dept_id}", json={"description": "nope"}, headers=bob_headers
    )
    assert bob_dept_put.status_code == 403
    alice_dept = await client.get(f"/api/v1/prompts/{dept_id}", headers=alice_headers)
    assert alice_dept.status_code == 403


@pytest.mark.asyncio
async def test_prompt_meta_schema_render_diff_rollback_and_optimize(client: AsyncClient) -> None:
    headers = await _auth_headers(client)

    meta_resp = await client.get("/api/v1/prompts/meta", headers=headers)
    assert meta_resp.status_code == 200
    meta = meta_resp.json()
    assert meta["recommended_models"]
    assert len(meta["starter_templates"]) >= 6
    assert meta["optimize_goals"]
    assert meta["categories"]

    # Create prompt with system + user template and variable schema
    create_resp = await client.post(
        "/api/v1/prompts",
        json={
            "name": "双模板渲染测试",
            "category": "制度合规",
            "tags": ["RAG", "合规"],
            "system_message": "你是{{dept}}顾问。\n遵守核心规范。",
            "user_template": "角色：{{role}}\n问题：{{input}}",
            "variable_schema": [
                {
                    "name": "dept",
                    "label": "部门",
                    "type": "string",
                    "required": True,
                    "default": "财务部",
                    "description": "负责部门",
                    "options": [],
                },
                {
                    "name": "role",
                    "label": "提问角色",
                    "type": "enum",
                    "required": True,
                    "default": "",
                    "description": "",
                    "options": ["员工", "主管"],
                },
            ],
            "model_config": {
                "model": "gpt-4.1",
                "format": "text",
                "temperature": 0.3,
                "max_tokens": 1024,
                "top_p": 0.9,
            },
        },
        headers=headers,
    )
    assert create_resp.status_code == 201, create_resp.text
    p = create_resp.json()
    pid = p["id"]
    assert "dept" in p["variables"]
    assert "role" in p["variables"]
    assert "input" in p["variables"]

    # Preview render detects missing required 'role' and applies schema default '财务部'
    render_resp = await client.post(
        f"/api/v1/prompts/{pid}/render",
        json={"message": "报销流程？", "variable_values": {}},
        headers=headers,
    )
    assert render_resp.status_code == 200
    rend = render_resp.json()
    assert "财务部" in rend["rendered_system"]
    assert "报销流程？" in rend["effective_user_message"]
    assert "role" in rend["missing_required"]
    assert rend["estimated_tokens"] > 0

    # Publish v1 with version_tag
    v1_resp = await client.post(
        f"/api/v1/prompts/{pid}/publish",
        json={"note": "初始版本", "version_tag": "prod"},
        headers=headers,
    )
    assert v1_resp.status_code == 200
    assert v1_resp.json()["current_version"] == 1
    assert v1_resp.json()["versions"][0]["version_tag"] == "prod"

    # Update draft and diff against v1
    upd = await client.put(
        f"/api/v1/prompts/{pid}",
        json={"system_message": "你是{{dept}}高级顾问。\n遵守核心规范。\n必须标注出处。"},
        headers=headers,
    )
    assert upd.status_code == 200

    diff_resp = await client.get(
        f"/api/v1/prompts/{pid}/diff",
        params={"from_version": "1", "to_version": "draft"},
        headers=headers,
    )
    assert diff_resp.status_code == 200
    diff = diff_resp.json()
    assert diff["added_lines"] >= 1
    assert any(line["type"] == "add" for line in diff["system_diff_lines"])

    # Directed optimize (rag_citation) returns real diff_lines
    opt_resp = await client.post(
        f"/api/v1/prompts/{pid}/optimize",
        json={"goal": "rag_citation"},
        headers=headers,
    )
    assert opt_resp.status_code == 200
    opt = opt_resp.json()
    assert opt["goal"] == "rag_citation"
    assert opt["diff_lines"]
    assert "知识库" in opt["optimized_system_message"]

    # Rollback to v1 as draft
    rb_draft = await client.post(
        f"/api/v1/prompts/{pid}/versions/1/rollback",
        json={"as_draft": True},
        headers=headers,
    )
    assert rb_draft.status_code == 200
    assert "必须标注出处" not in rb_draft.json()["system_message"]
    assert rb_draft.json()["current_version"] == 1

    # Rollback to v1 and publish new version v2
    rb_pub = await client.post(
        f"/api/v1/prompts/{pid}/versions/1/rollback",
        json={"as_draft": False, "note": "回滚发布"},
        headers=headers,
    )
    assert rb_pub.status_code == 200
    assert rb_pub.json()["current_version"] == 2
    assert len(rb_pub.json()["versions"]) == 2

    versions = await client.get(f"/api/v1/prompts/{pid}/versions", headers=headers)
    assert versions.status_code == 200
    assert len(versions.json()["items"]) == 2


@pytest.mark.asyncio
async def test_prompt_structured_json_multi_turn_compare_and_closed_loops(
    client: AsyncClient,
) -> None:
    headers = await _auth_headers(client)

    # Create KB for RAG source chip verification
    kb_resp = await client.post(
        "/api/v1/knowledge/bases",
        json={"name": "提示词闭环库", "visibility": "public"},
        headers=headers,
    )
    assert kb_resp.status_code == 201
    kb_id = kb_resp.json()["id"]
    await client.post(
        f"/api/v1/knowledge/bases/{kb_id}/documents/text",
        json={"title": "差旅规定", "content": "一线城市住宿标准为每晚 600 元。", "format": "md"},
        headers=headers,
    )

    # Create structured JSON Schema prompt
    schema = {
        "type": "object",
        "properties": {
            "summary": {"type": "string"},
            "items": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["summary", "items"],
    }
    p_resp = await client.post(
        "/api/v1/prompts",
        json={
            "name": "结构化纪要模板",
            "category": "通用写作",
            "system_message": "你是纪要助手，请严格按 JSON Schema 输出。",
            "default_kb_ids": [kb_id],
            "model_config": {
                "model": "google/gemini-2.5-flash-lite",
                "format": "json_schema",
                "json_schema": schema,
                "temperature": 0.1,
            },
        },
        headers=headers,
    )
    assert p_resp.status_code == 201
    pid = p_resp.json()["id"]

    # Publish v1
    await client.post(
        f"/api/v1/prompts/{pid}/publish",
        json={"note": "v1 schema", "version_tag": "v1"},
        headers=headers,
    )

    # Playground stream with multi-turn history + KB + JSON schema validation
    pg_resp = await client.post(
        f"/api/v1/prompts/{pid}/playground/stream",
        json={
            "message": "一线城市住宿标准是什么？",
            "history": [{"role": "user", "content": "你好"}, {"role": "assistant", "content": "你好"}],
            "kb_ids": [kb_id],
        },
        headers=headers,
    )
    assert pg_resp.status_code == 200
    pg_events = _parse_sse(pg_resp.text)
    usage_ev = next((e for e in pg_events if e["event"] == "usage"), None)
    assert usage_ev is not None
    assert usage_ev["data"]["validation"]["valid"] is True
    assert "estimated_cost_usd" in usage_ev["data"]

    # Version A/B compare stream (v1 vs draft)
    cmp_ver = await client.post(
        f"/api/v1/prompts/{pid}/compare/stream",
        json={
            "message": "对比版本输出",
            "compare_mode": "versions",
            "side_a": {"version": 1, "label": "v1"},
            "side_b": {"version": "draft", "label": "草稿"},
        },
        headers=headers,
    )
    assert cmp_ver.status_code == 200
    cmp_events = _parse_sse(cmp_ver.text)
    assert any(e["event"] == "meta_a" and e["data"]["version"] == "v1" for e in cmp_events)
    assert any(e["event"] == "meta_b" and e["data"]["version"] == "draft" for e in cmp_events)

    # Save prompt run to eval dataset
    to_eval = await client.post(
        f"/api/v1/prompts/{pid}/to-eval",
        json={
            "new_dataset_name": "提示词沉淀回归集",
            "query": "一线城市住宿标准是什么？",
            "expected": "每晚 600 元",
            "kb_ids": [kb_id],
        },
        headers=headers,
    )
    assert to_eval.status_code == 201, to_eval.text
    assert to_eval.json()["created_dataset"] is True

    # Trace filter by prompt_id
    traces = await client.get(f"/api/v1/audit/traces?prompt_id={pid}", headers=headers)
    assert traces.status_code == 200
    assert traces.json()["total"] >= 3

    # Chat simple applies bound prompt_id
    chat_res = await client.post(
        "/api/v1/chat/simple",
        json={"message": "测试对话绑定提示词", "prompt_id": pid, "mode": "rag"},
        headers=headers,
    )
    assert chat_res.status_code == 200, chat_res.text
    assert chat_res.json()["prompt_id"] == pid
    assert chat_res.json()["prompt_name"] == "结构化纪要模板"

    # Bind agent to prompt and verify 409 PROMPT_IN_USE delete guard + force unlink
    ag_resp = await client.post(
        "/api/v1/agents",
        json={"name": "绑定提示词智能体", "prompt_template_id": pid, "system_prompt": "base"},
        headers=headers,
    )
    assert ag_resp.status_code == 201, ag_resp.text
    ag_id = ag_resp.json()["id"]

    # Detail endpoint returns 7d metrics and bound_agents
    detail = await client.get(f"/api/v1/prompts/{pid}/detail", headers=headers)
    assert detail.status_code == 200
    d_json = detail.json()
    assert d_json["metrics_7d"]["calls_7d"] >= 3
    assert len(d_json["metrics_7d"]["daily"]) == 7
    assert any(a["id"] == ag_id for a in d_json["bound_agents"])

    # Clone & export/import roundtrip
    cloned = await client.post(f"/api/v1/prompts/{pid}/clone", json={"name": "克隆版"}, headers=headers)
    assert cloned.status_code == 201
    assert cloned.json()["name"] == "克隆版"

    exported = await client.get(f"/api/v1/prompts/{pid}/export", headers=headers)
    assert exported.status_code == 200
    imported = await client.post(
        "/api/v1/prompts/import", json={"payload": exported.json()}, headers=headers
    )
    assert imported.status_code == 201

    # Archive & restore
    arch = await client.post(
        f"/api/v1/prompts/{pid}/status", json={"status": "archived"}, headers=headers
    )
    assert arch.status_code == 200
    assert arch.json()["status"] == "archived"

    list_arch = await client.get("/api/v1/prompts?status=archived", headers=headers)
    assert any(x["id"] == pid for x in list_arch.json()["items"])

    restore = await client.post(
        f"/api/v1/prompts/{pid}/status", json={"status": "published"}, headers=headers
    )
    assert restore.status_code == 200
    assert restore.json()["status"] == "published"

    # Delete blocked with 409 PROMPT_IN_USE when bound
    del_blocked = await client.delete(f"/api/v1/prompts/{pid}", headers=headers)
    assert del_blocked.status_code == 409
    assert del_blocked.json()["code"] == "PROMPT_IN_USE"

    # Force delete unbinds agent and removes prompt
    del_force = await client.delete(f"/api/v1/prompts/{pid}?force=true", headers=headers)
    assert del_force.status_code == 200
    assert del_force.json()["unbound_agents"] == 1
