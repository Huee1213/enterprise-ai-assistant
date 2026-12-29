"""Comprehensive tests for enterprise API Keys governance, ACLs, rate limiting, rotation, personal keys, and OpenAI compat."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core.database import AsyncSessionLocal
from app.models.audit import AuditLog, LlmUsageLog
from app.models.platform import ApiKey
from tests.conftest import login_as


async def _admin_headers(client: AsyncClient) -> dict[str, str]:
    tok = await login_as(client)
    return {"Authorization": f"Bearer {tok['access_token']}"}


async def _employee_headers(
    client: AsyncClient,
    admin_headers: dict[str, str],
    username: str = "apikey_emp",
) -> dict[str, str]:
    created = await client.post(
        "/api/v1/users",
        json={
            "username": username,
            "password": "Password123!",
            "display_name": "测试员工",
            "role": "employee",
        },
        headers=admin_headers,
    )
    assert created.status_code in (200, 201), created.text
    tok = await login_as(client, username, "Password123!")
    return {"Authorization": f"Bearer {tok['access_token']}"}


@pytest.mark.asyncio
async def test_api_keys_scopes_crud_filtering_and_audit(client: AsyncClient) -> None:
    headers = await _admin_headers(client)

    scopes_resp = await client.get("/api/v1/api-keys/scopes", headers=headers)
    assert scopes_resp.status_code == 200, scopes_resp.text
    scopes_data = scopes_resp.json()
    assert len(scopes_data["scopes"]) == 12
    assert len(scopes_data["presets"]) >= 5
    assert scopes_data["personal_max_active_keys"] == 5
    assert scopes_data["personal_max_rpm"] == 60

    # Invalid CIDR rejected
    bad_ip = await client.post(
        "/api/v1/api-keys",
        json={
            "name": "Bad IP Key",
            "scopes": ["chat:stream"],
            "allowed_ips": ["999.999.1.1/99"],
        },
        headers=headers,
    )
    assert bad_ip.status_code == 400
    assert bad_ip.json()["code"] == "API_KEY_INVALID_IP_RULE"

    # Invalid scope rejected
    bad_scope = await client.post(
        "/api/v1/api-keys",
        json={"name": "Bad Scope Key", "scopes": ["super:root"]},
        headers=headers,
    )
    assert bad_scope.status_code == 400
    assert bad_scope.json()["code"] == "API_KEY_INVALID_SCOPES"

    # Create full featured key
    created = await client.post(
        "/api/v1/api-keys",
        json={
            "name": "OA 流程机器人",
            "description": "对接 OA 差旅审批查询",
            "scopes": ["chat:stream", "knowledge:read", "agents:read"],
            "rate_limit_rpm": 100,
            "monthly_token_quota": 500_000,
            "expires_in_days": 5,
            "allowed_ips": ["10.0.0.0/8", "127.0.0.1"],
            "allowed_models": ["gpt-4o-mini"],
        },
        headers=headers,
    )
    assert created.status_code == 201, created.text
    k = created.json()
    key_id = k["id"]
    raw_key = k["raw_key"]
    assert raw_key.startswith("sk-ent-")
    assert k["effective_status"] == "expiring_soon"
    assert k["owner_type"] == "workspace"
    assert k["monthly_token_quota"] == 500_000

    # Filter & stats
    listed = await client.get(
        "/api/v1/api-keys",
        params={"q": "OA", "status": "expiring_or_expired", "scope": "knowledge:read"},
        headers=headers,
    )
    assert listed.status_code == 200
    payload = listed.json()
    assert payload["total"] == 1
    assert payload["items"][0]["id"] == key_id
    assert "raw_key" not in payload["items"][0]
    assert "key_hash" not in payload["items"][0]
    assert payload["stats"]["expiring_soon"] >= 1

    # Detail
    detail = await client.get(f"/api/v1/api-keys/{key_id}", params={"days": 7}, headers=headers)
    assert detail.status_code == 200
    d_json = detail.json()
    assert d_json["key"]["id"] == key_id
    assert len(d_json["daily"]) == 7

    # Edit
    upd = await client.put(
        f"/api/v1/api-keys/{key_id}",
        json={
            "name": "OA 流程机器人 v2",
            "rate_limit_rpm": 150,
            "clear_monthly_token_quota": True,
            "clear_expires_at": True,
        },
        headers=headers,
    )
    assert upd.status_code == 200
    assert upd.json()["name"] == "OA 流程机器人 v2"
    assert upd.json()["monthly_token_quota"] is None
    assert upd.json()["expires_at"] is None
    assert upd.json()["effective_status"] == "active"

    # Online self-check (matching & mismatching raw key)
    ver_ok = await client.post(
        f"/api/v1/api-keys/{key_id}/verify",
        json={"raw_key": raw_key},
        headers=headers,
    )
    assert ver_ok.status_code == 200
    assert ver_ok.json()["ok"] is True

    ver_bad = await client.post(
        f"/api/v1/api-keys/{key_id}/verify",
        json={"raw_key": "sk-ent-wrong-secret"},
        headers=headers,
    )
    assert ver_bad.status_code == 200
    assert ver_bad.json()["ok"] is False

    # Delete + audit check
    deleted = await client.delete(f"/api/v1/api-keys/{key_id}", headers=headers)
    assert deleted.status_code == 200
    async with AsyncSessionLocal() as db:
        audit_row = (
            await db.execute(
                select(AuditLog).where(
                    AuditLog.action == "apikey.delete", AuditLog.resource_id == key_id
                )
            )
        ).scalar_one_or_none()
        assert audit_row is not None


@pytest.mark.asyncio
async def test_api_keys_strict_scope_hard_block_ip_and_kb_acl(client: AsyncClient) -> None:
    headers = await _admin_headers(client)

    # Create two knowledge bases
    kb1 = (
        await client.post(
            "/api/v1/knowledge/bases",
            json={"name": "公开制度库A", "visibility": "public"},
            headers=headers,
        )
    ).json()
    kb2 = (
        await client.post(
            "/api/v1/knowledge/bases",
            json={"name": "受限知识库B", "visibility": "public"},
            headers=headers,
        )
    ).json()

    # Super-admin issued key with ONLY knowledge:read and restricted to kb1 & IP 10.1.2.3
    issued = await client.post(
        "/api/v1/api-keys",
        json={
            "name": "只读 KB 受控密钥",
            "scopes": ["knowledge:read"],
            "allowed_ips": ["10.1.0.0/16"],
            "allowed_kb_ids": [kb1["id"]],
        },
        headers=headers,
    )
    assert issued.status_code == 201
    raw_key = issued.json()["raw_key"]
    key_headers = {"Authorization": f"Bearer {raw_key}", "X-Forwarded-For": "10.1.2.3"}

    # IP outside allowlist -> 403 API_KEY_IP_DENIED
    ip_denied = await client.get(
        "/api/v1/knowledge/bases",
        headers={"Authorization": f"Bearer {raw_key}", "X-Forwarded-For": "192.168.1.99"},
    )
    assert ip_denied.status_code == 403
    assert ip_denied.json()["code"] == "API_KEY_IP_DENIED"

    # Hard-blocked admin/control-plane routes even for super_admin's key
    for blocked_path in (
        "/api/v1/api-keys",
        "/api/v1/users",
        "/api/v1/workspaces",
        "/api/v1/agent/config",
        "/api/v1/mcp/servers",
        "/api/v1/auth/sessions",
    ):
        resp = await client.get(blocked_path, headers=key_headers)
        assert resp.status_code == 403, f"{blocked_path} returned {resp.status_code}"
        assert resp.json()["code"] == "API_KEY_ROUTE_FORBIDDEN"

    # Missing scope on business route -> 403 API_KEY_SCOPE_DENIED
    missing_scope = await client.get("/api/v1/audit/traces", headers=key_headers)
    assert missing_scope.status_code == 403
    assert missing_scope.json()["code"] == "API_KEY_SCOPE_DENIED"

    missing_write = await client.post(
        "/api/v1/knowledge/bases",
        json={"name": "不允许创建"},
        headers=key_headers,
    )
    assert missing_write.status_code == 403
    assert missing_write.json()["code"] == "API_KEY_SCOPE_DENIED"

    # Allowed KB intersection -> only kb1 returned
    kbs_resp = await client.get("/api/v1/knowledge/bases", headers=key_headers)
    assert kbs_resp.status_code == 200
    returned_ids = {item["id"] for item in kbs_resp.json()}
    assert kb1["id"] in returned_ids
    assert kb2["id"] not in returned_ids


@pytest.mark.asyncio
async def test_api_keys_rate_limit_quota_and_lifecycle(client: AsyncClient) -> None:
    headers = await _admin_headers(client)

    # Create key with RPM=2 and tiny token quota=1000
    issued = await client.post(
        "/api/v1/api-keys",
        json={
            "name": "限流测试密钥",
            "scopes": ["chat:stream", "agents:read"],
            "rate_limit_rpm": 2,
            "monthly_token_quota": 1000,
        },
        headers=headers,
    )
    assert issued.status_code == 201
    key_id = issued.json()["id"]
    raw_key = issued.json()["raw_key"]
    key_headers = {"Authorization": f"Bearer {raw_key}"}

    r1 = await client.get("/api/v1/auth/me", headers=key_headers)
    assert r1.status_code == 200
    assert r1.headers["x-ratelimit-limit"] == "2"
    assert r1.headers["x-ratelimit-remaining"] == "1"

    r2 = await client.get("/api/v1/auth/me", headers=key_headers)
    assert r2.status_code == 200
    assert r2.headers["x-ratelimit-remaining"] == "0"

    r3 = await client.get("/api/v1/auth/me", headers=key_headers)
    assert r3.status_code == 429
    assert r3.json()["code"] == "API_KEY_RATE_LIMITED"
    assert "retry-after" in r3.headers

    # Test pause / resume / expired
    p_key_res = await client.post(
        "/api/v1/api-keys",
        json={"name": "暂停测试", "scopes": ["chat:stream"], "rate_limit_rpm": 100},
        headers=headers,
    )
    p_id = p_key_res.json()["id"]
    p_raw = p_key_res.json()["raw_key"]
    p_headers = {"Authorization": f"Bearer {p_raw}"}

    # Pause -> 401 API_KEY_DISABLED
    tog_off = await client.post(
        f"/api/v1/api-keys/{p_id}/toggle", json={"enabled": False}, headers=headers
    )
    assert tog_off.status_code == 200
    assert tog_off.json()["effective_status"] == "disabled"
    blocked_dis = await client.get("/api/v1/auth/me", headers=p_headers)
    assert blocked_dis.status_code == 401
    assert blocked_dis.json()["code"] == "API_KEY_DISABLED"

    # Resume -> 200
    tog_on = await client.post(
        f"/api/v1/api-keys/{p_id}/toggle", json={"enabled": True}, headers=headers
    )
    assert tog_on.status_code == 200
    assert (await client.get("/api/v1/auth/me", headers=p_headers)).status_code == 200

    # Force expiry in DB -> 401 API_KEY_EXPIRED
    async with AsyncSessionLocal() as db:
        row = (await db.execute(select(ApiKey).where(ApiKey.id == p_id))).scalar_one()
        row.expires_at = datetime.now(UTC) - timedelta(minutes=5)
        await db.commit()
    blocked_exp = await client.get("/api/v1/auth/me", headers=p_headers)
    assert blocked_exp.status_code == 401
    assert blocked_exp.json()["code"] == "API_KEY_EXPIRED"

    # Seed token usage exceeding quota for first key -> OpenAI endpoint returns 429 API_KEY_QUOTA_EXCEEDED
    q_key_res = await client.post(
        "/api/v1/api-keys",
        json={
            "name": "配额测试",
            "scopes": ["chat:stream"],
            "rate_limit_rpm": 100,
            "monthly_token_quota": 1000,
        },
        headers=headers,
    )
    q_id = q_key_res.json()["id"]
    q_raw = q_key_res.json()["raw_key"]
    async with AsyncSessionLocal() as db:
        db.add(
            LlmUsageLog(
                username="admin",
                api_key_id=q_id,
                mode="openai",
                model="gpt-4o-mini",
                prompt_tokens=600,
                completion_tokens=600,
                total_tokens=1200,
                status="ok",
            )
        )
        await db.commit()
    quota_resp = await client.post(
        "/api/v1/openai/chat/completions",
        json={"model": "", "messages": [{"role": "user", "content": "hi"}]},
        headers={"Authorization": f"Bearer {q_raw}"},
    )
    assert quota_resp.status_code == 429
    assert quota_resp.json()["code"] == "API_KEY_QUOTA_EXCEEDED"

    # Batch revoke
    b_rev = await client.post(
        "/api/v1/api-keys/batch-revoke",
        json={"ids": [key_id, q_id]},
        headers=headers,
    )
    assert b_rev.status_code == 200
    assert b_rev.json()["revoked_count"] == 2


@pytest.mark.asyncio
async def test_api_keys_smooth_rotation(client: AsyncClient) -> None:
    headers = await _admin_headers(client)

    # 1. Grace period rotation (24h): both old and new work
    k1 = (
        await client.post(
            "/api/v1/api-keys",
            json={"name": "平滑轮换密钥", "scopes": ["chat:stream", "agents:read"]},
            headers=headers,
        )
    ).json()
    rot1 = await client.post(
        f"/api/v1/api-keys/{k1['id']}/rotate",
        json={"grace_period_hours": 24, "new_name": "平滑轮换密钥 v2"},
        headers=headers,
    )
    assert rot1.status_code == 200, rot1.text
    rot1_data = rot1.json()
    assert rot1_data["new_key"]["rotated_from_id"] == k1["id"]
    assert rot1_data["old_key"]["expires_at"] is not None
    assert (
        await client.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {k1['raw_key']}"}
        )
    ).status_code == 200
    assert (
        await client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {rot1_data['new_key']['raw_key']}"},
        )
    ).status_code == 200

    # 2. Immediate rotation (0h): old revoked immediately
    new_id = rot1_data["new_key"]["id"]
    new_raw = rot1_data["new_key"]["raw_key"]
    rot2 = await client.post(
        f"/api/v1/api-keys/{new_id}/rotate",
        json={"grace_period_hours": 0},
        headers=headers,
    )
    assert rot2.status_code == 200
    old_blocked = await client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {new_raw}"}
    )
    assert old_blocked.status_code == 401
    assert old_blocked.json()["code"] == "API_KEY_REVOKED"
    assert (
        await client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {rot2.json()['new_key']['raw_key']}"},
        )
    ).status_code == 200


@pytest.mark.asyncio
async def test_personal_self_service_api_keys_limits(client: AsyncClient) -> None:
    admin_headers = await _admin_headers(client)
    emp_headers = await _employee_headers(client, admin_headers, username="self_key_emp")
    emp2_headers = await _employee_headers(client, admin_headers, username="other_key_emp")

    # Blocked from high-risk scopes
    high_scope = await client.post(
        "/api/v1/api-keys/my",
        json={"name": "越权尝试", "scopes": ["audit:read"]},
        headers=emp_headers,
    )
    assert high_scope.status_code == 403
    assert high_scope.json()["code"] == "API_KEY_SCOPE_NOT_ALLOWED"

    # Blocked from >60 RPM
    high_rpm = await client.post(
        "/api/v1/api-keys/my",
        json={"name": "超频尝试", "scopes": ["chat:stream"], "rate_limit_rpm": 120},
        headers=emp_headers,
    )
    assert high_rpm.status_code == 400
    assert high_rpm.json()["code"] == "API_KEY_RPM_LIMIT"

    # Create up to 5 active keys -> 6th rejected
    created_ids: list[str] = []
    for i in range(5):
        r = await client.post(
            "/api/v1/api-keys/my",
            json={"name": f"个人密钥 {i + 1}", "scopes": ["chat:stream", "knowledge:read"], "rate_limit_rpm": 30},
            headers=emp_headers,
        )
        assert r.status_code == 201, r.text
        created_ids.append(r.json()["id"])

    sixth = await client.post(
        "/api/v1/api-keys/my",
        json={"name": "第 6 个", "scopes": ["chat:stream"], "rate_limit_rpm": 30},
        headers=emp_headers,
    )
    assert sixth.status_code == 400
    assert sixth.json()["code"] == "API_KEY_PERSONAL_LIMIT"

    # Cannot access another user's personal key
    cross = await client.get(f"/api/v1/api-keys/my/{created_ids[0]}", headers=emp2_headers)
    assert cross.status_code == 404

    # Normal employee cannot access global admin api-keys list
    admin_only = await client.get("/api/v1/api-keys", headers=emp_headers)
    assert admin_only.status_code == 403

    # Personal revoke frees slot
    rev = await client.post(f"/api/v1/api-keys/my/{created_ids[0]}/revoke", headers=emp_headers)
    assert rev.status_code == 200
    replacement = await client.post(
        "/api/v1/api-keys/my",
        json={"name": "补位密钥", "scopes": ["chat:stream"], "rate_limit_rpm": 30},
        headers=emp_headers,
    )
    assert replacement.status_code == 201


@pytest.mark.asyncio
async def test_openai_compatible_endpoints_and_trace_attribution(client: AsyncClient) -> None:
    headers = await _admin_headers(client)

    # Ensure at least one active agent exists
    agents_resp = await client.get("/api/v1/agents", headers=headers)
    assert agents_resp.status_code == 200
    agent_id = agents_resp.json()["items"][0]["id"]

    # Create API key with model allowlist restricting to this agent
    k = (
        await client.post(
            "/api/v1/api-keys",
            json={
                "name": "OpenAI SDK 集成密钥",
                "scopes": ["chat:stream", "agents:read"],
                "allowed_models": [f"agent:{agent_id}"],
            },
            headers=headers,
        )
    ).json()
    key_id = k["id"]
    key_headers = {"Authorization": f"Bearer {k['raw_key']}"}

    # GET /openai/models filtered by allowed_models
    models_resp = await client.get("/api/v1/openai/models", headers=key_headers)
    assert models_resp.status_code == 200
    model_ids = [m["id"] for m in models_resp.json()["data"]]
    assert f"agent:{agent_id}" in model_ids

    # Disallowed model -> 403 API_KEY_MODEL_DENIED
    denied = await client.post(
        "/api/v1/openai/chat/completions",
        json={"model": "forbidden-model", "messages": [{"role": "user", "content": "hi"}]},
        headers=key_headers,
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "API_KEY_MODEL_DENIED"

    # Non-streaming completion against agent:<id>
    comp = await client.post(
        "/api/v1/openai/chat/completions",
        json={
            "model": f"agent:{agent_id}",
            "messages": [{"role": "user", "content": "请总结差旅报销标准"}],
            "stream": False,
            "include_sources": True,
        },
        headers=key_headers,
    )
    assert comp.status_code == 200, comp.text
    c_data = comp.json()
    assert c_data["object"] == "chat.completion"
    assert c_data["model"] == f"agent:{agent_id}"
    assert c_data["choices"][0]["message"]["role"] == "assistant"
    assert c_data["usage"]["total_tokens"] > 0
    assert "sources" in c_data

    # Streaming SSE completion ending with [DONE]
    stream_resp = await client.post(
        "/api/v1/openai/chat/completions",
        json={
            "model": f"agent:{agent_id}",
            "messages": [{"role": "user", "content": "流式测试"}],
            "stream": True,
        },
        headers=key_headers,
    )
    assert stream_resp.status_code == 200
    assert "text/event-stream" in stream_resp.headers["content-type"]
    lines = [ln for ln in stream_resp.text.splitlines() if ln.startswith("data: ")]
    assert lines[-1] == "data: [DONE]"
    first_chunk = json.loads(lines[0][len("data: ") :])
    assert first_chunk["object"] == "chat.completion.chunk"

    # Traces filtered by api_key_id and source=api_key
    traces_resp = await client.get(
        "/api/v1/audit/traces",
        params={"api_key_id": key_id, "source": "api_key"},
        headers=headers,
    )
    assert traces_resp.status_code == 200
    t_items = traces_resp.json()["items"]
    assert len(t_items) >= 2
    assert all(t["api_key_id"] == key_id for t in t_items)
    assert all(t["api_key_name"] == "OpenAI SDK 集成密钥" for t in t_items)
    assert all(t["mode"] == "openai" for t in t_items)
