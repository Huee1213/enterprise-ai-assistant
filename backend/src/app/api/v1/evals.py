"""Evaluation datasets, import/export, AI generation, A/B eval runs, SSE progress, and human review routes."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncGenerator
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response, StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_permission
from app.core.config import settings
from app.core.database import get_db
from app.core.permissions import PERM_EVALS_MANAGE
from app.core.redis import EVAL_PROGRESS_CHANNEL_PREFIX, redis_manager
from app.schemas import (
    EvalCaseReviewRequest,
    EvalDatasetCreate,
    EvalDatasetGenerateRequest,
    EvalDatasetImportRequest,
    EvalDatasetUpdate,
    EvalRunCreate,
    EvalRunRerunRequest,
)
from app.services import audit_service, eval_service
from app.workers.tasks import run_eval_job_task

router = APIRouter(prefix="/evals", tags=["Evaluations"])

# Keep strong references to fallback in-process background tasks so GC does not cancel them
_bg_eval_tasks: set[asyncio.Task[Any]] = set()


def _sse(event: str, data: Any) -> str:
    return f"data: {json.dumps({'event': event, 'data': data}, ensure_ascii=False)}\n\n"


async def _dispatch_eval_run(
    run_id: str,
    *,
    user_id: str | None,
    username: str | None,
    failed_only: bool = False,
) -> dict[str, Any] | None:
    if settings.taskiq_inmemory or settings.testing:
        return await eval_service.execute_eval_run(
            run_id,
            user_id=user_id,
            username=username,
            failed_only=failed_only,
        )
    heartbeat = await redis_manager.get_worker_heartbeat()
    if heartbeat:
        try:
            await run_eval_job_task.kiq(run_id, user_id, username, failed_only)
            return None
        except Exception:
            pass

    task = asyncio.create_task(
        eval_service.execute_eval_run(
            run_id,
            user_id=user_id,
            username=username,
            failed_only=failed_only,
        )
    )
    _bg_eval_tasks.add(task)
    task.add_done_callback(_bg_eval_tasks.discard)
    return None


# ── Datasets (static routes MUST precede /{dataset_id}) ───────────────────


@router.get("/datasets/sample-template")
async def get_sample_template(
    _admin: dict[str, Any] = Depends(require_permission(PERM_EVALS_MANAGE)),
):
    return eval_service.get_sample_template()


@router.post("/datasets/generate-cases")
async def generate_dataset_cases(
    body: EvalDatasetGenerateRequest,
    user: dict[str, Any] = Depends(require_permission(PERM_EVALS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    return await eval_service.generate_dataset_cases(
        db,
        topic=body.topic,
        kb_ids=body.kb_ids,
        count=body.count,
        categories=body.categories,
        user=user,
    )


@router.get("/datasets")
async def list_datasets(
    q: str = Query(""),
    tag: str = Query(""),
    _admin: dict[str, Any] = Depends(require_permission(PERM_EVALS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    return {"items": await eval_service.list_datasets(db, q=q, tag=tag)}


@router.post("/datasets", status_code=201)
async def create_dataset(
    body: EvalDatasetCreate,
    request: Request,
    user: dict[str, Any] = Depends(require_permission(PERM_EVALS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    created = await eval_service.create_dataset(
        db,
        name=body.name,
        description=body.description,
        tags=body.tags,
        default_kb_ids=body.default_kb_ids,
        cases=body.cases,
        user=user,
    )
    await audit_service.record_audit(
        db,
        action="eval.dataset.create",
        user=user,
        resource_type="eval_dataset",
        resource_id=created["id"],
        detail={"name": created["name"], "case_count": created["case_count"]},
        request=request,
    )
    return created


@router.get("/datasets/{dataset_id}")
async def get_dataset(
    dataset_id: str,
    _admin: dict[str, Any] = Depends(require_permission(PERM_EVALS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    return await eval_service.get_dataset(db, dataset_id)


@router.put("/datasets/{dataset_id}")
async def update_dataset(
    dataset_id: str,
    body: EvalDatasetUpdate,
    request: Request,
    user: dict[str, Any] = Depends(require_permission(PERM_EVALS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    updated = await eval_service.update_dataset(
        db, dataset_id, body.model_dump(exclude_none=True)
    )
    await audit_service.record_audit(
        db,
        action="eval.dataset.update",
        user=user,
        resource_type="eval_dataset",
        resource_id=dataset_id,
        detail={"name": updated["name"], "case_count": updated["case_count"]},
        request=request,
    )
    return updated


@router.post("/datasets/{dataset_id}/duplicate", status_code=201)
async def duplicate_dataset(
    dataset_id: str,
    request: Request,
    user: dict[str, Any] = Depends(require_permission(PERM_EVALS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    cloned = await eval_service.duplicate_dataset(db, dataset_id, user=user)
    await audit_service.record_audit(
        db,
        action="eval.dataset.duplicate",
        user=user,
        resource_type="eval_dataset",
        resource_id=cloned["id"],
        detail={"source_id": dataset_id, "name": cloned["name"]},
        request=request,
    )
    return cloned


@router.post("/datasets/{dataset_id}/import")
async def import_dataset_cases(
    dataset_id: str,
    body: EvalDatasetImportRequest,
    request: Request,
    user: dict[str, Any] = Depends(require_permission(PERM_EVALS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    res = await eval_service.import_dataset_cases(
        db,
        dataset_id,
        fmt=body.format,
        content=body.content,
        mode=body.mode,
    )
    await audit_service.record_audit(
        db,
        action="eval.dataset.import",
        user=user,
        resource_type="eval_dataset",
        resource_id=dataset_id,
        detail={
            "format": body.format,
            "mode": body.mode,
            "imported_count": res["imported_count"],
            "skipped_count": res["skipped_count"],
        },
        request=request,
    )
    return res


@router.delete("/datasets/{dataset_id}")
async def delete_dataset(
    dataset_id: str,
    request: Request,
    user: dict[str, Any] = Depends(require_permission(PERM_EVALS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    await eval_service.delete_dataset(db, dataset_id)
    await audit_service.record_audit(
        db,
        action="eval.dataset.delete",
        user=user,
        resource_type="eval_dataset",
        resource_id=dataset_id,
        request=request,
    )
    return {"status": "deleted"}


# ── Eval Runs ─────────────────────────────────────────────────────────────


@router.get("/runs")
async def list_runs(
    dataset_id: str = Query(""),
    _admin: dict[str, Any] = Depends(require_permission(PERM_EVALS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    return {"items": await eval_service.list_eval_runs(db, dataset_id=dataset_id)}


@router.get("/runs/{run_id}")
async def get_run(
    run_id: str,
    _admin: dict[str, Any] = Depends(require_permission(PERM_EVALS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    return await eval_service.get_eval_run(db, run_id)


@router.post("/runs", status_code=201)
async def create_run(
    body: EvalRunCreate,
    request: Request,
    user: dict[str, Any] = Depends(require_permission(PERM_EVALS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    run = await eval_service.create_eval_run(
        db,
        name=body.name,
        dataset_id=body.dataset_id,
        dataset_name=body.dataset_name,
        baseline_label=body.baseline_label,
        candidate_label=body.candidate_label,
        baseline_prompt_id=body.baseline_prompt_id,
        candidate_prompt_id=body.candidate_prompt_id,
        baseline_config=body.baseline_config.model_dump() if body.baseline_config else None,
        candidate_config=body.candidate_config.model_dump() if body.candidate_config else None,
        judge_config=body.judge_config.model_dump() if body.judge_config else None,
        allow_simulated=body.allow_simulated,
        user=user,
    )
    await audit_service.record_audit(
        db,
        action="eval.run.create",
        user=user,
        resource_type="eval_run",
        resource_id=run.id,
        detail={
            "name": run.name,
            "dataset_id": run.dataset_id,
            "execution_mode": run.execution_mode,
        },
        request=request,
    )
    finished = await _dispatch_eval_run(
        run.id,
        user_id=user.get("user_id"),
        username=user.get("username"),
    )
    if finished is not None:
        return finished
    return await eval_service.get_eval_run(db, run.id)


@router.get("/runs/{run_id}/events")
async def stream_run_events(
    run_id: str,
    _admin: dict[str, Any] = Depends(require_permission(PERM_EVALS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    run_data = await eval_service.get_eval_run(db, run_id)

    async def _gen() -> AsyncGenerator[str, None]:
        initial = {
            "run_id": run_data["id"],
            "status": run_data["status"],
            "execution_mode": run_data["execution_mode"],
            "progress": run_data["progress"],
            "processed_cases": run_data["processed_cases"],
            "total_cases": run_data["total_cases"],
            "pass_rate_a": run_data["pass_rate_a"],
            "pass_rate_b": run_data["pass_rate_b"],
            "avg_score_a": run_data["avg_score_a"],
            "avg_score_b": run_data["avg_score_b"],
            "error_message": run_data["error_message"],
            "done": run_data["status"]
            in ("completed", "failed", "partial_failed", "cancelled"),
        }
        yield _sse("progress", initial)
        if initial["done"]:
            yield _sse("done", initial)
            return

        channel = f"{EVAL_PROGRESS_CHANNEL_PREFIX}{run_id}"
        max_ticks = 300
        ticks = 0
        async for msg in redis_manager.subscribe_json(channel, timeout=1.0):
            ticks += 1
            if msg:
                yield _sse("progress", msg)
                if msg.get("done") or msg.get("status") in (
                    "completed",
                    "failed",
                    "partial_failed",
                    "cancelled",
                ):
                    yield _sse("done", msg)
                    return
            if ticks >= max_ticks:
                return

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/runs/{run_id}/rerun")
async def rerun_eval(
    run_id: str,
    body: EvalRunRerunRequest,
    request: Request,
    user: dict[str, Any] = Depends(require_permission(PERM_EVALS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    target_run, failed_only = await eval_service.rerun_eval_run(
        db,
        run_id,
        mode=body.mode,
        name=body.name,
        user=user,
    )
    await audit_service.record_audit(
        db,
        action="eval.run.rerun",
        user=user,
        resource_type="eval_run",
        resource_id=target_run.id,
        detail={"source_run_id": run_id, "mode": body.mode},
        request=request,
    )
    finished = await _dispatch_eval_run(
        target_run.id,
        user_id=user.get("user_id"),
        username=user.get("username"),
        failed_only=failed_only,
    )
    if finished is not None:
        return finished
    return await eval_service.get_eval_run(db, target_run.id)


@router.post("/runs/{run_id}/cancel")
async def cancel_run(
    run_id: str,
    request: Request,
    user: dict[str, Any] = Depends(require_permission(PERM_EVALS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    res = await eval_service.cancel_eval_run(db, run_id)
    await audit_service.record_audit(
        db,
        action="eval.run.cancel",
        user=user,
        resource_type="eval_run",
        resource_id=run_id,
        request=request,
    )
    return res


@router.patch("/runs/{run_id}/cases/{case_id}/review")
async def review_case(
    run_id: str,
    case_id: str,
    body: EvalCaseReviewRequest,
    request: Request,
    user: dict[str, Any] = Depends(require_permission(PERM_EVALS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    res = await eval_service.review_eval_case(
        db,
        run_id,
        case_id,
        score_a=body.score_a,
        score_b=body.score_b,
        winner=body.winner,
        note=body.note,
        clear=body.clear,
        user=user,
    )
    await audit_service.record_audit(
        db,
        action="eval.case.review",
        user=user,
        resource_type="eval_run",
        resource_id=run_id,
        detail={"case_id": case_id, "clear": body.clear, "winner": body.winner},
        request=request,
    )
    return res


@router.get("/runs/{run_id}/export")
async def export_run(
    run_id: str,
    format: str = Query("markdown", pattern="^(markdown|csv|json)$"),
    _admin: dict[str, Any] = Depends(require_permission(PERM_EVALS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    content, media_type, filename = await eval_service.export_eval_run(db, run_id, fmt=format)
    ascii_fallback = f"eval_report.{filename.rsplit('.', 1)[-1]}"
    encoded = quote(filename)
    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{ascii_fallback}"; filename*=UTF-8\'\'{encoded}'
        },
    )


@router.delete("/runs/{run_id}")
async def delete_run(
    run_id: str,
    request: Request,
    user: dict[str, Any] = Depends(require_permission(PERM_EVALS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    await eval_service.delete_eval_run(db, run_id)
    await audit_service.record_audit(
        db,
        action="eval.run.delete",
        user=user,
        resource_type="eval_run",
        resource_id=run_id,
        request=request,
    )
    return {"status": "deleted"}
