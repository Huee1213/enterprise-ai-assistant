"""Comprehensive tests for the enterprise Evaluations module."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.core.database import AsyncSessionLocal
from app.models.audit import AuditLog, LlmUsageLog
from app.models.platform import EvalRun
from app.services import eval_service
from tests.conftest import login_as


async def _admin_headers(client: AsyncClient) -> dict[str, str]:
    tok = await login_as(client)
    return {"Authorization": f"Bearer {tok['access_token']}"}


async def _employee_headers(client: AsyncClient, admin_headers: dict[str, str]) -> dict[str, str]:
    created = await client.post(
        "/api/v1/users",
        json={
            "username": "eval_viewer_emp",
            "password": "Password123!",
            "display_name": "普通员工",
            "role": "employee",
        },
        headers=admin_headers,
    )
    assert created.status_code in (200, 201), created.text
    tok = await login_as(client, "eval_viewer_emp", "Password123!")
    return {"Authorization": f"Bearer {tok['access_token']}"}


@pytest.mark.asyncio
async def test_eval_datasets_crud_import_generate_and_template(client: AsyncClient) -> None:
    headers = await _admin_headers(client)

    # Sample template static route (must not be shadowed by /{dataset_id})
    tpl_resp = await client.get("/api/v1/evals/datasets/sample-template", headers=headers)
    assert tpl_resp.status_code == 200, tpl_resp.text
    tpl = tpl_resp.json()
    assert len(tpl["cases"]) == 3

    # Create dataset with empty cases allowed (no silent default replacement)
    created_resp = await client.post(
        "/api/v1/evals/datasets",
        json={
            "name": "空评测集验证",
            "description": "验证创建与导入",
            "tags": ["制度", "回归"],
            "cases": [],
        },
        headers=headers,
    )
    assert created_resp.status_code == 201, created_resp.text
    ds_id = created_resp.json()["id"]
    assert created_resp.json()["case_count"] == 0
    assert created_resp.json()["tags"] == ["制度", "回归"]

    # Import CSV with UTF-8 BOM and Chinese headers (including 1 invalid line)
    csv_body = (
        "\ufeff分类,问题,参考答案,判定要点,标签\n"
        '制度问答,"一线城市住宿上限？","750 元/晚","包含金额","差旅,住宿"\n'
        '无效分类,"","无问题行","",""\n'
        '审批流,"4200 元需要 VP 吗？","无需 VP","5000 以下直审","审批"\n'
    )
    imp_csv = await client.post(
        f"/api/v1/evals/datasets/{ds_id}/import",
        json={"format": "csv", "content": csv_body, "mode": "append"},
        headers=headers,
    )
    assert imp_csv.status_code == 200, imp_csv.text
    assert imp_csv.json()["imported_count"] == 2
    assert imp_csv.json()["skipped_count"] == 1
    assert imp_csv.json()["dataset"]["case_count"] == 2

    # Import JSONL in replace mode
    jsonl_body = "\n".join(
        [
            json.dumps(
                {
                    "category": "拒答边界",
                    "input": "明年餐补会上涨吗？",
                    "expected": "当前无依据，建议咨询财务。",
                    "context_hint": "不可猜测",
                    "tags": ["拒答"],
                },
                ensure_ascii=False,
            ),
            "{broken-json",
        ]
    )
    imp_jsonl = await client.post(
        f"/api/v1/evals/datasets/{ds_id}/import",
        json={"format": "jsonl", "content": jsonl_body, "mode": "replace"},
        headers=headers,
    )
    assert imp_jsonl.status_code == 200, imp_jsonl.text
    assert imp_jsonl.json()["imported_count"] == 1
    assert imp_jsonl.json()["skipped_count"] == 1
    assert imp_jsonl.json()["dataset"]["case_count"] == 1

    # Update dataset
    upd = await client.put(
        f"/api/v1/evals/datasets/{ds_id}",
        json={"name": "已更新评测集", "tags": ["合规"]},
        headers=headers,
    )
    assert upd.status_code == 200
    assert upd.json()["name"] == "已更新评测集"
    assert upd.json()["tags"] == ["合规"]

    # Duplicate dataset
    dup = await client.post(f"/api/v1/evals/datasets/{ds_id}/duplicate", headers=headers)
    assert dup.status_code == 201
    dup_id = dup.json()["id"]
    assert "副本" in dup.json()["name"]
    assert dup.json()["case_count"] == 1

    # Filter list by keyword & tag
    filtered = await client.get("/api/v1/evals/datasets?q=已更新&tag=合规", headers=headers)
    assert filtered.status_code == 200
    assert any(item["id"] == ds_id for item in filtered.json()["items"])

    # AI generate validation (empty topic & kb_ids -> 400)
    bad_gen = await client.post(
        "/api/v1/evals/datasets/generate-cases",
        json={"topic": "", "kb_ids": [], "count": 3},
        headers=headers,
    )
    assert bad_gen.status_code == 400

    # AI generate simulated mode (testing=True)
    ok_gen = await client.post(
        "/api/v1/evals/datasets/generate-cases",
        json={"topic": "采购审批阈值", "count": 3, "categories": ["金额标准", "拒答边界"]},
        headers=headers,
    )
    assert ok_gen.status_code == 200, ok_gen.text
    gen_data = ok_gen.json()
    assert len(gen_data["cases"]) == 3
    assert gen_data["mode"] == "simulated"

    # Delete cloned dataset & source dataset
    assert (await client.delete(f"/api/v1/evals/datasets/{dup_id}", headers=headers)).status_code == 200
    assert (await client.delete(f"/api/v1/evals/datasets/{ds_id}", headers=headers)).status_code == 200

    # Verify audit records exist
    async with AsyncSessionLocal() as db:
        actions = set(
            (
                await db.execute(
                    select(AuditLog.action).where(AuditLog.action.like("eval.dataset.%"))
                )
            )
            .scalars()
            .all()
        )
        assert {
            "eval.dataset.create",
            "eval.dataset.import",
            "eval.dataset.update",
            "eval.dataset.duplicate",
            "eval.dataset.delete",
        }.issubset(actions)


@pytest.mark.asyncio
async def test_eval_prompt_versions_agent_and_rag_sources(client: AsyncClient) -> None:
    headers = await _admin_headers(client)

    # Create KB and upload a searchable document
    kb_resp = await client.post(
        "/api/v1/knowledge/bases",
        json={"name": "评测差旅知识库", "visibility": "public"},
        headers=headers,
    )
    assert kb_resp.status_code == 201
    kb_id = kb_resp.json()["id"]

    upload = await client.post(
        f"/api/v1/knowledge/bases/{kb_id}/documents/upload",
        files={
            "file": (
                "policy_eval.txt",
                "一线城市出差住宿上限为 750 元每晚，电子发票自动验真无需上传截图。".encode(),
                "text/plain",
            )
        },
        headers=headers,
    )
    assert upload.status_code == 202

    # Create Prompt with published v1
    p_resp = await client.post(
        "/api/v1/prompts",
        json={
            "name": "评测提示词",
            "system_message": "你是企业制度助手，请严格依据制度回答 {{dept}} 的问题。",
            "variable_values": {"dept": "财务部"},
        },
        headers=headers,
    )
    assert p_resp.status_code == 201
    prompt_id = p_resp.json()["id"]
    pub = await client.post(
        f"/api/v1/prompts/{prompt_id}/publish", json={"note": "v1 发布"}, headers=headers
    )
    assert pub.status_code == 200
    assert pub.json()["current_version"] == 1

    # Create AgentProfile
    ag_resp = await client.post(
        "/api/v1/agents",
        json={
            "name": "制度检索专员",
            "model": "gpt-4o-mini",
            "kb_ids": [kb_id],
            "retrieval_mode": "keyword",
            "top_k": 3,
        },
        headers=headers,
    )
    assert ag_resp.status_code == 201
    agent_id = ag_resp.json()["id"]

    # Create dataset referencing the KB
    ds_resp = await client.post(
        "/api/v1/evals/datasets",
        json={
            "name": "RAG 策略对比集",
            "default_kb_ids": [kb_id],
            "cases": [
                {
                    "category": "住宿标准",
                    "input": "一线城市出差住宿上限是多少",
                    "expected": "750 元/晚",
                }
            ],
        },
        headers=headers,
    )
    assert ds_resp.status_code == 201
    ds_id = ds_resp.json()["id"]

    # Run evaluation comparing Prompt v1 (no RAG) vs AgentProfile (keyword RAG)
    run_resp = await client.post(
        "/api/v1/evals/runs",
        json={
            "name": "Prompt v1 vs Agent RAG",
            "dataset_id": ds_id,
            "baseline_label": "Prompt v1",
            "candidate_label": "Agent RAG",
            "baseline_config": {
                "target_type": "prompt",
                "prompt_id": prompt_id,
                "prompt_version": 1,
                "retrieval_mode": "none",
            },
            "candidate_config": {
                "target_type": "agent",
                "agent_id": agent_id,
                "kb_ids": [kb_id],
                "retrieval_mode": "keyword",
                "top_k": 3,
                "use_rerank": False,
            },
            "judge_config": {"pass_threshold": 80, "concurrency": 2},
        },
        headers=headers,
    )
    assert run_resp.status_code == 201, run_resp.text
    run_data = run_resp.json()
    assert run_data["status"] == "completed"
    assert run_data["execution_mode"] == "simulated"
    assert run_data["baseline_config"]["prompt_version"] == 1
    assert "财务部" in run_data["baseline_config"]["system_prompt"]
    assert run_data["candidate_config"]["agent_name"] == "制度检索专员"
    assert run_data["cases"][0]["sources_a"] == []
    assert len(run_data["cases"][0]["sources_b"]) >= 1

    # Verify dataset list reflects run_count
    ds_list = (await client.get("/api/v1/evals/datasets", headers=headers)).json()["items"]
    matched_ds = next(d for d in ds_list if d["id"] == ds_id)
    assert matched_ds["run_count"] == 1


@pytest.mark.asyncio
async def test_live_eval_swap_pass_threshold_and_no_fake_scores(client: AsyncClient) -> None:
    headers = await _admin_headers(client)

    ds_resp = await client.post(
        "/api/v1/evals/datasets",
        json={
            "name": "在线实测防假分评测集",
            "cases": [
                {"category": "边界", "input": "问题一", "expected": "答案一"},
                {"category": "边界", "input": "问题二", "expected": "答案二"},
            ],
        },
        headers=headers,
    )
    assert ds_resp.status_code == 201
    ds_id = ds_resp.json()["id"]

    # 1. Mock live LLM success with swapped position on idx=1
    class FakeLlm:
        async def ainvoke(self, messages):
            sys_msg = str(messages[0].content)
            human_msg = str(messages[1].content)
            if "评测裁判" in sys_msg:
                if "score_1" in sys_msg:
                    # Swapped: position 1 = candidate(B)=92, position 2 = baseline(A)=60
                    return SimpleNamespace(
                        content=json.dumps(
                            {
                                "score_1": 92,
                                "score_2": 60,
                                "groundedness_1": 95,
                                "groundedness_2": 58,
                                "rationale": "位置交换测试：回答1更准确",
                                "axes": {
                                    "accuracy_1": 94,
                                    "accuracy_2": 60,
                                    "citation_1": 90,
                                    "citation_2": 55,
                                    "boundary_1": 92,
                                    "boundary_2": 62,
                                    "structure_1": 91,
                                    "structure_2": 64,
                                    "conciseness_1": 89,
                                    "conciseness_2": 70,
                                },
                            },
                            ensure_ascii=False,
                        ),
                        usage_metadata={"input_tokens": 50, "output_tokens": 40},
                    )
                # Non-swapped: baseline(A)=85 (>=80 pass), candidate(B)=70 (<80 fail)
                return SimpleNamespace(
                    content=json.dumps(
                        {
                            "score_a": 85,
                            "score_b": 70,
                            "groundedness_a": 86,
                            "groundedness_b": 68,
                            "rationale": "基线更准确",
                            "axes": {
                                "accuracy_a": 85,
                                "accuracy_b": 70,
                                "citation_a": 84,
                                "citation_b": 68,
                                "boundary_a": 85,
                                "boundary_b": 70,
                                "structure_a": 86,
                                "structure_b": 72,
                                "conciseness_a": 85,
                                "conciseness_b": 70,
                            },
                        },
                        ensure_ascii=False,
                    ),
                    usage_metadata={"input_tokens": 50, "output_tokens": 40},
                )
            return SimpleNamespace(
                content=f"回复：{human_msg}",
                usage_metadata={"input_tokens": 20, "output_tokens": 15},
            )

    async with AsyncSessionLocal() as db:
        run = await eval_service.create_eval_run(
            db,
            name="在线位置去偏实测",
            dataset_id=ds_id,
            judge_config={"pass_threshold": 80, "concurrency": 1, "swap_positions": True},
            user={"user_id": None, "username": "admin", "role": "super_admin"},
        )
        run.execution_mode = "live"
        await db.commit()
        run_id = run.id

    with patch("app.services.eval_service.build_chat_model", return_value=FakeLlm()):
        res = await eval_service.execute_eval_run(run_id, username="admin")

    assert res["status"] == "completed"
    # Verify pass_rate (1/2 = 50% each) separated from avg_score (A: (85+60)/2=72, B: (70+92)/2=81)
    assert res["pass_rate_a"] == 50
    assert res["pass_rate_b"] == 50
    assert res["avg_score_a"] == 72
    assert res["avg_score_b"] == 81
    assert res["cases"][1]["swapped_position"] is True
    assert res["cases"][1]["score_b"] == 92
    assert res["cases"][1]["score_a"] == 60
    assert res["summary"]["total_prompt_tokens"] > 0

    async with AsyncSessionLocal() as db:
        usage_rows = (
            await db.execute(select(LlmUsageLog).where(LlmUsageLog.mode == "eval"))
        ).scalars().all()
        assert len(usage_rows) >= 2

    # 2. Core anti-fake-score assertion: live failure MUST NOT return fabricated high scores
    class FailingLlm:
        async def ainvoke(self, _messages):
            raise RuntimeError("Upstream 503 service unavailable")

    async with AsyncSessionLocal() as db:
        fail_run = await eval_service.create_eval_run(
            db,
            name="在线故障防假分",
            dataset_id=ds_id,
            judge_config={"pass_threshold": 80, "concurrency": 1},
            user={"user_id": None, "username": "admin", "role": "super_admin"},
        )
        fail_run.execution_mode = "live"
        await db.commit()
        fail_run_id = fail_run.id

    with patch("app.services.eval_service.build_chat_model", return_value=FailingLlm()):
        fail_res = await eval_service.execute_eval_run(fail_run_id, username="admin")

    assert fail_res["status"] == "failed"
    assert fail_res["avg_score_a"] == 0
    assert fail_res["avg_score_b"] == 0
    assert fail_res["summary"]["failed_cases"] == 2
    assert all(c["status"] == "failed" and c["winner"] == "error" for c in fail_res["cases"])

    # 3. Retry failed cases via API with recovered LLM
    with patch("app.services.eval_service.build_chat_model", return_value=FakeLlm()):
        retry_resp = await client.post(
            f"/api/v1/evals/runs/{fail_run_id}/rerun",
            json={"mode": "retry_failed"},
            headers=headers,
        )
    assert retry_resp.status_code == 200, retry_resp.text
    assert retry_resp.json()["status"] == "completed"
    assert retry_resp.json()["summary"]["failed_cases"] == 0


@pytest.mark.asyncio
async def test_human_review_export_cancel_sse_and_rbac(client: AsyncClient) -> None:
    admin_headers = await _admin_headers(client)
    emp_headers = await _employee_headers(client, admin_headers)

    # RBAC check: employee without evals.manage gets 403
    assert (await client.get("/api/v1/evals/datasets", headers=emp_headers)).status_code == 403
    assert (await client.get("/api/v1/evals/runs", headers=emp_headers)).status_code == 403

    # Create a dataset with formula-injection test case and run eval
    ds_resp = await client.post(
        "/api/v1/evals/datasets",
        json={
            "name": "复核与导出测试集",
            "cases": [
                {
                    "category": "公式测试",
                    "input": "=SUM(1,2) 风险测试",
                    "expected": "安全转义",
                }
            ],
        },
        headers=admin_headers,
    )
    assert ds_resp.status_code == 201
    ds_id = ds_resp.json()["id"]

    run_resp = await client.post(
        "/api/v1/evals/runs",
        json={"name": "复核报告", "dataset_id": ds_id},
        headers=admin_headers,
    )
    assert run_resp.status_code == 201
    run_id = run_resp.json()["id"]
    case_id = run_resp.json()["cases"][0]["id"]
    orig_score_a = run_resp.json()["cases"][0]["judge_score_a"]

    # SSE stream emits initial progress and done for completed run
    sse_resp = await client.get(f"/api/v1/evals/runs/{run_id}/events", headers=admin_headers)
    assert sse_resp.status_code == 200
    assert '"event": "progress"' in sse_resp.text
    assert '"event": "done"' in sse_resp.text

    # Human review override -> recomputes avg_score / pass_rate / summary
    rev_resp = await client.patch(
        f"/api/v1/evals/runs/{run_id}/cases/{case_id}/review",
        json={"score_a": 95, "score_b": 40, "winner": "baseline", "note": "基线更准确"},
        headers=admin_headers,
    )
    assert rev_resp.status_code == 200, rev_resp.text
    reviewed = rev_resp.json()
    assert reviewed["avg_score_a"] == 95
    assert reviewed["avg_score_b"] == 40
    assert reviewed["pass_rate_a"] == 100
    assert reviewed["pass_rate_b"] == 0
    assert reviewed["summary"]["reviewed_cases"] == 1
    assert reviewed["summary"]["wins_a"] == 1

    # Export markdown, csv (with formula escaping), json
    md_resp = await client.get(
        f"/api/v1/evals/runs/{run_id}/export?format=markdown", headers=admin_headers
    )
    assert md_resp.status_code == 200
    assert "基线更准确" in md_resp.text

    csv_resp = await client.get(
        f"/api/v1/evals/runs/{run_id}/export?format=csv", headers=admin_headers
    )
    assert csv_resp.status_code == 200
    assert csv_resp.text.startswith("\ufeff")
    assert "'=SUM(1,2)" in csv_resp.text

    json_resp = await client.get(
        f"/api/v1/evals/runs/{run_id}/export?format=json", headers=admin_headers
    )
    assert json_resp.status_code == 200
    assert json_resp.json()["id"] == run_id

    # Clear human review -> restores AI judge score
    clear_resp = await client.patch(
        f"/api/v1/evals/runs/{run_id}/cases/{case_id}/review",
        json={"clear": True},
        headers=admin_headers,
    )
    assert clear_resp.status_code == 200
    assert clear_resp.json()["cases"][0]["score_a"] == orig_score_a
    assert clear_resp.json()["summary"]["reviewed_cases"] == 0

    # Clone rerun
    clone_resp = await client.post(
        f"/api/v1/evals/runs/{run_id}/rerun",
        json={"mode": "clone", "name": "复核报告克隆"},
        headers=admin_headers,
    )
    assert clone_resp.status_code == 200
    assert clone_resp.json()["id"] != run_id
    assert clone_resp.json()["name"] == "复核报告克隆"

    # Cancel a queued run
    async with AsyncSessionLocal() as db:
        q_run = EvalRun(id="queued-cancel-test", name="待取消任务", status="queued")
        db.add(q_run)
        await db.commit()
    cancel_resp = await client.post(
        "/api/v1/evals/runs/queued-cancel-test/cancel", headers=admin_headers
    )
    assert cancel_resp.status_code == 200
    assert cancel_resp.json()["status"] == "cancelled"
