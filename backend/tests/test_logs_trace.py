"""Comprehensive tests for Logs & Trace enhancement: meta, SSE, filtering, detail correlation, export, trace-to-eval, and retention cleanup."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core.database import AsyncSessionLocal
from app.core.permissions import PERM_AUDIT_VIEW
from app.models.audit import AuditLog, LlmUsageLog
from app.models.chat import Conversation
from app.models.platform import ApiKey, EvalDataset
from app.models.user import User
from tests.conftest import login_as


async def _admin_headers(client: AsyncClient) -> dict[str, str]:
    tok = await login_as(client)
    return {"Authorization": f"Bearer {tok['access_token']}"}


async def _create_user_headers(
    client: AsyncClient,
    admin_headers: dict[str, str],
    *,
    username: str,
    role: str = "employee",
    permissions: list[str] | None = None,
) -> dict[str, str]:
    created = await client.post(
        "/api/v1/users",
        json={
            "username": username,
            "password": "Password123!",
            "display_name": username,
            "role": role,
            "permissions": permissions or [],
        },
        headers=admin_headers,
    )
    assert created.status_code in (200, 201), created.text
    tok = await login_as(client, username, "Password123!")
    return {"Authorization": f"Bearer {tok['access_token']}"}


async def _seed_telemetry() -> dict[str, object]:
    now = datetime.now(UTC)
    async with AsyncSessionLocal() as db:
        admin_user = (await db.execute(select(User).where(User.username == "admin"))).scalar_one()
        conv = Conversation(
            id="conv-trace-1",
            user_id=admin_user.id,
            title="差旅规范咨询会话",
            mode="agent",
        )
        db.add(conv)

        key = ApiKey(
            id="ak-trace-1",
            user_id=admin_user.id,
            name="财务机器人 Key",
            key_prefix="sk-ent-tr01",
            key_hash="hash-trace-001",
            scopes=["chat:stream"],
            status="active",
            created_by_name="admin",
        )
        db.add(key)

        t1 = LlmUsageLog(
            user_id=admin_user.id,
            username="admin",
            conversation_id="conv-trace-1",
            api_key_id=None,
            request_id="req-shared-001",
            mode="agent",
            provider="openai",
            model="gpt-4o-mini",
            prompt_tokens=200,
            completion_tokens=100,
            total_tokens=300,
            ttft_ms=180,
            latency_ms=4200,
            tool_calls_count=1,
            cost_usd_micros=90,
            query_preview="国内出差住宿报销标准是多少？",
            response_preview="一线城市每晚最高 600 元，二线城市每晚最高 450 元。",
            trace_detail={
                "spans": [
                    {
                        "step": 1,
                        "action": "tool_execution",
                        "name": "kb_search",
                        "source": "builtin",
                        "input": '{"query":"差旅住宿标准"}',
                        "output": "命中《2026差旅规范.pdf》第 3 条",
                        "start_ms": 10,
                        "duration_ms": 320,
                        "meta": "命中 2 条切片",
                    },
                    {
                        "step": 2,
                        "action": "llm_response",
                        "name": "gpt-4o-mini 生成响应",
                        "source": "llm",
                        "input": "请总结住宿标准",
                        "output": "一线城市每晚最高 600 元。",
                        "start_ms": 330,
                        "duration_ms": 3870,
                        "meta": "300 tok",
                    },
                ],
                "sources": [
                    {
                        "source": "2026差旅规范.pdf",
                        "kb_name": "财务制度库",
                        "chunk_index": 2,
                        "score": 0.912,
                        "content": "一线城市住宿标准为每晚不超过 600 元人民币。",
                    }
                ],
            },
            status="ok",
            created_at=now - timedelta(hours=2),
        )
        t2 = LlmUsageLog(
            user_id=admin_user.id,
            username="alice",
            conversation_id="conv-trace-1",
            api_key_id="ak-trace-1",
            request_id="req-api-002",
            mode="openai",
            provider="deepseek",
            model="deepseek-chat",
            prompt_tokens=800,
            completion_tokens=400,
            total_tokens=1200,
            ttft_ms=650,
            latency_ms=1100,
            tool_calls_count=0,
            cost_usd_micros=360,
            query_preview="调用报销接口超时排查",
            response_preview="",
            error_message="Upstream gateway timeout",
            trace_detail={},
            status="error",
            created_at=now - timedelta(days=2),
        )
        t_old_err = LlmUsageLog(
            user_id=admin_user.id,
            username="bob",
            request_id="req-old-err",
            mode="rag",
            provider="openai",
            model="gpt-4o-mini",
            total_tokens=150,
            latency_ms=500,
            query_preview="历史过期异常调用",
            error_message="timeout",
            status="error",
            created_at=now - timedelta(days=45),
        )
        t_old_ok = LlmUsageLog(
            user_id=admin_user.id,
            username="bob",
            request_id="req-old-ok",
            mode="rag",
            provider="openai",
            model="gpt-4o-mini",
            total_tokens=120,
            latency_ms=400,
            query_preview="历史过期正常调用",
            status="ok",
            created_at=now - timedelta(days=45),
        )
        db.add_all([t1, t2, t_old_err, t_old_ok])

        a1 = AuditLog(
            user_id=admin_user.id,
            username="admin",
            action="apikey.revoke",
            resource_type="api_key",
            resource_id="ak-trace-1",
            detail={"reason": "测试吊销"},
            ip_address="10.0.0.12",
            request_id="req-shared-001",
            created_at=now - timedelta(hours=2),
        )
        a2 = AuditLog(
            user_id=admin_user.id,
            username="alice",
            action="prompt.publish",
            resource_type="prompt",
            resource_id="pm-1",
            detail={"version": 2},
            ip_address="10.0.0.15",
            request_id="req-other-002",
            created_at=now - timedelta(hours=6),
        )
        a_old = AuditLog(
            user_id=admin_user.id,
            username="bob",
            action="auth.login",
            resource_type="session",
            resource_id="s-old",
            detail={},
            ip_address="10.0.0.99",
            request_id="req-old-audit",
            created_at=now - timedelta(days=45),
        )
        db.add_all([a1, a2, a_old])
        await db.commit()
        await db.refresh(t1)
        await db.refresh(t2)
        await db.refresh(t_old_err)
        await db.refresh(t_old_ok)
        await db.refresh(a1)
        await db.refresh(a2)
        await db.refresh(a_old)
        return {
            "t1_id": f"tr-{t1.id}",
            "t2_id": f"tr-{t2.id}",
            "t_old_err_id": t_old_err.id,
            "t_old_ok_id": t_old_ok.id,
            "a1_id": a1.id,
            "a2_id": a2.id,
            "a_old_id": a_old.id,
        }


@pytest.mark.asyncio
async def test_telemetry_meta_and_sse_events(client: AsyncClient) -> None:
    headers = await _admin_headers(client)
    await _seed_telemetry()

    meta_resp = await client.get("/api/v1/audit/meta", headers=headers)
    assert meta_resp.status_code == 200, meta_resp.text
    meta = meta_resp.json()
    assert "gpt-4o-mini" in meta["models"]
    assert "deepseek-chat" in meta["models"]
    assert meta["slow_threshold_ms"] == 3000
    assert any(m["key"] == "agent" for m in meta["modes"])
    assert any(c["key"] == "api_keys" for c in meta["audit_categories"])

    sse_resp = await client.get("/api/v1/audit/events", headers=headers)
    assert sse_resp.status_code == 200, sse_resp.text
    assert "text/event-stream" in sse_resp.headers["content-type"]
    lines = [ln for ln in sse_resp.text.splitlines() if ln.startswith("data: ")]
    assert lines
    payload = json.loads(lines[0][6:])
    assert payload["event"] == "connected"


@pytest.mark.asyncio
async def test_traces_filters_sorting_pagination_and_stats(client: AsyncClient) -> None:
    headers = await _admin_headers(client)
    ids = await _seed_telemetry()

    all_resp = await client.get("/api/v1/audit/traces", headers=headers)
    assert all_resp.status_code == 200, all_resp.text
    data = all_resp.json()
    assert data["total"] == 4
    stats = data["stats"]
    assert stats["total"] == 4
    assert stats["ok_count"] == 2
    assert stats["error_count"] == 2
    assert stats["slow_count"] == 1
    assert stats["api_key_count"] == 1
    assert stats["total_tokens"] == 1770
    assert stats["p95_latency_ms"] >= 1100

    # Filter by tr-<id>
    by_id = await client.get(f"/api/v1/audit/traces?q={ids['t1_id']}", headers=headers)
    assert by_id.status_code == 200
    assert [i["id"] for i in by_id.json()["items"]] == [ids["t1_id"]]

    # Filter by mode, status, has_tools, min_latency_ms, days, request_id
    by_tools = await client.get("/api/v1/audit/traces?has_tools=true", headers=headers)
    assert [i["id"] for i in by_tools.json()["items"]] == [ids["t1_id"]]

    by_slow = await client.get("/api/v1/audit/traces?min_latency_ms=3000", headers=headers)
    assert [i["id"] for i in by_slow.json()["items"]] == [ids["t1_id"]]

    by_days = await client.get("/api/v1/audit/traces?days=7", headers=headers)
    assert by_days.json()["total"] == 2

    by_req = await client.get("/api/v1/audit/traces?request_id=req-api-002", headers=headers)
    assert [i["id"] for i in by_req.json()["items"]] == [ids["t2_id"]]

    by_err = await client.get("/api/v1/audit/traces?status=error&mode=openai", headers=headers)
    assert [i["id"] for i in by_err.json()["items"]] == [ids["t2_id"]]

    # Sorting & pagination
    by_lat = await client.get(
        "/api/v1/audit/traces?sort_by=latency_ms&sort_order=desc&page=1&page_size=2",
        headers=headers,
    )
    assert by_lat.json()["items"][0]["id"] == ids["t1_id"]
    assert len(by_lat.json()["items"]) == 2

    by_tok = await client.get(
        "/api/v1/audit/traces?sort_by=total_tokens&sort_order=desc",
        headers=headers,
    )
    assert by_tok.json()["items"][0]["id"] == ids["t2_id"]


@pytest.mark.asyncio
async def test_trace_detail_and_audit_detail_correlation(client: AsyncClient) -> None:
    headers = await _admin_headers(client)
    ids = await _seed_telemetry()

    tr_resp = await client.get(f"/api/v1/audit/traces/{ids['t1_id']}", headers=headers)
    assert tr_resp.status_code == 200, tr_resp.text
    tr_data = tr_resp.json()
    assert tr_data["conversation_title"] == "差旅规范咨询会话"
    assert tr_data["trace"]["response_preview"].startswith("一线城市")
    assert len(tr_data["trace"]["spans"]) == 2
    assert tr_data["trace"]["spans"][0]["name"] == "kb_search"
    assert tr_data["trace"]["sources"][0]["source"] == "2026差旅规范.pdf"
    assert [r["id"] for r in tr_data["related_traces"]] == [ids["t2_id"]]
    assert [a["id"] for a in tr_data["correlated_audits"]] == [ids["a1_id"]]

    au_resp = await client.get(f"/api/v1/audit/logs/{ids['a1_id']}", headers=headers)
    assert au_resp.status_code == 200, au_resp.text
    au_data = au_resp.json()
    assert au_data["log"]["risk"] == "high"
    assert au_data["log"]["category"] == "api_keys"
    assert au_data["log"]["action_label"] == "吊销 API 密钥"
    assert [t["id"] for t in au_data["correlated_traces"]] == [ids["t1_id"]]

    # Audit list filters & stats
    logs_resp = await client.get("/api/v1/audit/logs", headers=headers)
    assert logs_resp.status_code == 200
    stats = logs_resp.json()["stats"]
    assert stats["high_risk"] >= 1
    assert stats["medium_risk"] >= 1

    risk_resp = await client.get("/api/v1/audit/logs?risk=high&category=api_keys", headers=headers)
    assert [i["id"] for i in risk_resp.json()["items"]] == [ids["a1_id"]]

    q_resp = await client.get("/api/v1/audit/logs?q=测试吊销", headers=headers)
    assert [i["id"] for i in q_resp.json()["items"]] == [ids["a1_id"]]


@pytest.mark.asyncio
async def test_exports_csv_bom_and_jsonl(client: AsyncClient) -> None:
    headers = await _admin_headers(client)
    await _seed_telemetry()

    tr_csv = await client.get("/api/v1/audit/traces/export?fmt=csv&days=7", headers=headers)
    assert tr_csv.status_code == 200
    assert tr_csv.content.startswith(b"\xef\xbb\xbf")
    assert "国内出差住宿报销标准" in tr_csv.content.decode("utf-8-sig")

    tr_jsonl = await client.get("/api/v1/audit/traces/export?fmt=jsonl&days=7", headers=headers)
    assert tr_jsonl.status_code == 200
    rows = [json.loads(line) for line in tr_jsonl.text.strip().splitlines()]
    assert len(rows) == 2

    au_csv = await client.get("/api/v1/audit/logs/export?fmt=csv&risk=high", headers=headers)
    assert au_csv.status_code == 200
    assert au_csv.content.startswith(b"\xef\xbb\xbf")
    assert "apikey.revoke" in au_csv.content.decode("utf-8-sig")

    au_jsonl = await client.get("/api/v1/audit/logs/export?fmt=jsonl&risk=high", headers=headers)
    assert au_jsonl.status_code == 200
    au_rows = [json.loads(line) for line in au_jsonl.text.strip().splitlines()]
    assert any(r["action"] == "apikey.revoke" for r in au_rows)


@pytest.mark.asyncio
async def test_trace_to_eval_case_and_rbac(client: AsyncClient) -> None:
    admin_headers = await _admin_headers(client)
    ids = await _seed_telemetry()

    # Employee lacks audit.view & evals.manage
    emp_headers = await _create_user_headers(
        client, admin_headers, username="trace_emp", role="employee"
    )
    emp_resp = await client.post(
        f"/api/v1/audit/traces/{ids['t1_id']}/to-eval-case",
        json={"new_dataset_name": "不可创建"},
        headers=emp_headers,
    )
    assert emp_resp.status_code == 403

    # Admin with audit.view only lacks evals.manage
    audit_only_headers = await _create_user_headers(
        client,
        admin_headers,
        username="trace_auditor",
        role="admin",
        permissions=[PERM_AUDIT_VIEW],
    )
    aud_resp = await client.post(
        f"/api/v1/audit/traces/{ids['t1_id']}/to-eval-case",
        json={"new_dataset_name": "无评测权限"},
        headers=audit_only_headers,
    )
    assert aud_resp.status_code == 403

    # Super admin creates new dataset from trace
    create_resp = await client.post(
        f"/api/v1/audit/traces/{ids['t1_id']}/to-eval-case",
        json={"new_dataset_name": "线上回归集", "category": "差旅回归"},
        headers=admin_headers,
    )
    assert create_resp.status_code == 201, create_resp.text
    created = create_resp.json()
    assert created["created_dataset"] is True
    assert created["case_count"] == 1
    assert "国内出差住宿" in created["case"]["input"]

    # Append second trace to existing dataset
    append_resp = await client.post(
        f"/api/v1/audit/traces/{ids['t2_id']}/to-eval-case",
        json={"dataset_id": created["dataset_id"], "category": "异常修复"},
        headers=admin_headers,
    )
    assert append_resp.status_code == 201, append_resp.text
    appended = append_resp.json()
    assert appended["created_dataset"] is False
    assert appended["case_count"] == 2

    async with AsyncSessionLocal() as db:
        ds = (
            await db.execute(select(EvalDataset).where(EvalDataset.id == created["dataset_id"]))
        ).scalar_one()
        assert len(ds.cases) == 2


@pytest.mark.asyncio
async def test_audit_cleanup_permissions_validation_and_mandatory_audit(
    client: AsyncClient,
) -> None:
    admin_headers = await _admin_headers(client)
    ids = await _seed_telemetry()

    # Regular admin (even with audit.view) rejected -> 403
    auditor_headers = await _create_user_headers(
        client,
        admin_headers,
        username="cleanup_auditor",
        role="admin",
        permissions=[PERM_AUDIT_VIEW],
    )
    denied = await client.post(
        "/api/v1/audit/cleanup",
        json={"target": "both", "older_than_days": 30},
        headers=auditor_headers,
    )
    assert denied.status_code == 403

    # Validation: < 7 days rejected -> 422
    too_short = await client.post(
        "/api/v1/audit/cleanup",
        json={"target": "traces", "older_than_days": 3},
        headers=admin_headers,
    )
    assert too_short.status_code == 422

    # Clean only old error traces (>30d)
    clean_err = await client.post(
        "/api/v1/audit/cleanup",
        json={"target": "traces", "older_than_days": 30, "status_filter": "error_only"},
        headers=admin_headers,
    )
    assert clean_err.status_code == 200, clean_err.text
    assert clean_err.json()["deleted_traces"] == 1
    assert clean_err.json()["deleted_audits"] == 0

    # Clean remaining old rows (>30d, both)
    clean_both = await client.post(
        "/api/v1/audit/cleanup",
        json={"target": "both", "older_than_days": 30, "status_filter": "all"},
        headers=admin_headers,
    )
    assert clean_both.status_code == 200, clean_both.text
    assert clean_both.json()["deleted_traces"] == 1
    assert clean_both.json()["deleted_audits"] >= 1

    async with AsyncSessionLocal() as db:
        rem_traces = (await db.execute(select(LlmUsageLog))).scalars().all()
        rem_trace_ids = {f"tr-{r.id}" for r in rem_traces}
        assert ids["t1_id"] in rem_trace_ids
        assert ids["t2_id"] in rem_trace_ids
        assert len(rem_traces) == 2

        cleanup_audits = (
            await db.execute(select(AuditLog).where(AuditLog.action == "audit.cleanup"))
        ).scalars().all()
        assert len(cleanup_audits) == 2
