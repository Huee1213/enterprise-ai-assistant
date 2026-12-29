"""Tests for runtime config masking/preservation, validation, reset, LLM test, workspace CRUD, HITL policy, audit, and health check."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from httpx import AsyncClient

from app.api.v1.chat import _apply_workspace_policies
from app.core.database import AsyncSessionLocal
from app.services import config_service
from tests.conftest import login_as


async def _create_employee(client: AsyncClient, admin_hdr: dict[str, str], username: str = "cfg_emp") -> str:
    resp = await client.post(
        "/api/v1/users",
        headers=admin_hdr,
        json={
            "username": username,
            "password": "Emp@123456",
            "display_name": "普通测试员工",
            "role": "employee",
        },
    )
    assert resp.status_code in (200, 201)
    emp_auth = await login_as(client, username, "Emp@123456")
    return emp_auth["access_token"]


async def test_config_secret_encryption_and_mask_preservation(client: AsyncClient) -> None:
    admin_auth = await login_as(client)
    hdr = {"Authorization": f"Bearer {admin_auth['access_token']}"}

    save1 = await client.put(
        "/api/v1/agent/config",
        headers=hdr,
        json={"config": {"llm_api_key": "sk-live-secret-abcdef1234", "retrieval_mode": "hybrid"}},
    )
    assert save1.status_code == 200
    data1 = save1.json()
    masked_key = data1["config"]["llm_api_key"]
    assert "abcdef1234" not in masked_key or "•" in masked_key
    assert "•" in masked_key
    assert "llm_api_key" in data1["overridden_keys"]
    assert "runtime_info" in data1
    assert data1["runtime_info"]["fernet_encryption_active"] is True
    assert data1["updated_at"] is not None

    # Saving masked placeholder must NOT overwrite actual stored secret
    save2 = await client.put(
        "/api/v1/agent/config",
        headers=hdr,
        json={"config": {"llm_api_key": masked_key, "top_k": 8}},
    )
    assert save2.status_code == 200
    assert save2.json()["config"]["top_k"] == 8

    async with AsyncSessionLocal() as db:
        eff = await config_service.get_effective_config(db, use_cache=False)
        assert eff["llm_api_key"] == "sk-live-secret-abcdef1234"


async def test_config_validation_and_section_reset(client: AsyncClient) -> None:
    admin_auth = await login_as(client)
    hdr = {"Authorization": f"Bearer {admin_auth['access_token']}"}

    bad_mode = await client.put(
        "/api/v1/agent/config",
        headers=hdr,
        json={"config": {"retrieval_mode": "invalid_mode"}},
    )
    assert bad_mode.status_code == 400

    bad_temp = await client.put(
        "/api/v1/agent/config",
        headers=hdr,
        json={"config": {"llm_temperature": 3.5}},
    )
    assert bad_temp.status_code == 400

    bad_chunk = await client.put(
        "/api/v1/agent/config",
        headers=hdr,
        json={"config": {"chunk_size": 500, "chunk_overlap": 300}},
    )
    assert bad_chunk.status_code == 400

    saved = await client.put(
        "/api/v1/agent/config",
        headers=hdr,
        json={
            "config": {
                "llm_temperature": 0.4,
                "retrieval_mode": "vector",
                "top_k": 10,
                "chunk_size": 1200,
                "chunk_overlap": 200,
                "enable_web_search": False,
                "embedding_model": "local/BAAI/bge-small-zh-v1.5",
            }
        },
    )
    assert saved.status_code == 200
    sdata = saved.json()
    assert sdata["config"]["embedding_provider"] == "local"
    assert sdata["config"]["retrieval_mode"] == "vector"
    assert sdata["config"]["enable_web_search"] is False

    # Reset single section
    reset_ret = await client.post(
        "/api/v1/agent/config/reset",
        headers=hdr,
        json={"section": "retrieval"},
    )
    assert reset_ret.status_code == 200
    rdata = reset_ret.json()
    assert "retrieval_mode" not in rdata["overridden_keys"]
    assert "llm_temperature" in rdata["overridden_keys"]

    # Reset all sections
    reset_all = await client.post("/api/v1/agent/config/reset", headers=hdr, json={})
    assert reset_all.status_code == 200
    assert reset_all.json()["overridden_keys"] == []


async def test_llm_connectivity_and_config_audit(client: AsyncClient) -> None:
    admin_auth = await login_as(client)
    hdr = {"Authorization": f"Bearer {admin_auth['access_token']}"}
    emp_token = await _create_employee(client, hdr, username="cfg_audit_emp")
    emp_hdr = {"Authorization": f"Bearer {emp_token}"}

    # Employee must be forbidden from config audit
    forb = await client.get("/api/v1/agent/config/audit", headers=emp_hdr)
    assert forb.status_code == 403

    # Missing API key returns ok=False without crashing
    fail_res = await client.post(
        "/api/v1/agent/config/test-llm",
        headers=hdr,
        json={"provider": "openai", "model": "gpt-4o-mini", "api_key": ""},
    )
    assert fail_res.status_code == 200
    assert fail_res.json()["ok"] is False
    assert "密钥" in fail_res.json()["error"]

    # Mocked LLM returns ok=True with latency
    fake_llm = SimpleNamespace(
        ainvoke=AsyncMock(return_value=SimpleNamespace(content="OK"))
    )
    with patch("app.api.v1.agent_config.build_chat_model", return_value=fake_llm):
        ok_res = await client.post(
            "/api/v1/agent/config/test-llm",
            headers=hdr,
            json={
                "provider": "openai",
                "model": "gpt-4o-mini",
                "api_key": "sk-mock-1234567890",
            },
        )
    assert ok_res.status_code == 200
    ok_data = ok_res.json()
    assert ok_data["ok"] is True
    assert ok_data["reply_preview"] == "OK"
    assert isinstance(ok_data["latency_ms"], int)

    audit_res = await client.get("/api/v1/agent/config/audit", headers=hdr)
    assert audit_res.status_code == 200
    items = audit_res.json()["items"]
    assert any(i["action"] == "agent_config.test_llm" for i in items)
    assert all(i["resource_type"] in {"system_config", "workspace", "embedding_model"} for i in items)


async def test_reindex_sse_error_event_when_embedding_unconfigured(client: AsyncClient) -> None:
    admin_auth = await login_as(client)
    hdr = {"Authorization": f"Bearer {admin_auth['access_token']}"}

    # Ensure there is at least one chunk to trigger embedding call
    with patch(
        "app.api.v1.agent_config.run_reindex_all",
        side_effect=RuntimeError("模拟重索引失败"),
    ):
        resp = await client.post("/api/v1/agent/config/embedding/apply", headers=hdr)
        assert resp.status_code == 200
        events = []
        for line in resp.text.splitlines():
            if line.startswith("data:"):
                events.append(json.loads(line[5:].strip()))
        assert any(e["event"] == "error" for e in events)
        err_ev = next(e for e in events if e["event"] == "error")
        assert "模拟重索引失败" in err_ev["data"]["message"]


async def test_workspace_crud_security_baseline_and_hitl_enforcement(client: AsyncClient) -> None:
    admin_auth = await login_as(client)
    hdr = {"Authorization": f"Bearer {admin_auth['access_token']}"}

    # Create workspace
    create_resp = await client.post(
        "/api/v1/workspaces",
        headers=hdr,
        json={
            "name": "研发中心空间",
            "slug": "rd-center",
            "monthly_token_quota": 20_000_000,
            "sso_conflict_enabled": False,
            "hitl_enforced": True,
        },
    )
    assert create_resp.status_code == 200
    new_ws = create_resp.json()
    assert new_ws["slug"] == "rd-center"
    assert new_ws["fernet_mask_enabled"] is True
    assert new_ws["is_default"] is False

    # Duplicate name must fail
    dup_resp = await client.post(
        "/api/v1/workspaces",
        headers=hdr,
        json={"name": "研发中心空间"},
    )
    assert dup_resp.status_code == 400

    # Rename + attempt disabling fernet_mask_enabled (must stay True)
    upd_resp = await client.put(
        f"/api/v1/workspaces/{new_ws['id']}/settings",
        headers=hdr,
        json={"name": "AI 研发中心", "fernet_mask_enabled": False, "is_default": True},
    )
    assert upd_resp.status_code == 200
    upd_ws = upd_resp.json()
    assert upd_ws["name"] == "AI 研发中心"
    assert upd_ws["fernet_mask_enabled"] is True
    assert upd_ws["is_default"] is True

    # Cannot delete default workspace
    del_def = await client.delete(f"/api/v1/workspaces/{new_ws['id']}", headers=hdr)
    assert del_def.status_code == 400

    # Restore ws-default as default, then verify delete succeeds on non-default
    restore_def = await client.put(
        "/api/v1/workspaces/ws-default/settings",
        headers=hdr,
        json={"is_default": True, "hitl_enforced": True},
    )
    assert restore_def.status_code == 200

    # Verify workspace hitl_enforced overrides runtime enable_hitl=False
    async with AsyncSessionLocal() as db:
        enforced_cfg = await _apply_workspace_policies(
            db, admin_auth["user"]["id"], {"enable_hitl": False}
        )
        assert enforced_cfg["enable_hitl"] is True

    # Disable hitl_enforced on ws-default -> runtime False is respected
    await client.put(
        "/api/v1/workspaces/ws-default/settings",
        headers=hdr,
        json={"hitl_enforced": False},
    )
    async with AsyncSessionLocal() as db:
        relaxed_cfg = await _apply_workspace_policies(
            db, admin_auth["user"]["id"], {"enable_hitl": False}
        )
        assert relaxed_cfg["enable_hitl"] is False

    del_ok = await client.delete(f"/api/v1/workspaces/{new_ws['id']}", headers=hdr)
    assert del_ok.status_code == 200


async def test_health_and_audit_overview(client: AsyncClient) -> None:
    h = await client.get("/health")
    assert h.status_code == 200
    hdata = h.json()
    assert hdata["db_connected"] is True
    assert hdata["redis_connected"] is True
    assert all("Milvus" not in s["name"] for s in hdata["services"])

    admin_auth = await login_as(client)
    hdr = {"Authorization": f"Bearer {admin_auth['access_token']}"}

    logs = await client.get("/api/v1/audit/logs", headers=hdr)
    assert logs.status_code == 200
    assert logs.json()["total"] >= 1

    overview = await client.get("/api/v1/audit/overview", headers=hdr)
    assert overview.status_code == 200
    assert overview.json()["total_kbs"] == 1
    assert len(overview.json()["daily_usage"]) == 7


async def test_workspaces_personal_quota_and_auth_me_tokens_30d(client: AsyncClient) -> None:
    from app.models.audit import LlmUsageLog

    admin_auth = await login_as(client)
    hdr = {"Authorization": f"Bearer {admin_auth['access_token']}"}

    # Employee with personal quota cap
    capped_resp = await client.post(
        "/api/v1/users",
        headers=hdr,
        json={
            "username": "quota_capped_emp",
            "password": "Emp@123456",
            "display_name": "限额成员",
            "role": "employee",
            "monthly_token_quota": 100_000,
            "quota_enforce": True,
        },
    )
    assert capped_resp.status_code in (200, 201)
    capped_id = capped_resp.json()["id"]

    # Employee without personal quota cap
    unlimited_resp = await client.post(
        "/api/v1/users",
        headers=hdr,
        json={
            "username": "quota_unlimited_emp",
            "password": "Emp@123456",
            "display_name": "不限额成员",
            "role": "employee",
        },
    )
    assert unlimited_resp.status_code in (200, 201)
    unlimited_id = unlimited_resp.json()["id"]

    async with AsyncSessionLocal() as db:
        db.add_all(
            [
                LlmUsageLog(
                    user_id=capped_id,
                    username="quota_capped_emp",
                    mode="rag",
                    provider="openai",
                    model="gpt-4o-mini",
                    prompt_tokens=20_000,
                    completion_tokens=5_000,
                    total_tokens=25_000,
                ),
                LlmUsageLog(
                    user_id=unlimited_id,
                    username="quota_unlimited_emp",
                    mode="agent",
                    provider="openai",
                    model="gpt-4o-mini",
                    prompt_tokens=800,
                    completion_tokens=400,
                    total_tokens=1_200,
                ),
            ]
        )
        await db.commit()

    capped_auth = await login_as(client, "quota_capped_emp", "Emp@123456")
    capped_hdr = {"Authorization": f"Bearer {capped_auth['access_token']}"}
    ws_capped = (await client.get("/api/v1/workspaces", headers=capped_hdr)).json()
    assert ws_capped["personal_quota"] == {
        "used_tokens_30d": 25_000,
        "monthly_token_quota": 100_000,
        "quota_enforce": True,
        "percent": 25,
    }
    me_capped = (await client.get("/api/v1/auth/me", headers=capped_hdr)).json()
    assert me_capped["tokens_30d"] == 25_000

    unlimited_auth = await login_as(client, "quota_unlimited_emp", "Emp@123456")
    unlimited_hdr = {"Authorization": f"Bearer {unlimited_auth['access_token']}"}
    ws_unlimited = (await client.get("/api/v1/workspaces", headers=unlimited_hdr)).json()
    assert ws_unlimited["personal_quota"] == {
        "used_tokens_30d": 1_200,
        "monthly_token_quota": None,
        "quota_enforce": False,
        "percent": None,
    }
    me_unlimited = (await client.get("/api/v1/auth/me", headers=unlimited_hdr)).json()
    assert me_unlimited["tokens_30d"] == 1_200
