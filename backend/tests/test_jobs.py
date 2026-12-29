"""Comprehensive tests for the enterprise Background Jobs (Batches) module."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core.database import AsyncSessionLocal
from app.core.redis import redis_manager
from app.models.audit import AuditLog
from app.models.platform import BackgroundJob, EvalRun
from tests.conftest import login_as


async def _admin_headers(client: AsyncClient) -> dict[str, str]:
    tok = await login_as(client)
    return {"Authorization": f"Bearer {tok['access_token']}"}


async def _user_with_perms(
    client: AsyncClient,
    admin_headers: dict[str, str],
    username: str,
    role: str,
    permissions: list[str],
) -> dict[str, str]:
    resp = await client.post(
        "/api/v1/users",
        json={
            "username": username,
            "password": "Password123!",
            "display_name": username,
            "role": role,
            "permissions": permissions,
        },
        headers=admin_headers,
    )
    assert resp.status_code in (200, 201), resp.text
    tok = await login_as(client, username, "Password123!")
    return {"Authorization": f"Bearer {tok['access_token']}"}


@pytest.mark.asyncio
async def test_jobs_filter_pagination_stats_and_worker_diagnostics(client: AsyncClient) -> None:
    headers = await _admin_headers(client)
    now = datetime.now(UTC)

    async with AsyncSessionLocal() as db:
        db.add_all(
            [
                BackgroundJob(
                    id="job-stat-1",
                    job_type="doc_ingest",
                    name="员工手册.pdf 解析",
                    status="completed",
                    progress=100,
                    processed=10,
                    total=10,
                    triggered_by="alice",
                    started_at=now - timedelta(seconds=20),
                    finished_at=now - timedelta(seconds=10),
                ),
                BackgroundJob(
                    id="job-stat-2",
                    job_type="eval_run",
                    name="季度评测回归",
                    status="failed",
                    progress=40,
                    processed=2,
                    total=5,
                    triggered_by="bob",
                    error_message="Timeout connecting upstream",
                ),
                BackgroundJob(
                    id="job-stat-3",
                    job_type="doc_ingest",
                    name="卡死解析任务",
                    status="running",
                    progress=30,
                    processed=3,
                    total=10,
                    triggered_by="carol",
                    started_at=now - timedelta(minutes=25),
                    updated_at=now - timedelta(minutes=25),
                ),
                BackgroundJob(
                    id="job-stat-4",
                    job_type="embedding_reindex",
                    name="排队中重索引",
                    status="queued",
                    progress=0,
                    triggered_by="dave",
                ),
            ]
        )
        await db.commit()

    # Global list + stats
    resp = await client.get("/api/v1/jobs?page=1&page_size=2", headers=headers)
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["total"] >= 4
    assert len(data["items"]) == 2
    assert data["stats"]["completed"] >= 1
    assert data["stats"]["failed"] >= 1
    assert data["stats"]["active"] >= 2
    assert data["stats"]["by_type"]["doc_ingest"] >= 2

    # Filter active (queued + running)
    act = await client.get("/api/v1/jobs?status=active", headers=headers)
    assert act.status_code == 200
    assert all(j["status"] in ("queued", "running") for j in act.json()["items"])

    # Filter by job_type + keyword search
    q_resp = await client.get("/api/v1/jobs?job_type=eval_run&q=Upstream", headers=headers)
    assert q_resp.status_code == 200
    assert len(q_resp.json()["items"]) == 1
    assert q_resp.json()["items"][0]["id"] == "job-stat-2"

    # Worker node heartbeat diagnostics (including stale_running_count detection)
    await redis_manager.set_worker_node_heartbeat(
        "worker-test-101",
        {
            "service": "taskiq-worker",
            "hostname": "node-a",
            "pid": 101,
            "uptime_seconds": 120,
            "active_tasks": 1,
            "completed_tasks": 5,
            "failed_tasks": 1,
        },
        ttl=60,
    )
    diag = await client.get("/api/v1/jobs/workers", headers=headers)
    assert diag.status_code == 200, diag.text
    d_json = diag.json()
    assert d_json["worker_alive"] is True
    assert d_json["stale_running_count"] >= 1
    assert any(n["node_id"] == "worker-test-101" for n in d_json["nodes"])


@pytest.mark.asyncio
async def test_jobs_retry_batch_cancel_cleanup_and_sse(client: AsyncClient) -> None:
    headers = await _admin_headers(client)

    async with AsyncSessionLocal() as db:
        db.add(EvalRun(id="eval-cancel-1", name="待联动取消评测", status="queued"))
        db.add_all(
            [
                BackgroundJob(
                    id="job-eval-cancel",
                    job_type="eval_run",
                    name="评测任务 · 待取消",
                    status="queued",
                    target_id="eval-cancel-1",
                ),
                BackgroundJob(
                    id="job-fail-a",
                    job_type="custom",
                    name="失败任务 A",
                    status="failed",
                    error_message="boom",
                ),
                BackgroundJob(
                    id="job-running-lock",
                    job_type="custom",
                    name="运行中锁定任务",
                    status="running",
                ),
            ]
        )
        await db.commit()

    # SSE stream emits connected frame and closes cleanly in testing mode
    sse = await client.get("/api/v1/jobs/events", headers=headers)
    assert sse.status_code == 200
    assert '"event": "connected"' in sse.text

    # Cancel queued eval_run job cascades to EvalRun
    c_resp = await client.post(
        "/api/v1/jobs/job-eval-cancel/cancel", json={"force": False}, headers=headers
    )
    assert c_resp.status_code == 200, c_resp.text
    assert c_resp.json()["status"] == "cancelled"
    async with AsyncSessionLocal() as db:
        ev = (
            await db.execute(select(EvalRun).where(EvalRun.id == "eval-cancel-1"))
        ).scalar_one_or_none()
        assert ev is not None and ev.status == "cancelled"

    # Running job cannot be deleted directly
    del_blocked = await client.delete("/api/v1/jobs/job-running-lock", headers=headers)
    assert del_blocked.status_code == 400

    # Force cancel running job succeeds
    fc_resp = await client.post(
        "/api/v1/jobs/job-running-lock/cancel", json={"force": True}, headers=headers
    )
    assert fc_resp.status_code == 200
    assert fc_resp.json()["status"] == "cancelled"

    # Single retry increments retry_count and completes
    r_resp = await client.post("/api/v1/jobs/job-fail-a/retry", headers=headers)
    assert r_resp.status_code == 200
    assert r_resp.json()["retry_count"] == 1
    assert r_resp.json()["status"] == "completed"

    # Create another failed job and batch-retry all failed
    async with AsyncSessionLocal() as db:
        db.add(BackgroundJob(id="job-fail-b", job_type="custom", name="失败任务 B", status="failed"))
        await db.commit()
    br_resp = await client.post(
        "/api/v1/jobs/batch-retry", json={"retry_all_failed": True}, headers=headers
    )
    assert br_resp.status_code == 200
    assert br_resp.json()["retried_count"] >= 1

    # Delete & cleanup terminal jobs
    d_ok = await client.delete("/api/v1/jobs/job-fail-a", headers=headers)
    assert d_ok.status_code == 200
    cl_resp = await client.post(
        "/api/v1/jobs/cleanup",
        json={"job_ids": ["job-fail-b", "job-running-lock", "job-eval-cancel"]},
        headers=headers,
    )
    assert cl_resp.status_code == 200
    assert cl_resp.json()["deleted_count"] == 3

    # Verify audit records exist
    async with AsyncSessionLocal() as db:
        actions = set(
            (await db.execute(select(AuditLog.action).where(AuditLog.action.like("job.%"))))
            .scalars()
            .all()
        )
        assert {"job.retry", "job.batch_retry", "job.cancel", "job.delete", "job.cleanup"}.issubset(
            actions
        )


@pytest.mark.asyncio
async def test_jobs_reindex_rbac_and_doc_uploader_tracking(client: AsyncClient) -> None:
    admin_headers = await _admin_headers(client)
    batches_only_headers = await _user_with_perms(
        client, admin_headers, "batches_only_admin", "admin", ["batches.view"]
    )
    emp_headers = await _user_with_perms(client, admin_headers, "jobs_emp", "employee", [])

    # Employee without batches.view gets 403
    assert (await client.get("/api/v1/jobs", headers=emp_headers)).status_code == 403

    # User with batches.view but without agent.config gets 403 on global reindex
    assert (await client.post("/api/v1/jobs/reindex", headers=batches_only_headers)).status_code == 403

    # Super admin triggers reindex -> 201 job returned (completed when 0 chunks)
    rx = await client.post("/api/v1/jobs/reindex", headers=admin_headers)
    assert rx.status_code == 201, rx.text
    assert rx.json()["job_type"] == "embedding_reindex"

    # Upload a document and verify triggered_by records real uploader & 50% stage log
    kb = (
        await client.post(
            "/api/v1/knowledge/bases",
            json={"name": "任务追踪知识库", "visibility": "public"},
            headers=admin_headers,
        )
    ).json()
    up = await client.post(
        f"/api/v1/knowledge/bases/{kb['id']}/documents/upload",
        files={"file": ("job_trace.txt", "测试文档切分与触发人追踪内容。".encode(), "text/plain")},
        headers=admin_headers,
    )
    assert up.status_code == 202
    doc_id = up.json()["id"]

    job_resp = await client.get(f"/api/v1/jobs/doc-{doc_id[:8]}", headers=admin_headers)
    assert job_resp.status_code == 200, job_resp.text
    job = job_resp.json()
    assert job["status"] == "completed"
    assert job["triggered_by"] and job["triggered_by"] != "系统"
    assert job["metadata"]["kb_name"] == "任务追踪知识库"
    assert any("开始向量化" in line for line in job["logs"])
