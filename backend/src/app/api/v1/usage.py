"""Usage analytics, 4-tier quota governance, model pricing, and report export routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_permission
from app.core.database import get_db
from app.core.permissions import PERM_AGENT_CONFIG, PERM_AUDIT_VIEW, PERM_USER_EDIT
from app.schemas import (
    CostRecalculateRequest,
    DepartmentQuotaUpsertRequest,
    ModelPricingUpsertRequest,
    WorkspaceQuotaUpdateRequest,
)
from app.services import audit_service, usage_quota_service, workspace_service

router = APIRouter(prefix="/usage", tags=["Usage & Quotas"])


@router.get("/analytics")
async def get_usage_analytics_route(
    days: int = Query(14, ge=1, le=90),
    start_date: str = Query(""),
    end_date: str = Query(""),
    model: str = Query(""),
    mode: str = Query(""),
    source: str = Query(""),
    department: str = Query(""),
    username: str = Query(""),
    _user: dict[str, Any] = Depends(require_permission(PERM_AUDIT_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    return await usage_quota_service.get_usage_analytics(
        db,
        days=days,
        start_date=start_date,
        end_date=end_date,
        model=model,
        mode=mode,
        source=source,
        department=department,
        username=username,
    )


@router.get("/quotas")
async def get_quota_governance_route(
    user: dict[str, Any] = Depends(require_permission(PERM_AUDIT_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    return await usage_quota_service.get_quota_governance_overview(db, user)


@router.put("/quotas/workspace")
async def update_workspace_quota_route(
    body: WorkspaceQuotaUpdateRequest,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_AGENT_CONFIG)),
    db: AsyncSession = Depends(get_db),
):
    ws_id = (body.workspace_id or "").strip()
    if not ws_id:
        user_id = admin_user.get("user_id") or admin_user.get("id")
        ws = await workspace_service.get_effective_workspace(db, str(user_id) if user_id else None)
        ws_id = ws.id
    updates = body.model_dump(exclude_none=True, exclude={"workspace_id"})
    updated = await workspace_service.update_workspace_settings(db, ws_id, updates)
    await audit_service.record_audit(
        db,
        action="workspace.quota_update",
        user=admin_user,
        resource_type="workspace",
        resource_id=ws_id,
        detail=updates,
        request=request,
    )
    return updated


@router.put("/quotas/departments")
async def upsert_department_quota_route(
    body: DepartmentQuotaUpsertRequest,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_USER_EDIT)),
    db: AsyncSession = Depends(get_db),
):
    payload = body.model_dump()
    saved = await usage_quota_service.upsert_department_quota(db, payload, admin_user)
    await audit_service.record_audit(
        db,
        action="quota.department_upsert",
        user=admin_user,
        resource_type="department_quota",
        resource_id=saved["department"],
        detail=payload,
        request=request,
    )
    return saved


@router.delete("/quotas/departments/{department}")
async def delete_department_quota_route(
    department: str,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_USER_EDIT)),
    db: AsyncSession = Depends(get_db),
):
    res = await usage_quota_service.delete_department_quota(db, department)
    await audit_service.record_audit(
        db,
        action="quota.department_delete",
        user=admin_user,
        resource_type="department_quota",
        resource_id=res["department"],
        request=request,
    )
    return res


@router.get("/pricing")
async def list_model_pricing_route(
    _user: dict[str, Any] = Depends(require_permission(PERM_AUDIT_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    return await usage_quota_service.list_model_pricing(db)


@router.put("/pricing")
async def upsert_model_pricing_route(
    body: ModelPricingUpsertRequest,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_AGENT_CONFIG)),
    db: AsyncSession = Depends(get_db),
):
    payload = body.model_dump()
    saved = await usage_quota_service.upsert_model_pricing(db, payload, admin_user)
    await audit_service.record_audit(
        db,
        action="usage.pricing_upsert",
        user=admin_user,
        resource_type="model_pricing_rule",
        resource_id=saved["id"],
        detail=payload,
        request=request,
    )
    return saved


@router.delete("/pricing/{rule_id}")
async def delete_model_pricing_route(
    rule_id: str,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_AGENT_CONFIG)),
    db: AsyncSession = Depends(get_db),
):
    res = await usage_quota_service.delete_model_pricing(db, rule_id)
    await audit_service.record_audit(
        db,
        action="usage.pricing_delete",
        user=admin_user,
        resource_type="model_pricing_rule",
        resource_id=rule_id,
        detail={"model_pattern": res["model_pattern"]},
        request=request,
    )
    return res


@router.post("/pricing/recalculate")
async def recalculate_historical_costs_route(
    body: CostRecalculateRequest,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_AGENT_CONFIG)),
    db: AsyncSession = Depends(get_db),
):
    res = await usage_quota_service.recalculate_historical_costs(
        db, days=body.days, model=body.model, dry_run=body.dry_run
    )
    if not body.dry_run:
        await audit_service.record_audit(
            db,
            action="usage.pricing_recalculate",
            user=admin_user,
            resource_type="llm_usage_log",
            resource_id="recalculate",
            detail=res,
            request=request,
        )
    return res


@router.get("/export")
async def export_usage_report_route(
    scope: str = Query("summary", pattern="^(summary|daily|models|departments|members|api_keys)$"),
    fmt: str = Query("csv", pattern="^(csv|json)$"),
    days: int = Query(14, ge=1, le=90),
    start_date: str = Query(""),
    end_date: str = Query(""),
    model: str = Query(""),
    mode: str = Query(""),
    source: str = Query(""),
    department: str = Query(""),
    username: str = Query(""),
    _user: dict[str, Any] = Depends(require_permission(PERM_AUDIT_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    content, media_type, filename = await usage_quota_service.export_usage_report(
        db,
        scope=scope,
        fmt=fmt,
        days=days,
        start_date=start_date,
        end_date=end_date,
        model=model,
        mode=mode,
        source=source,
        department=department,
        username=username,
    )
    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
