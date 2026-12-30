"""Comprehensive tests for Usage & Quotas module: analytics, forecasts, 4-tier quota guards, pricing, recalculation, RBAC, and exports."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core.database import AsyncSessionLocal
from app.core.permissions import PERM_AGENT_CONFIG, PERM_AUDIT_VIEW, PERM_USER_EDIT
from app.models.audit import AuditLog, LlmUsageLog
from app.models.platform import ApiKey, DepartmentQuota, PromptTemplate
from app.models.user import User
from app.services import usage_quota_service
from tests.conftest import login_as


async def _admin_headers(client: AsyncClient) -> dict[str, str]:
    tok = await login_as(client)
    return {"Authorization": f"Bearer {tok['access_token']}"}


async def _create_user_and_headers(
    client: AsyncClient,
    admin_headers: dict[str, str],
    *,
    username: str,
    department: str = "默认部门",
    role: str = "employee",
    permissions: list[str] | None = None,
    monthly_token_quota: int | None = None,
    quota_enforce: bool = False,
) -> tuple[str, dict[str, str]]:
    payload: dict[str, object] = {
        "username": username,
        "password": "Password123!",
        "display_name": username,
        "department": department,
        "role": role,
        "permissions": permissions or [],
        "quota_enforce": quota_enforce,
    }
    if monthly_token_quota is not None:
        payload["monthly_token_quota"] = monthly_token_quota
    res = await client.post("/api/v1/users", json=payload, headers=admin_headers)
    assert res.status_code in (200, 201), res.text
    uid = res.json()["id"]
    if role == "admin" and permissions:
        perm_res = await client.put(
            f"/api/v1/auth/admins/{uid}/permissions",
            json={"permissions": permissions},
            headers=admin_headers,
        )
        assert perm_res.status_code == 200, perm_res.text
    tok = await login_as(client, username, "Password123!")
    return uid, {"Authorization": f"Bearer {tok['access_token']}"}


async def _seed_usage_data(admin_id: str, alice_id: str, bob_id: str) -> str:
    now = datetime.now(UTC)
    key_id = f"ak-usage-{uuid.uuid4().hex[:6]}"
    async with AsyncSessionLocal() as db:
        key = ApiKey(
            id=key_id,
            user_id=admin_id,
            name="开放平台网关",
            key_prefix="sk-ent-usg1",
            key_hash=f"hash-{key_id}",
            scopes=["chat:stream"],
            monthly_token_quota=500_000,
            rate_limit_rpm=120,
            status="active",
            created_by_name="admin",
        )
        db.add(key)

        rows = [
            # Current window (within 7d)
            LlmUsageLog(
                user_id=alice_id,
                username="alice",
                mode="agent",
                provider="openai",
                model="gpt-4.1",
                prompt_tokens=100_000,
                completion_tokens=50_000,
                total_tokens=150_000,
                ttft_ms=220,
                latency_ms=1200,
                cost_usd_micros=600_000,
                status="ok",
                created_at=now - timedelta(days=1),
            ),
            LlmUsageLog(
                user_id=alice_id,
                username="alice",
                api_key_id=key_id,
                mode="openai",
                provider="openai",
                model="gpt-4o-mini",
                prompt_tokens=200_000,
                completion_tokens=100_000,
                total_tokens=300_000,
                ttft_ms=140,
                latency_ms=900,
                cost_usd_micros=90_000,
                status="error",
                error_message="upstream timeout",
                created_at=now - timedelta(days=2),
            ),
            LlmUsageLog(
                user_id=bob_id,
                username="bob",
                mode="rag",
                provider="ollama",
                model="ollama/qwen2.5",
                prompt_tokens=50_000,
                completion_tokens=20_000,
                total_tokens=70_000,
                ttft_ms=300,
                latency_ms=2100,
                cost_usd_micros=50_000,  # intentionally non-zero to verify recalculation to 0
                status="ok",
                created_at=now - timedelta(days=3),
            ),
            # Previous 7d window (for period-over-period delta comparison)
            LlmUsageLog(
                user_id=alice_id,
                username="alice",
                mode="agent",
                provider="openai",
                model="gpt-4.1",
                prompt_tokens=100_000,
                completion_tokens=30_000,
                total_tokens=130_000,
                ttft_ms=200,
                latency_ms=1000,
                cost_usd_micros=440_000,
                status="ok",
                created_at=now - timedelta(days=10),
            ),
        ]
        db.add_all(rows)
        await db.commit()
    return key_id


@pytest.mark.asyncio
async def test_analytics_filters_comparison_and_legacy_stats(client: AsyncClient) -> None:
    admin_headers = await _admin_headers(client)
    async with AsyncSessionLocal() as db:
        admin_user = (await db.execute(select(User).where(User.username == "admin"))).scalar_one()
        admin_id = admin_user.id
    alice_id, _ = await _create_user_and_headers(
        client, admin_headers, username="alice", department="研发中心"
    )
    bob_id, _ = await _create_user_and_headers(
        client, admin_headers, username="bob", department="市场部"
    )
    await _seed_usage_data(admin_id, alice_id, bob_id)

    # Full 7-day analytics
    res = await client.get("/api/v1/usage/analytics?days=7", headers=admin_headers)
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["days"] == 7
    assert data["total_tokens"] == 520_000
    assert data["total_requests"] == 3
    assert data["ok_requests"] == 2
    assert data["error_requests"] == 1
    assert data["success_rate"] == pytest.approx(66.7, abs=0.1)
    assert data["comparison"]["prev_total_tokens"] == 130_000
    assert data["comparison"]["tokens_delta_pct"] == 300.0
    assert len(data["by_model"]) == 3
    assert len(data["by_mode"]) == 3
    assert len(data["by_source"]) == 2
    assert len(data["by_api_key"]) == 1
    assert {d["department"] for d in data["by_department"]} >= {"研发中心", "市场部"}

    # Filtered by department & source
    f_res = await client.get(
        "/api/v1/usage/analytics?days=7&department=研发中心&source=api_key", headers=admin_headers
    )
    assert f_res.status_code == 200
    fdata = f_res.json()
    assert fdata["total_requests"] == 1
    assert fdata["total_tokens"] == 300_000
    assert fdata["by_model"][0]["name"] == "gpt-4o-mini"

    # Legacy /audit/usage/stats compatibility
    legacy = await client.get("/api/v1/audit/usage/stats?days=14", headers=admin_headers)
    assert legacy.status_code == 200
    ldata = legacy.json()
    assert ldata["total_tokens"] == 650_000
    assert "daily" in ldata and "by_model" in ldata and "by_user" in ldata


@pytest.mark.asyncio
async def test_quota_governance_workspace_forecast_and_department_crud(
    client: AsyncClient,
) -> None:
    admin_headers = await _admin_headers(client)
    async with AsyncSessionLocal() as db:
        admin_user = (await db.execute(select(User).where(User.username == "admin"))).scalar_one()
        admin_id = admin_user.id
    alice_id, _ = await _create_user_and_headers(
        client,
        admin_headers,
        username="alice",
        department="研发中心",
        monthly_token_quota=500_000,
        quota_enforce=True,
    )
    bob_id, _ = await _create_user_and_headers(
        client, admin_headers, username="bob", department="市场部"
    )
    await _seed_usage_data(admin_id, alice_id, bob_id)

    # Update workspace quota, USD budget, alert threshold, and enforce flag
    ws_res = await client.put(
        "/api/v1/usage/quotas/workspace",
        json={
            "monthly_token_quota": 1_000_000,
            "monthly_budget_usd": 5.0,
            "quota_alert_threshold": 60,
            "quota_enforce": True,
        },
        headers=admin_headers,
    )
    assert ws_res.status_code == 200, ws_res.text
    ws_data = ws_res.json()
    assert ws_data["monthly_token_quota"] == 1_000_000
    assert ws_data["monthly_budget_usd"] == 5.0
    assert ws_data["quota_alert_threshold"] == 60
    assert ws_data["quota_enforce"] is True

    # Verify /api/v1/workspaces reflects updated quota & budget fields
    list_ws = await client.get("/api/v1/workspaces", headers=admin_headers)
    assert list_ws.status_code == 200
    wq = list_ws.json()["quota"]
    assert wq["monthly_budget_usd"] == 5.0
    assert wq["alert_threshold"] == 60
    assert wq["quota_enforce"] is True
    assert wq["used_tokens_30d"] == 650_000

    # Upsert department quota
    dq_res = await client.put(
        "/api/v1/usage/quotas/departments",
        json={
            "department": "研发中心",
            "monthly_token_quota": 600_000,
            "monthly_budget_usd": 2.0,
            "quota_enforce": True,
            "alert_threshold": 75,
            "note": "平台研发成本中心",
        },
        headers=admin_headers,
    )
    assert dq_res.status_code == 200, dq_res.text
    assert dq_res.json()["department"] == "研发中心"
    assert dq_res.json()["note"] == "平台研发成本中心"

    # Fetch governance overview + run-rate forecast
    gov_res = await client.get("/api/v1/usage/quotas", headers=admin_headers)
    assert gov_res.status_code == 200, gov_res.text
    gov = gov_res.json()
    assert gov["workspace"]["token_percent"] == 65
    assert gov["workspace"]["status"] == "warning"  # 65% >= 60% threshold
    assert gov["forecast"]["basis_days"] == 7
    assert gov["forecast"]["avg_daily_tokens"] > 0
    assert gov["forecast"]["days_to_token_exhaustion"] is not None
    assert gov["summary"]["configured_departments"] == 1
    assert gov["summary"]["configured_members"] == 1
    assert gov["summary"]["configured_api_keys"] == 1

    # Delete department quota
    del_res = await client.delete("/api/v1/usage/quotas/departments/研发中心", headers=admin_headers)
    assert del_res.status_code == 200


@pytest.mark.asyncio
async def test_rbac_boundaries_on_usage_routes(client: AsyncClient) -> None:
    admin_headers = await _admin_headers(client)
    _, emp_headers = await _create_user_and_headers(client, admin_headers, username="emp_u")
    _, auditor_headers = await _create_user_and_headers(
        client,
        admin_headers,
        username="auditor_u",
        role="admin",
        permissions=[PERM_AUDIT_VIEW],
    )
    _, user_mgr_headers = await _create_user_and_headers(
        client,
        admin_headers,
        username="usermgr_u",
        role="admin",
        permissions=[PERM_AUDIT_VIEW, PERM_USER_EDIT],
    )
    _, cfg_mgr_headers = await _create_user_and_headers(
        client,
        admin_headers,
        username="cfgmgr_u",
        role="admin",
        permissions=[PERM_AUDIT_VIEW, PERM_AGENT_CONFIG],
    )

    # Employee cannot read or write
    assert (await client.get("/api/v1/usage/analytics", headers=emp_headers)).status_code == 403
    assert (await client.get("/api/v1/usage/quotas", headers=emp_headers)).status_code == 403

    # audit.view-only admin can read & export, cannot mutate
    assert (await client.get("/api/v1/usage/analytics", headers=auditor_headers)).status_code == 200
    assert (await client.get("/api/v1/usage/quotas", headers=auditor_headers)).status_code == 200
    assert (await client.get("/api/v1/usage/pricing", headers=auditor_headers)).status_code == 200
    assert (
        await client.put(
            "/api/v1/usage/quotas/workspace",
            json={"monthly_token_quota": 500_000},
            headers=auditor_headers,
        )
    ).status_code == 403
    assert (
        await client.put(
            "/api/v1/usage/quotas/departments",
            json={"department": "法务部", "monthly_token_quota": 200_000},
            headers=auditor_headers,
        )
    ).status_code == 403
    assert (
        await client.put(
            "/api/v1/usage/pricing",
            json={"model_pattern": "custom-x", "input_price_per_m": 1, "output_price_per_m": 2},
            headers=auditor_headers,
        )
    ).status_code == 403

    # users.edit admin can manage department quota, not pricing
    assert (
        await client.put(
            "/api/v1/usage/quotas/departments",
            json={"department": "法务部", "monthly_token_quota": 200_000},
            headers=user_mgr_headers,
        )
    ).status_code == 200
    assert (
        await client.put(
            "/api/v1/usage/pricing",
            json={"model_pattern": "custom-x", "input_price_per_m": 1, "output_price_per_m": 2},
            headers=user_mgr_headers,
        )
    ).status_code == 403

    # agent.config admin can manage pricing & workspace quota
    assert (
        await client.put(
            "/api/v1/usage/pricing",
            json={"model_pattern": "custom-x", "input_price_per_m": 1, "output_price_per_m": 2},
            headers=cfg_mgr_headers,
        )
    ).status_code == 200


@pytest.mark.asyncio
async def test_four_tier_quota_enforcement_and_prompt_guard(client: AsyncClient) -> None:
    admin_headers = await _admin_headers(client)
    member_id, member_headers = await _create_user_and_headers(
        client,
        admin_headers,
        username="q_member",
        department="测试部门",
        monthly_token_quota=500_000,
        quota_enforce=True,
    )

    async with AsyncSessionLocal() as db:
        prompt = PromptTemplate(
            id="p-quota-test",
            name="配额测试提示词",
            system_message="你好",
            status="published",
            current_version=1,
        )
        db.add(prompt)
        db.add(
            LlmUsageLog(
                user_id=member_id,
                username="q_member",
                mode="agent",
                model="gpt-4o-mini",
                total_tokens=100_000,
                cost_usd_micros=3_000_000,  # $3.00
                status="ok",
                created_at=datetime.now(UTC) - timedelta(hours=2),
            )
        )
        await db.commit()

    # 1. Department token quota exceeded -> 429 on Prompt Playground too!
    async with AsyncSessionLocal() as db:
        db.add(
            DepartmentQuota(
                id="dq-test-1",
                department="测试部门",
                monthly_token_quota=100_000,
                quota_enforce=True,
            )
        )
        await db.commit()

    r_dept_tok = await client.post(
        "/api/v1/prompts/p-quota-test/playground/stream",
        json={"message": "hi"},
        headers=member_headers,
    )
    assert r_dept_tok.status_code == 429
    assert r_dept_tok.json()["code"] == "DEPARTMENT_QUOTA_EXCEEDED"

    # 2. Department USD budget exceeded -> 429
    async with AsyncSessionLocal() as db:
        dq = (
            await db.execute(select(DepartmentQuota).where(DepartmentQuota.id == "dq-test-1"))
        ).scalar_one()
        dq.monthly_token_quota = 500_000
        dq.monthly_budget_usd = 2.0
        await db.commit()

    r_dept_bud = await client.post(
        "/api/v1/chat/simple",
        json={"message": "hi", "mode": "rag"},
        headers=member_headers,
    )
    assert r_dept_bud.status_code == 429
    assert r_dept_bud.json()["code"] == "DEPARTMENT_BUDGET_EXCEEDED"

    # 3. Workspace token quota exceeded -> 429 for employee, bypassed for super_admin
    async with AsyncSessionLocal() as db:
        dq = (
            await db.execute(select(DepartmentQuota).where(DepartmentQuota.id == "dq-test-1"))
        ).scalar_one()
        await db.delete(dq)
        await db.commit()

    await client.put(
        "/api/v1/usage/quotas/workspace",
        json={"monthly_token_quota": 100_000, "quota_enforce": True},
        headers=admin_headers,
    )
    r_ws_tok = await client.post(
        "/api/v1/chat/simple",
        json={"message": "hi", "mode": "rag"},
        headers=member_headers,
    )
    assert r_ws_tok.status_code == 429
    assert r_ws_tok.json()["code"] == "WORKSPACE_QUOTA_EXCEEDED"

    # 4. Workspace USD budget exceeded -> 429
    await client.put(
        "/api/v1/usage/quotas/workspace",
        json={
            "monthly_token_quota": 10_000_000,
            "monthly_budget_usd": 2.0,
            "quota_enforce": True,
        },
        headers=admin_headers,
    )
    r_ws_bud = await client.post(
        "/api/v1/chat/simple",
        json={"message": "hi", "mode": "rag"},
        headers=member_headers,
    )
    assert r_ws_bud.status_code == 429
    assert r_ws_bud.json()["code"] == "WORKSPACE_BUDGET_EXCEEDED"

    # 5. Super admin bypasses workspace quota/budget enforcement
    async with AsyncSessionLocal() as db:
        admin_user = (await db.execute(select(User).where(User.username == "admin"))).scalar_one()
        await usage_quota_service.enforce_all_quotas(
            db, {"user_id": admin_user.id, "role": "super_admin"}
        )

    # 6. API key quota still enforced even for super_admin
    ak_create = await client.post(
        "/api/v1/api-keys",
        json={"name": "超管测试密钥", "scopes": ["chat:stream"], "monthly_token_quota": 1_000},
        headers=admin_headers,
    )
    assert ak_create.status_code in (200, 201), ak_create.text
    ak_id = ak_create.json()["id"]
    async with AsyncSessionLocal() as db:
        admin_user = (await db.execute(select(User).where(User.username == "admin"))).scalar_one()
        db.add(
            LlmUsageLog(
                user_id=admin_user.id,
                username="admin",
                api_key_id=ak_id,
                mode="openai",
                model="gpt-4o-mini",
                total_tokens=2_000,
                status="ok",
                created_at=datetime.now(UTC),
            )
        )
        await db.commit()
    with pytest.raises(Exception) as exc_info:
        async with AsyncSessionLocal() as db:
            await usage_quota_service.enforce_all_quotas(
                db, {"user_id": admin_user.id, "role": "super_admin", "api_key_id": ak_id}
            )
    assert getattr(exc_info.value, "code", "") == "API_KEY_QUOTA_EXCEEDED"


@pytest.mark.asyncio
async def test_pricing_rules_zero_cost_local_and_recalculate(client: AsyncClient) -> None:
    admin_headers = await _admin_headers(client)
    async with AsyncSessionLocal() as db:
        admin_user = (await db.execute(select(User).where(User.username == "admin"))).scalar_one()
        admin_id = admin_user.id
    alice_id, _ = await _create_user_and_headers(client, admin_headers, username="p_alice")
    bob_id, _ = await _create_user_and_headers(client, admin_headers, username="p_bob")
    await _seed_usage_data(admin_id, alice_id, bob_id)

    # Free local model estimates accurately to 0 micros
    assert usage_quota_service.estimate_cost_usd_micros("ollama/qwen2.5", 10_000, 5_000) == 0
    assert usage_quota_service.estimate_cost_usd_micros("gpt-4.1", 100_000, 50_000) == 600_000

    # Custom pricing rule overrides built-in gpt-4.1
    upsert_res = await client.put(
        "/api/v1/usage/pricing",
        json={
            "model_pattern": "gpt-4.1",
            "display_name": "GPT-4.1 协议价",
            "provider": "openai",
            "input_price_per_m": 1.0,
            "output_price_per_m": 4.0,
            "enabled": True,
        },
        headers=admin_headers,
    )
    assert upsert_res.status_code == 200, upsert_res.text
    rule_id = upsert_res.json()["id"]

    p_list = await client.get("/api/v1/usage/pricing", headers=admin_headers)
    assert p_list.status_code == 200
    assert p_list.json()["custom_count"] == 1
    custom_item = next(i for i in p_list.json()["items"] if i["model_pattern"] == "gpt-4.1")
    assert custom_item["source"] == "custom"
    assert custom_item["is_override"] is True

    # Dry-run recalculation preview (does NOT modify DB)
    dry_res = await client.post(
        "/api/v1/usage/pricing/recalculate",
        json={"days": 30, "dry_run": True},
        headers=admin_headers,
    )
    assert dry_res.status_code == 200, dry_res.text
    dry = dry_res.json()
    assert dry["dry_run"] is True
    assert dry["updated_rows"] >= 2
    assert dry["new_cost_usd"] < dry["previous_cost_usd"]

    # Confirm DB unchanged after dry-run
    async with AsyncSessionLocal() as db:
        local_log = (
            await db.execute(select(LlmUsageLog).where(LlmUsageLog.model == "ollama/qwen2.5"))
        ).scalar_one()
        assert local_log.cost_usd_micros == 50_000

    # Real recalculation commits updates + records audit log
    real_res = await client.post(
        "/api/v1/usage/pricing/recalculate",
        json={"days": 30, "dry_run": False},
        headers=admin_headers,
    )
    assert real_res.status_code == 200
    assert real_res.json()["updated_rows"] >= 2

    async with AsyncSessionLocal() as db:
        local_log = (
            await db.execute(select(LlmUsageLog).where(LlmUsageLog.model == "ollama/qwen2.5"))
        ).scalar_one()
        assert local_log.cost_usd_micros == 0
        aud = (
            await db.execute(
                select(AuditLog).where(AuditLog.action == "usage.pricing_recalculate")
            )
        ).scalar_one_or_none()
        assert aud is not None

    # Delete custom override restores built-in rate
    del_res = await client.delete(f"/api/v1/usage/pricing/{rule_id}", headers=admin_headers)
    assert del_res.status_code == 200


@pytest.mark.asyncio
async def test_usage_report_exports_csv_and_json(client: AsyncClient) -> None:
    admin_headers = await _admin_headers(client)
    async with AsyncSessionLocal() as db:
        admin_user = (await db.execute(select(User).where(User.username == "admin"))).scalar_one()
        admin_id = admin_user.id
    alice_id, _ = await _create_user_and_headers(
        client, admin_headers, username="exp_alice", department="数据部"
    )
    bob_id, _ = await _create_user_and_headers(
        client, admin_headers, username="exp_bob", department="客服部"
    )
    await _seed_usage_data(admin_id, alice_id, bob_id)

    for scope in ("summary", "daily", "models", "departments", "members", "api_keys"):
        csv_res = await client.get(
            f"/api/v1/usage/export?scope={scope}&fmt=csv&days=14", headers=admin_headers
        )
        assert csv_res.status_code == 200, csv_res.text
        assert csv_res.content.startswith(b"\xef\xbb\xbf")
        assert f"usage_{scope}_" in csv_res.headers.get("content-disposition", "")

    json_res = await client.get(
        "/api/v1/usage/export?scope=models&fmt=json&days=14", headers=admin_headers
    )
    assert json_res.status_code == 200
    parsed = json.loads(json_res.content.decode("utf-8"))
    assert isinstance(parsed, list)
    assert len(parsed) == 3
