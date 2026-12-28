"""Comprehensive tests for Phase 2 platform v2.5 endpoints and services."""

from __future__ import annotations

import pytest
from httpx import AsyncClient

from tests.conftest import login_as


async def _auth_headers(client: AsyncClient) -> dict[str, str]:
    tok = await login_as(client)
    return {"Authorization": f"Bearer {tok['access_token']}"}


@pytest.mark.asyncio
async def test_folders_and_assign_conversation(client: AsyncClient) -> None:
    headers = await _auth_headers(client)

    # Create folder
    f_resp = await client.post("/api/v1/folders", json={"name": "产品与评审"}, headers=headers)
    assert f_resp.status_code == 201, f_resp.text
    folder_id = f_resp.json()["id"]

    list_resp = await client.get("/api/v1/folders", headers=headers)
    assert list_resp.status_code == 200
    assert any(f["id"] == folder_id for f in list_resp.json()["items"])

    # Update folder
    upd = await client.put(
        f"/api/v1/folders/{folder_id}", json={"name": "研发与架构"}, headers=headers
    )
    assert upd.status_code == 200
    assert upd.json()["name"] == "研发与架构"

    # Seed conversation via simple chat (offline fallback or db insert)
    from app.core.database import AsyncSessionLocal
    from app.models.chat import Conversation

    me = (await client.get("/api/v1/auth/me", headers=headers)).json()
    async with AsyncSessionLocal() as db:
        db.add(Conversation(id="conv-folder-test", user_id=me["id"], title="测试归档对话"))
        await db.commit()

    move = await client.put(
        "/api/v1/chat/conversations/conv-folder-test/folder",
        json={"folder_id": folder_id},
        headers=headers,
    )
    assert move.status_code == 200
    assert move.json()["folder_id"] == folder_id

    convs = (await client.get("/api/v1/chat/conversations", headers=headers)).json()["conversations"]
    matched = [c for c in convs if c["conversation_id"] == "conv-folder-test"]
    assert matched and matched[0]["folder_id"] == folder_id

    # Delete folder resets conversation folder_id to null (or deletes cleanly)
    del_resp = await client.delete(f"/api/v1/folders/{folder_id}", headers=headers)
    assert del_resp.status_code == 200


@pytest.mark.asyncio
async def test_artifacts_versioning_export_and_save_to_kb(client: AsyncClient) -> None:
    headers = await _auth_headers(client)

    # Create KB first
    kb_resp = await client.post(
        "/api/v1/knowledge/bases",
        json={"name": "归档画布库", "visibility": "public"},
        headers=headers,
    )
    assert kb_resp.status_code == 201
    kb_id = kb_resp.json()["id"]

    # Create artifact
    create_resp = await client.post(
        "/api/v1/artifacts",
        json={
            "title": "Project Atlas 跟进邮件",
            "content_html": "<h1>启动会纪要</h1><p>核心目标：TTFT 降低 35%</p>",
            "label": "v1 · 初稿",
        },
        headers=headers,
    )
    assert create_resp.status_code == 201, create_resp.text
    art = create_resp.json()
    art_id = art["id"]
    assert art["active_version"] == 1
    assert "启动会纪要" in art["content_markdown"]

    # Save version 2
    v2 = await client.post(
        f"/api/v1/artifacts/{art_id}/versions",
        json={
            "label": "v2 · 精简行动项",
            "content_html": "<h1>启动会纪要</h1><ul><li>确定前端技术栈</li></ul>",
        },
        headers=headers,
    )
    assert v2.status_code == 201
    assert v2.json()["active_version"] == 2
    assert len(v2.json()["versions"]) == 2

    # Restore version 1
    rest = await client.post(f"/api/v1/artifacts/{art_id}/versions/1/restore", headers=headers)
    assert rest.status_code == 200
    assert rest.json()["active_version"] == 1
    assert "TTFT" in rest.json()["content_markdown"]

    # Export Markdown & DOCX
    md_exp = await client.post(f"/api/v1/artifacts/{art_id}/export?fmt=md", headers=headers)
    assert md_exp.status_code == 200
    assert "启动会纪要" in md_exp.text

    docx_exp = await client.post(f"/api/v1/artifacts/{art_id}/export?fmt=docx", headers=headers)
    assert docx_exp.status_code == 200
    assert docx_exp.content[:2] == b"PK"

    # Save to KB triggers ingestion + BackgroundJob record
    save_kb = await client.post(
        f"/api/v1/artifacts/{art_id}/save-to-kb",
        json={"kb_id": kb_id},
        headers=headers,
    )
    assert save_kb.status_code == 200, save_kb.text
    assert save_kb.json()["status"] == "ready"

    jobs = (await client.get("/api/v1/jobs", headers=headers)).json()["items"]
    assert any(j["job_type"] == "doc_ingest" and j["status"] == "completed" for j in jobs)


@pytest.mark.asyncio
async def test_prompts_crud_generate_optimize_and_streams(client: AsyncClient) -> None:
    headers = await _auth_headers(client)

    # Create prompt with {{variable}} auto extraction
    created = await client.post(
        "/api/v1/prompts",
        json={
            "name": "体验评审模板",
            "category": "产品",
            "system_message": "请评审 {{product_type}} 的 {{page_goal}}",
            "model_config": {"model": "gpt-4.1", "temperature": 0.5},
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    p = created.json()
    pid = p["id"]
    assert "product_type" in p["variables"]
    assert "page_goal" in p["variables"]
    assert p["model_config"]["temperature"] == 0.5

    # Publish version
    pub = await client.post(
        f"/api/v1/prompts/{pid}/publish", json={"note": "首次发布"}, headers=headers
    )
    assert pub.status_code == 200
    assert pub.json()["status"] == "published"
    assert pub.json()["current_version"] == 1
    assert len(pub.json()["versions"]) == 1

    # AI Generate (offline deterministic fallback)
    gen = await client.post(
        "/api/v1/prompts/generate",
        json={"idea": "创建一个严谨的企业合规问答助手"},
        headers=headers,
    )
    assert gen.status_code == 201
    assert gen.json()["variables"]

    # Optimize prompt
    opt = await client.post(f"/api/v1/prompts/{pid}/optimize", headers=headers)
    assert opt.status_code == 200
    assert opt.json()["suggestions"]
    assert "严禁编造" in opt.json()["optimized_system_message"]

    # Playground SSE stream
    pg_resp = await client.post(
        f"/api/v1/prompts/{pid}/playground/stream",
        json={
            "message": "请评审工作台首页",
            "variable_values": {"product_type": "AI 知识库", "page_goal": "提升首问率"},
        },
        headers=headers,
    )
    assert pg_resp.status_code == 200
    assert '"event": "token"' in pg_resp.text
    assert '"event": "done"' in pg_resp.text

    # Compare SSE stream
    cmp_resp = await client.post(
        f"/api/v1/prompts/{pid}/compare/stream",
        json={
            "message": "对比模型输出",
            "model_a": "gpt-4.1",
            "model_b": "claude-sonnet-4.5",
        },
        headers=headers,
    )
    assert cmp_resp.status_code == 200
    assert '"event": "token_a"' in cmp_resp.text
    assert '"event": "token_b"' in cmp_resp.text
    assert '"event": "done"' in cmp_resp.text

    # Verify Usage Stats and Traces recorded both playground and compare calls
    stats = await client.get("/api/v1/audit/usage/stats?days=14", headers=headers)
    assert stats.status_code == 200
    s_json = stats.json()
    assert s_json["total_requests"] >= 3
    assert len(s_json["daily"]) == 14
    assert s_json["by_model"]

    traces = await client.get("/api/v1/audit/traces", headers=headers)
    assert traces.status_code == 200
    assert traces.json()["total"] >= 3


@pytest.mark.asyncio
async def test_api_keys_auth_and_revocation(client: AsyncClient) -> None:
    headers = await _auth_headers(client)

    issued = await client.post(
        "/api/v1/api-keys",
        json={"name": "CI 集成测试密钥", "scopes": ["chat:stream", "knowledge:read"]},
        headers=headers,
    )
    assert issued.status_code == 201, issued.text
    raw_key = issued.json()["raw_key"]
    key_id = issued.json()["id"]
    assert raw_key.startswith("sk-ent-")

    # Authenticate protected endpoint using the API key
    key_headers = {"Authorization": f"Bearer {raw_key}"}
    me_resp = await client.get("/api/v1/auth/me", headers=key_headers)
    # /auth/me uses get_current_user, so API key should succeed
    assert me_resp.status_code == 200
    assert me_resp.json()["username"] == "admin"

    # List should NOT leak raw_key
    listed = (await client.get("/api/v1/api-keys", headers=headers)).json()["items"]
    entry = next(k for k in listed if k["id"] == key_id)
    assert "raw_key" not in entry
    assert entry["last_used_at"] is not None

    # Revoke key -> subsequent requests MUST return 401
    rev = await client.post(f"/api/v1/api-keys/{key_id}/revoke", headers=headers)
    assert rev.status_code == 200
    assert rev.json()["status"] == "revoked"

    blocked = await client.get("/api/v1/auth/me", headers=key_headers)
    assert blocked.status_code == 401


@pytest.mark.asyncio
async def test_agents_evals_and_jobs_retry(client: AsyncClient) -> None:
    headers = await _auth_headers(client)

    # Default agent auto-seeded
    agents = (await client.get("/api/v1/agents", headers=headers)).json()["items"]
    assert len(agents) >= 1

    created_agent = await client.post(
        "/api/v1/agents",
        json={"name": "排障专员", "model": "claude-sonnet-4.5", "top_k": 8},
        headers=headers,
    )
    assert created_agent.status_code == 201
    agent_id = created_agent.json()["id"]

    upd_agent = await client.put(
        f"/api/v1/agents/{agent_id}", json={"temperature": 0.2}, headers=headers
    )
    assert upd_agent.status_code == 200
    assert upd_agent.json()["temperature"] == 0.2

    await client.put(
        "/api/v1/agent/config",
        json={"config": {"llm_model": "google/gemini-2.5-flash-lite"}},
        headers=headers,
    )
    auto_agent = await client.post(
        "/api/v1/agents",
        json={"name": "自动继承模型专员"},
        headers=headers,
    )
    assert auto_agent.status_code == 201
    assert auto_agent.json()["model"] == "google/gemini-2.5-flash-lite"
    await client.post("/api/v1/agent/config/reset", json={}, headers=headers)

    # Eval dataset & run
    ds = await client.post(
        "/api/v1/evals/datasets",
        json={
            "name": "制度测试集",
            "description": "测试差旅和审批",
            "cases": [{"category": "住宿", "input": "杭州住宿上限？", "expected": "750 元/晚"}],
        },
        headers=headers,
    )
    assert ds.status_code == 201
    ds_id = ds.json()["id"]

    run = await client.post(
        "/api/v1/evals/runs",
        json={
            "name": "回归对比 v1 vs v2",
            "dataset_id": ds_id,
            "baseline_label": "v1",
            "candidate_label": "v2",
        },
        headers=headers,
    )
    assert run.status_code == 201, run.text
    r_data = run.json()
    assert r_data["status"] == "completed"
    assert len(r_data["metrics"]) == 5
    assert len(r_data["cases"]) == 1

    # Background job recorded & retryable
    jobs = (await client.get("/api/v1/jobs", headers=headers)).json()["items"]
    eval_job = next(j for j in jobs if j["job_type"] == "eval_run")
    retried = await client.post(f"/api/v1/jobs/{eval_job['id']}/retry", headers=headers)
    assert retried.status_code == 200
    assert retried.json()["status"] == "completed"


@pytest.mark.asyncio
async def test_workspaces_hitl_and_parity(client: AsyncClient) -> None:
    headers = await _auth_headers(client)

    # 1. Single default workspace, active selection, and security settings update
    ws_resp = await client.get("/api/v1/workspaces", headers=headers)
    assert ws_resp.status_code == 200, ws_resp.text
    ws_data = ws_resp.json()
    assert ws_data["active_workspace_id"] == "ws-default"
    assert len(ws_data["items"]) == 1
    assert ws_data["items"][0]["name"] == "默认企业空间"

    switch_resp = await client.post(
        "/api/v1/workspaces/active", json={"workspace_id": "ws-default"}, headers=headers
    )
    assert switch_resp.status_code == 200
    assert switch_resp.json()["active_workspace_id"] == "ws-default"

    upd_ws = await client.put(
        "/api/v1/workspaces/ws-default/settings",
        json={"monthly_token_quota": 50_000_000, "sso_conflict_enabled": False},
        headers=headers,
    )
    assert upd_ws.status_code == 200
    assert upd_ws.json()["monthly_token_quota"] == 50_000_000
    assert upd_ws.json()["sso_conflict_enabled"] is False

    await client.put(
        "/api/v1/workspaces/ws-default/settings",
        json={"monthly_token_quota": 68_000_000, "sso_conflict_enabled": True},
        headers=headers,
    )

    # 2. Upload real document into a KB and verify retrieve-test aliases
    kb_resp = await client.post(
        "/api/v1/knowledge/bases",
        json={"name": "差旅制度库", "visibility": "public"},
        headers=headers,
    )
    assert kb_resp.status_code == 201, kb_resp.text
    kb_id = kb_resp.json()["id"]

    upload_resp = await client.post(
        f"/api/v1/knowledge/bases/{kb_id}/documents/upload",
        files={"file": ("travel_policy.txt", "一线城市出差住宿上限为 750 元每晚。".encode(), "text/plain")},
        headers=headers,
    )
    assert upload_resp.status_code == 202, upload_resp.text

    ret = await client.post(
        "/api/v1/knowledge/retrieve-test",
        json={"query": "一线城市住宿上限", "kb_ids": [kb_id], "mode": "keyword", "top_k": 5},
        headers=headers,
    )
    assert ret.status_code == 200, ret.text
    hits = ret.json()
    assert isinstance(hits, list) and len(hits) >= 1
    assert "vector_score" in hits[0] and "bm25_score" in hits[0]

    # 3. Create conversation with blank artifact & verify keyword-grounded SSE stream fallback
    created_conv = await client.post(
        "/api/v1/chat/conversations",
        json={"title": "测试新建画布会话", "create_artifact": True},
        headers=headers,
    )
    assert created_conv.status_code == 201
    new_cid = created_conv.json()["conversation_id"]

    art_resp = await client.get(f"/api/v1/artifacts?conversation_id={new_cid}", headers=headers)
    assert art_resp.status_code == 200
    assert len(art_resp.json()["items"]) == 1

    stream_resp = await client.post(
        "/api/v1/chat/stream",
        json={"message": "一线城市住宿上限是多少？", "conversation_id": new_cid, "mode": "rag"},
        headers=headers,
    )
    assert stream_resp.status_code == 200
    assert '"event": "sources"' in stream_resp.text
    assert '"event": "token"' in stream_resp.text
    assert '"event": "usage"' in stream_resp.text
    assert '"event": "done"' in stream_resp.text

    # 4. Insert a HITL message and verify persistent approval resolution
    from app.core.database import AsyncSessionLocal
    from app.models.chat import Message

    me = (await client.get("/api/v1/auth/me", headers=headers)).json()
    async with AsyncSessionLocal() as db:
        hitl_row = Message(
            conversation_id=new_cid,
            user_id=me["id"],
            role="assistant",
            model="gpt-4.1",
            content="请确认是否发送通知邮件。",
            hitl={
                "tool": "send_email",
                "title": "发送通知邮件",
                "summary": "向测试收件人发送通知",
                "payload": {"to": "ops@example.com"},
                "status": "pending",
            },
        )
        db.add(hitl_row)
        await db.commit()
        await db.refresh(hitl_row)
        hitl_msg_id = hitl_row.id

    res_hitl = await client.post(
        f"/api/v1/chat/messages/{hitl_msg_id}/hitl",
        json={"decision": "approved"},
        headers=headers,
    )
    assert res_hitl.status_code == 200
    assert res_hitl.json()["hitl"]["status"] == "approved"

    conv_reload = (await client.get(f"/api/v1/chat/conversations/{new_cid}", headers=headers)).json()
    hitl_after = next(m for m in conv_reload["messages"] if m["id"] == hitl_msg_id)
    assert hitl_after["hitl"]["status"] == "approved"

    # 5. Verify AgentProfile, McpServer, User, and Usage stats parity fields
    agents = (await client.get("/api/v1/agents", headers=headers)).json()["items"]
    assert len(agents) >= 1
    for field in ("vector_weight", "rerank_model", "tools", "hitl_tools", "visibility"):
        assert field in agents[0]

    mcp_create = await client.post(
        "/api/v1/mcp/servers",
        json={
            "name": "测试工具服务",
            "transport": "streamable_http",
            "url": "https://mcp.example.com/v1",
            "enabled": True,
            "require_approval": True,
            "timeout_seconds": 30,
            "hitl_tools": [],
        },
        headers=headers,
    )
    assert mcp_create.status_code in (200, 201), mcp_create.text
    mcp_id = mcp_create.json()["id"]
    upd_mcp = await client.put(
        f"/api/v1/mcp/servers/{mcp_id}",
        json={"hitl_tools": ["send_email"]},
        headers=headers,
    )
    assert upd_mcp.status_code == 200
    assert "send_email" in upd_mcp.json()["hitl_tools"]
    assert "latency_ms" in upd_mcp.json()

    users = (await client.get("/api/v1/users", headers=headers)).json()
    assert len(users) >= 1
    assert "department" in users[0] and "tokens_30d" in users[0]

    usage = (await client.get("/api/v1/audit/usage/stats?days=14", headers=headers)).json()
    assert "by_user" in usage
    if usage["by_user"]:
        assert "department" in usage["by_user"][0]


@pytest.mark.asyncio
async def test_prompt_playground_with_kb_and_missing_404(client: AsyncClient) -> None:
    headers = await _auth_headers(client)

    kb_resp = await client.post(
        "/api/v1/knowledge/bases",
        json={"name": "提示词调试库", "visibility": "public"},
        headers=headers,
    )
    assert kb_resp.status_code == 201
    kb_id = kb_resp.json()["id"]

    up = await client.post(
        f"/api/v1/knowledge/bases/{kb_id}/documents/upload",
        files={"file": ("policy.txt", "报销审批时限为 3 个工作日。".encode(), "text/plain")},
        headers=headers,
    )
    assert up.status_code == 202

    created = await client.post(
        "/api/v1/prompts",
        json={
            "name": "KB 调试模板",
            "system_message": "请依据企业知识库回答问题。",
        },
        headers=headers,
    )
    assert created.status_code == 201
    pid = created.json()["id"]

    pg = await client.post(
        f"/api/v1/prompts/{pid}/playground/stream",
        json={"message": "报销审批时限是多久？", "kb_ids": [kb_id]},
        headers=headers,
    )
    assert pg.status_code == 200, pg.text
    assert '"event": "token"' in pg.text
    assert '"event": "done"' in pg.text

    cmp_kb = await client.post(
        f"/api/v1/prompts/{pid}/compare/stream",
        json={"message": "报销审批时限是多久？", "kb_ids": [kb_id]},
        headers=headers,
    )
    assert cmp_kb.status_code == 200, cmp_kb.text
    assert '"event": "done"' in cmp_kb.text

    # Missing prompt must return HTTP 404 before opening SSE stream
    missing_pg = await client.post(
        "/api/v1/prompts/missing-prompt-id/playground/stream",
        json={"message": "hello"},
        headers=headers,
    )
    assert missing_pg.status_code == 404

    missing_cmp = await client.post(
        "/api/v1/prompts/missing-prompt-id/compare/stream",
        json={"message": "hello"},
        headers=headers,
    )
    assert missing_cmp.status_code == 404


@pytest.mark.asyncio
async def test_audit_cost_estimation_and_role_escalation_guard(client: AsyncClient) -> None:
    from app.services import audit_service

    # google/gemini-2.5-flash-lite: $0.10 / M input, $0.40 / M output
    gemini_micros = audit_service._estimate_cost_usd_micros(
        "google/gemini-2.5-flash-lite", 1_000_000, 1_000_000
    )
    assert gemini_micros == 500_000

    # openai/gpt-4o-mini: $0.15 / M input, $0.60 / M output
    mini_micros = audit_service._estimate_cost_usd_micros(
        "openai/gpt-4o-mini", 1_000_000, 1_000_000
    )
    assert mini_micros == 750_000

    # Role escalation blocked for delegated non-super-admin
    admin_headers = await _auth_headers(client)
    sub_admin = await client.post(
        "/api/v1/users",
        json={
            "username": "sub_mgr",
            "password": "Password123!",
            "display_name": "部门管理员",
            "employee_id": "ADM-800001",
            "role": "admin",
            "permissions": ["users.manage", "users.view"],
        },
        headers=admin_headers,
    )
    assert sub_admin.status_code == 201, sub_admin.text

    member = await client.post(
        "/api/v1/users",
        json={
            "username": "regular_emp",
            "password": "Password123!",
            "display_name": "普通员工",
            "employee_id": "EMP-800002",
            "role": "user",
        },
        headers=admin_headers,
    )
    assert member.status_code == 201, member.text
    member_id = member.json()["id"]

    sub_tok = await login_as(client, "sub_mgr", "Password123!")
    sub_hdr = {"Authorization": f"Bearer {sub_tok['access_token']}"}
    escalate = await client.put(
        f"/api/v1/users/{member_id}",
        json={"role": "admin"},
        headers=sub_hdr,
    )
    assert escalate.status_code == 403
