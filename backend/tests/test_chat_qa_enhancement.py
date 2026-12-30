"""Tests for chat QA enhancement (0015): meta, runtime_config, variants, forks, feedback, to-eval, context, memories, summary, export, artifact diff & ai-edit, stop & HITL persistence."""

from __future__ import annotations

import json
from typing import Any

import pytest
from httpx import AsyncClient

from tests.conftest import login_as


def _parse_sse_events(body: str) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for line in body.splitlines():
        if line.startswith("data: "):
            events.append(json.loads(line[6:]))
    return events


async def _auth_headers(client: AsyncClient, username: str = "admin", password: str = "Admin@123") -> dict[str, str]:
    tok = await login_as(client, username=username, password=password)
    return {"Authorization": f"Bearer {tok['access_token']}"}


@pytest.mark.asyncio
async def test_chat_meta_and_runtime_config_lifecycle(client: AsyncClient):
    headers = await _auth_headers(client)

    meta_resp = await client.get("/api/v1/chat/meta", headers=headers)
    assert meta_resp.status_code == 200, meta_resp.text
    meta = meta_resp.json()
    assert "default_model" in meta
    assert isinstance(meta["recommended_models"], list)
    assert len(meta["feedback_reasons"]) >= 4
    assert len(meta["canvas_ai_actions"]) >= 5

    # Create conversation with runtime_config
    c_resp = await client.post(
        "/api/v1/chat/conversations",
        headers=headers,
        json={
            "title": "参数覆盖会话",
            "mode": "agent",
            "runtime_config": {"model": "gpt-4.1-mini", "temperature": 0.3, "enable_memory": False},
            "create_artifact": True,
        },
    )
    assert c_resp.status_code == 201, c_resp.text
    conv = c_resp.json()
    conv_id = conv["conversation_id"]
    assert conv["runtime_config"]["model"] == "gpt-4.1-mini"
    assert conv["runtime_config"]["enable_memory"] is False

    # Patch runtime_config merges partial updates and clears null keys
    p_resp = await client.patch(
        f"/api/v1/chat/conversations/{conv_id}",
        headers=headers,
        json={"runtime_config": {"temperature": None, "enable_web_search": False, "strict_citation": True}},
    )
    assert p_resp.status_code == 200, p_resp.text
    rc = p_resp.json()["runtime_config"]
    assert "temperature" not in rc
    assert rc["model"] == "gpt-4.1-mini"
    assert rc["enable_web_search"] is False
    assert rc["strict_citation"] is True


@pytest.mark.asyncio
async def test_chat_stream_regenerate_variants_and_switch(client: AsyncClient):
    headers = await _auth_headers(client)

    stream_resp = await client.post(
        "/api/v1/chat/stream",
        headers=headers,
        json={"message": "请介绍一下企业差旅标准", "mode": "rag"},
    )
    assert stream_resp.status_code == 200, stream_resp.text
    evs = _parse_sse_events(stream_resp.text)
    meta_ev = next(e for e in evs if e["event"] == "meta")
    conv_id = meta_ev["data"]["conversation_id"]
    saved_ev = next(e for e in evs if e["event"] == "saved_msg_ids")
    assert saved_ev["data"]["assistant_msg_id"] is not None
    assert saved_ev["data"]["trace_id"] is not None
    assistant_id = saved_ev["data"]["assistant_msg_id"]

    # Followups event emitted in offline mode too
    assert any(e["event"] == "followups" and len(e["data"]) >= 1 for e in evs)

    # Regenerate in agent mode creates variant 1 (index 1) and archives variant 0
    regen_resp = await client.post(
        "/api/v1/chat/stream",
        headers=headers,
        json={
            "conversation_id": conv_id,
            "mode": "agent",
            "regenerate_message_id": assistant_id,
        },
    )
    assert regen_resp.status_code == 200, regen_resp.text
    r_evs = _parse_sse_events(regen_resp.text)
    r_saved = next(e for e in r_evs if e["event"] == "saved_msg_ids")
    assert r_saved["data"]["assistant_msg_id"] == assistant_id
    assert r_saved["data"]["variants_count"] == 2
    assert r_saved["data"]["active_variant_index"] == 1

    # Switch back to variant 0
    sw_resp = await client.post(
        f"/api/v1/chat/conversations/{conv_id}/messages/{assistant_id}/switch-variant",
        headers=headers,
        json={"variant_index": 0},
    )
    assert sw_resp.status_code == 200, sw_resp.text
    sw_msg = sw_resp.json()
    assert sw_msg["active_variant_index"] == 0
    assert len(sw_msg["variants"]) == 2
    assert sw_msg["content"] == sw_msg["variants"][0]["content"]

    # Checkpoint epoch bumped during regeneration
    detail = (await client.get(f"/api/v1/chat/conversations/{conv_id}", headers=headers)).json()
    assert detail["checkpoint_epoch"] >= 1
    assert len(detail["messages"]) == 2  # still 1 user + 1 assistant


@pytest.mark.asyncio
async def test_fork_feedback_to_eval_context_summary_and_export(client: AsyncClient):
    headers = await _auth_headers(client)

    s_resp = await client.post(
        "/api/v1/chat/stream",
        headers=headers,
        json={"message": "请总结研发发布流程", "mode": "agent"},
    )
    evs = _parse_sse_events(s_resp.text)
    conv_id = next(e for e in evs if e["event"] == "meta")["data"]["conversation_id"]
    assistant_id = next(e for e in evs if e["event"] == "saved_msg_ids")["data"]["assistant_msg_id"]

    # Feedback down with reasons
    fb_resp = await client.put(
        f"/api/v1/chat/messages/{assistant_id}/feedback",
        headers=headers,
        json={"rating": "down", "reasons": ["回答不完整"], "comment": "缺少回滚步骤"},
    )
    assert fb_resp.status_code == 200, fb_resp.text
    assert fb_resp.json()["feedback"]["rating"] == "down"

    # Save to new eval dataset
    eval_resp = await client.post(
        f"/api/v1/chat/messages/{assistant_id}/to-eval",
        headers=headers,
        json={"new_dataset_name": "问答差评回归集"},
    )
    assert eval_resp.status_code == 200, eval_resp.text
    ev_data = eval_resp.json()
    assert ev_data["created_dataset"] is True
    assert ev_data["case_count"] == 1

    # Refresh summary (offline rule fallback)
    sum_resp = await client.post(
        f"/api/v1/chat/conversations/{conv_id}/summary/refresh",
        headers=headers,
    )
    assert sum_resp.status_code == 200, sum_resp.text
    assert "研发发布流程" in sum_resp.json()["summary"]

    # Context inspector
    ctx_resp = await client.get(f"/api/v1/chat/conversations/{conv_id}/context", headers=headers)
    assert ctx_resp.status_code == 200, ctx_resp.text
    ctx = ctx_resp.json()
    assert ctx["stats"]["message_count"] == 2
    assert ctx["summary"] is not None

    # Fork conversation
    fork_resp = await client.post(
        f"/api/v1/chat/conversations/{conv_id}/fork",
        headers=headers,
        json={"up_to_message_id": assistant_id, "title": "发布流程分支"},
    )
    assert fork_resp.status_code == 201, fork_resp.text
    fork_conv = fork_resp.json()
    assert fork_conv["forked_from_conversation_id"] == conv_id
    assert fork_conv["message_count"] == 2

    # Export Markdown & JSON
    md_resp = await client.get(
        f"/api/v1/chat/conversations/{conv_id}/export?fmt=md", headers=headers
    )
    assert md_resp.status_code == 200
    assert "请总结研发发布流程" in md_resp.text

    json_resp = await client.get(
        f"/api/v1/chat/conversations/{conv_id}/export?fmt=json", headers=headers
    )
    assert json_resp.status_code == 200
    exported = json_resp.json()
    assert len(exported["messages"]) == 2

    # Delete / clear messages bumps checkpoint_epoch
    before_epoch = (await client.get(f"/api/v1/chat/conversations/{conv_id}", headers=headers)).json()["checkpoint_epoch"]
    clr = await client.delete(f"/api/v1/chat/conversations/{conv_id}/messages", headers=headers)
    assert clr.status_code == 200
    after_epoch = (await client.get(f"/api/v1/chat/conversations/{conv_id}", headers=headers)).json()["checkpoint_epoch"]
    assert after_epoch == before_epoch + 1


@pytest.mark.asyncio
async def test_personal_memories_crud_and_isolation(client: AsyncClient):
    admin_headers = await _auth_headers(client)

    # Create a second user
    u_resp = await client.post(
        "/api/v1/users",
        headers=admin_headers,
        json={"username": "bob", "password": "BobPassword@123", "display_name": "Bob", "role": "employee"},
    )
    assert u_resp.status_code in (200, 201), u_resp.text
    bob_headers = await _auth_headers(client, username="bob", password="BobPassword@123")

    # Admin creates memory
    m_resp = await client.post(
        "/api/v1/chat/memories",
        headers=admin_headers,
        json={"content": "偏好简洁表格输出"},
    )
    assert m_resp.status_code == 201, m_resp.text
    fact_id = m_resp.json()["id"]

    # Bob cannot see or delete admin's memory
    bob_list = await client.get("/api/v1/chat/memories", headers=bob_headers)
    assert bob_list.status_code == 200
    assert bob_list.json()["total"] == 0

    bob_del = await client.delete(f"/api/v1/chat/memories/{fact_id}", headers=bob_headers)
    assert bob_del.status_code == 404

    # Admin updates & deletes own memory
    upd = await client.put(
        f"/api/v1/chat/memories/{fact_id}",
        headers=admin_headers,
        json={"content": "偏好 Markdown 要点列表"},
    )
    assert upd.status_code == 200
    assert upd.json()["content"] == "偏好 Markdown 要点列表"

    d_resp = await client.delete(f"/api/v1/chat/memories/{fact_id}", headers=admin_headers)
    assert d_resp.status_code == 200
    final_list = await client.get("/api/v1/chat/memories", headers=admin_headers)
    assert final_list.json()["total"] == 0


@pytest.mark.asyncio
async def test_artifact_diff_and_offline_ai_edit(client: AsyncClient):
    headers = await _auth_headers(client)

    a_resp = await client.post(
        "/api/v1/artifacts",
        headers=headers,
        json={
            "title": "项目方案",
            "content_html": "<h2>背景</h2><p>咱们推进项目落地！</p><ul><li>梳理需求</li><li>上线验收</li></ul>",
            "label": "v1 · 初稿",
        },
    )
    assert a_resp.status_code == 201, a_resp.text
    art_id = a_resp.json()["id"]

    # Update draft
    await client.put(
        f"/api/v1/artifacts/{art_id}",
        headers=headers,
        json={
            "content_html": "<h2>背景</h2><p>咱们推进项目落地！</p><ul><li>梳理需求</li><li>补充压测</li><li>上线验收</li></ul>"
        },
    )

    # Diff v1 vs draft
    diff_resp = await client.get(
        f"/api/v1/artifacts/{art_id}/diff?from_version=1&to_version=draft",
        headers=headers,
    )
    assert diff_resp.status_code == 200, diff_resp.text
    diff = diff_resp.json()
    assert diff["added_lines"] >= 1
    assert any(line["type"] == "add" and "补充压测" in line["text"] for line in diff["diff_lines"])

    # AI edit (offline rule fallback) - summarize_table
    ai_resp = await client.post(
        f"/api/v1/artifacts/{art_id}/ai-edit",
        headers=headers,
        json={"action": "summarize_table"},
    )
    assert ai_resp.status_code == 200, ai_resp.text
    edited = ai_resp.json()
    assert "行动项汇总" in edited["revised_markdown"]
    assert "| 序号 |" in edited["revised_markdown"]
    assert "<table>" in edited["revised_html"]
    assert edited["added_lines"] > 0


@pytest.mark.asyncio
async def test_persisted_waiting_approval_and_resume_with_reason(client: AsyncClient, monkeypatch):
    headers = await _auth_headers(client)

    async def fake_stream_agent_turn(*_args, **kwargs):
        sink = kwargs.get("partial_sink")
        pending = {
            "interrupt_id": "intr-1",
            "thread_id": kwargs.get("thread_id", ""),
            "type": "tool_approval",
            "tools": [{"id": "tc-1", "name": "send_email", "args": {"to": "ceo@example.com"}}],
        }
        if sink is not None:
            sink["interrupted"] = True
            sink["pending_approval"] = pending
        yield ("approval_required", pending)
        yield (
            "_summary",
            {
                "answer": "",
                "reasoning": "",
                "sources": [],
                "steps": [],
                "interrupted": True,
                "pending_approval": pending,
                "usage": {"total_tokens": 15},
            },
        )

    async def fake_resume_agent_turn(*_args, **kwargs):
        assert kwargs.get("approved") is False
        assert kwargs.get("reason") == "收件人范围需核实"
        yield ("token", "已根据拒绝理由中止发送。")
        yield (
            "_summary",
            {
                "answer": "已根据拒绝理由中止发送。",
                "reasoning": "",
                "sources": [],
                "steps": [],
                "interrupted": False,
                "pending_approval": None,
                "usage": {"total_tokens": 20},
            },
        )

    from app.api.v1 import chat as chat_module

    monkeypatch.setattr(chat_module.agent_graph, "stream_agent_turn", fake_stream_agent_turn)
    monkeypatch.setattr(chat_module.agent_graph, "resume_agent_turn", fake_resume_agent_turn)
    # Enable fake live LLM so stream_agent_turn is invoked
    await client.put(
        "/api/v1/agent/config",
        headers=headers,
        json={"config": {"llm_provider": "ollama", "llm_model": "qwen2.5:7b"}},
    )

    s_resp = await client.post(
        "/api/v1/chat/stream",
        headers=headers,
        json={"message": "给 CEO 发邮件", "mode": "agent"},
    )
    assert s_resp.status_code == 200
    evs = _parse_sse_events(s_resp.text)
    conv_id = next(e for e in evs if e["event"] == "meta")["data"]["conversation_id"]
    assistant_id = next(e for e in evs if e["event"] == "saved_msg_ids")["data"]["assistant_msg_id"]
    assert assistant_id is not None

    # Persisted waiting_approval survives page reload
    hist = (await client.get(f"/api/v1/chat/conversations/{conv_id}", headers=headers)).json()
    amsg = next(m for m in hist["messages"] if m["id"] == assistant_id)
    assert amsg["status"] == "waiting_approval"
    assert amsg["pending_approval"]["tools"][0]["name"] == "send_email"

    # Resume with reject reason updates message in-place
    r_resp = await client.post(
        f"/api/v1/chat/conversations/{conv_id}/resume",
        headers=headers,
        json={"approved": False, "reason": "收件人范围需核实", "message_id": assistant_id},
    )
    assert r_resp.status_code == 200
    hist2 = (await client.get(f"/api/v1/chat/conversations/{conv_id}", headers=headers)).json()
    amsg2 = next(m for m in hist2["messages"] if m["id"] == assistant_id)
    assert amsg2["status"] == "done"
    assert amsg2["pending_approval"] is None
    assert amsg2["hitl"]["status"] == "rejected"
    assert amsg2["hitl"]["reason"] == "收件人范围需核实"
    assert "中止发送" in amsg2["content"]


@pytest.mark.asyncio
async def test_api_key_model_allowlist_blocks_disallowed_runtime_override(client: AsyncClient):
    headers = await _auth_headers(client)
    k_resp = await client.post(
        "/api/v1/api-keys",
        headers=headers,
        json={
            "name": "受限密钥",
            "scopes": ["chat:stream", "chat:read", "chat:write"],
            "allowed_models": ["gpt-4.1-mini"],
        },
    )
    assert k_resp.status_code in (200, 201), k_resp.text
    raw_key = k_resp.json()["raw_key"]
    key_headers = {"Authorization": f"Bearer {raw_key}"}

    resp = await client.post(
        "/api/v1/chat/simple",
        headers=key_headers,
        json={
            "message": "你好",
            "mode": "rag",
            "runtime_overrides": {"model": "gpt-4o-forbidden"},
        },
    )
    assert resp.status_code == 403, resp.text
