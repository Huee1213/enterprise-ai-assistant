"""Evaluation datasets and A/B eval run routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_permission
from app.core.database import get_db
from app.core.permissions import PERM_EVALS_MANAGE
from app.schemas import EvalDatasetCreate, EvalRunCreate
from app.services import platform_service

router = APIRouter(prefix="/evals", tags=["Evaluations"])


@router.get("/datasets")
async def list_datasets(
    _admin: dict[str, Any] = Depends(require_permission(PERM_EVALS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    return {"items": await platform_service.list_datasets(db)}


@router.post("/datasets", status_code=201)
async def create_dataset(
    body: EvalDatasetCreate,
    user: dict[str, Any] = Depends(require_permission(PERM_EVALS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    return await platform_service.create_dataset(
        db,
        name=body.name,
        description=body.description,
        cases=body.cases,
        user=user,
    )


@router.delete("/datasets/{dataset_id}")
async def delete_dataset(
    dataset_id: str,
    _admin: dict[str, Any] = Depends(require_permission(PERM_EVALS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    await platform_service.delete_dataset(db, dataset_id)
    return {"status": "deleted"}


@router.get("/runs")
async def list_runs(
    _admin: dict[str, Any] = Depends(require_permission(PERM_EVALS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    return {"items": await platform_service.list_eval_runs(db)}


@router.get("/runs/{run_id}")
async def get_run(
    run_id: str,
    _admin: dict[str, Any] = Depends(require_permission(PERM_EVALS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    return await platform_service.get_eval_run(db, run_id)


@router.post("/runs", status_code=201)
async def create_run(
    body: EvalRunCreate,
    user: dict[str, Any] = Depends(require_permission(PERM_EVALS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    return await platform_service.create_and_run_eval(
        db,
        name=body.name,
        dataset_id=body.dataset_id,
        dataset_name=body.dataset_name,
        baseline_label=body.baseline_label,
        candidate_label=body.candidate_label,
        baseline_prompt_id=body.baseline_prompt_id,
        candidate_prompt_id=body.candidate_prompt_id,
        user=user,
    )


@router.delete("/runs/{run_id}")
async def delete_run(
    run_id: str,
    _admin: dict[str, Any] = Depends(require_permission(PERM_EVALS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    await platform_service.delete_eval_run(db, run_id)
    return {"status": "deleted"}
