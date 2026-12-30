"""Prompt Hub, Prompt Studio, ACL, versioning/diff/rollback, AI generate/optimize, and Playground/Compare SSE routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_permission
from app.core.database import get_db
from app.core.permissions import PERM_EVALS_MANAGE
from app.schemas import (
    PromptCloneRequest,
    PromptCompareRequest,
    PromptCreate,
    PromptGenerateRequest,
    PromptImportRequest,
    PromptOptimizeRequest,
    PromptPlaygroundRequest,
    PromptPublishRequest,
    PromptRenderPreviewRequest,
    PromptRollbackRequest,
    PromptStatusRequest,
    PromptToEvalRequest,
    PromptUpdate,
)
from app.services import audit_service, prompt_service

router = APIRouter(prefix="/prompts", tags=["Prompts"])


# ── Static routes (MUST stay above /{prompt_id}) ──────────────────────────


@router.get("/meta")
async def get_prompts_meta(
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await prompt_service.get_prompts_meta(db, user=user)


@router.get("")
async def list_prompts(
    scope: str = Query("all"),
    status: str = Query(""),
    category: str = Query(""),
    visibility: str = Query(""),
    tag: str = Query(""),
    q: str = Query(""),
    sort_by: str = Query("updated_at"),
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await prompt_service.list_prompts_with_summary(
        db,
        user=user,
        scope=scope,
        status=status,
        category=category,
        visibility=visibility,
        tag=tag,
        q=q,
        sort_by=sort_by,
    )


@router.post("", status_code=201)
async def create_prompt(
    body: PromptCreate,
    request: Request,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    created = await prompt_service.create_prompt(
        db, data=body.model_dump(by_alias=True), user=user
    )
    await audit_service.record_audit(
        db,
        action="prompt.create",
        user=user,
        resource_type="prompt",
        resource_id=created["id"],
        detail={"name": created["name"], "visibility": created["visibility"]},
        request=request,
    )
    return created


@router.post("/generate", status_code=201)
async def generate_prompt(
    body: PromptGenerateRequest,
    request: Request,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    created = await prompt_service.generate_prompt_draft(
        db,
        idea=body.idea,
        user=user,
        category=body.category,
        visibility=body.visibility,
        target_model=body.target_model,
        fmt=body.format,
    )
    await audit_service.record_audit(
        db,
        action="prompt.create",
        user=user,
        resource_type="prompt",
        resource_id=created["id"],
        detail={"name": created["name"], "source": "ai_generate", "visibility": created["visibility"]},
        request=request,
    )
    return created


@router.post("/import", status_code=201)
async def import_prompt(
    body: PromptImportRequest,
    request: Request,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    created = await prompt_service.import_prompt(db, payload=body.payload, user=user)
    await audit_service.record_audit(
        db,
        action="prompt.import",
        user=user,
        resource_type="prompt",
        resource_id=created["id"],
        detail={"name": created["name"], "visibility": created["visibility"]},
        request=request,
    )
    return created


# ── Dynamic /{prompt_id} routes ───────────────────────────────────────────


@router.get("/{prompt_id}")
async def get_prompt(
    prompt_id: str,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await prompt_service.get_prompt(db, prompt_id, user=user)


@router.get("/{prompt_id}/detail")
async def get_prompt_detail(
    prompt_id: str,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await prompt_service.get_prompt_detail(db, prompt_id, user=user)


@router.put("/{prompt_id}")
async def update_prompt(
    prompt_id: str,
    body: PromptUpdate,
    request: Request,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    updates = body.model_dump(exclude_none=True, by_alias=True)
    updated = await prompt_service.update_prompt(db, prompt_id, updates, user=user)
    await audit_service.record_audit(
        db,
        action="prompt.update",
        user=user,
        resource_type="prompt",
        resource_id=prompt_id,
        detail={"name": updated["name"], "fields": sorted(updates.keys())},
        request=request,
    )
    return updated


@router.delete("/{prompt_id}")
async def delete_prompt(
    prompt_id: str,
    request: Request,
    force: bool = Query(False),
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await prompt_service.delete_prompt(db, prompt_id, user=user, force=force)
    await audit_service.record_audit(
        db,
        action="prompt.delete",
        user=user,
        resource_type="prompt",
        resource_id=prompt_id,
        detail={"force": force, "unbound_agents": res.get("unbound_agents", 0)},
        request=request,
    )
    return res


@router.post("/{prompt_id}/publish")
async def publish_prompt(
    prompt_id: str,
    body: PromptPublishRequest,
    request: Request,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await prompt_service.publish_prompt(
        db,
        prompt_id,
        note=body.note,
        version_tag=body.version_tag,
        updates=body.updates,
        user=user,
    )
    await audit_service.record_audit(
        db,
        action="prompt.publish",
        user=user,
        resource_type="prompt",
        resource_id=prompt_id,
        detail={
            "version": res["current_version"],
            "version_tag": body.version_tag,
            "name": res["name"],
        },
        request=request,
    )
    return res


@router.post("/{prompt_id}/status")
async def update_prompt_status(
    prompt_id: str,
    body: PromptStatusRequest,
    request: Request,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await prompt_service.update_prompt_status(db, prompt_id, body.status, user=user)
    await audit_service.record_audit(
        db,
        action="prompt.archive" if body.status == "archived" else "prompt.restore",
        user=user,
        resource_type="prompt",
        resource_id=prompt_id,
        detail={"status": body.status, "name": res["name"]},
        request=request,
    )
    return res


@router.post("/{prompt_id}/clone", status_code=201)
async def clone_prompt(
    prompt_id: str,
    request: Request,
    body: PromptCloneRequest | None = Body(default=None),
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    req = body or PromptCloneRequest()
    created = await prompt_service.clone_prompt(
        db, prompt_id, user=user, name=req.name, visibility=req.visibility
    )
    await audit_service.record_audit(
        db,
        action="prompt.clone",
        user=user,
        resource_type="prompt",
        resource_id=created["id"],
        detail={"source_prompt_id": prompt_id, "name": created["name"]},
        request=request,
    )
    return created


@router.get("/{prompt_id}/export")
async def export_prompt(
    prompt_id: str,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await prompt_service.export_prompt(db, prompt_id, user=user)


@router.get("/{prompt_id}/versions")
async def list_prompt_versions(
    prompt_id: str,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return {"items": await prompt_service.list_prompt_versions(db, prompt_id, user=user)}


@router.get("/{prompt_id}/diff")
async def diff_prompt_versions(
    prompt_id: str,
    from_version: str = Query(..., description="源版本号（如 1 / v1 / draft）"),
    to_version: str = Query("draft", description="目标版本号（如 2 / v2 / draft）"),
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await prompt_service.diff_prompt_versions(
        db, prompt_id, user=user, from_ver=from_version, to_ver=to_version
    )


@router.post("/{prompt_id}/versions/{version}/rollback")
async def rollback_prompt_version(
    prompt_id: str,
    version: int,
    request: Request,
    body: PromptRollbackRequest | None = Body(default=None),
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    req = body or PromptRollbackRequest()
    res = await prompt_service.rollback_prompt_version(
        db, prompt_id, version, user=user, as_draft=req.as_draft, note=req.note
    )
    await audit_service.record_audit(
        db,
        action="prompt.rollback",
        user=user,
        resource_type="prompt",
        resource_id=prompt_id,
        detail={"target_version": version, "as_draft": req.as_draft, "current_version": res["current_version"]},
        request=request,
    )
    return res


@router.post("/{prompt_id}/render")
async def render_prompt_preview(
    prompt_id: str,
    body: PromptRenderPreviewRequest,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await prompt_service.preview_render(
        db,
        prompt_id,
        user=user,
        system_message=body.system_message,
        user_template=body.user_template,
        message=body.message,
        variable_values=body.variable_values,
        version=body.version,
    )


@router.post("/{prompt_id}/optimize")
async def optimize_prompt(
    prompt_id: str,
    body: PromptOptimizeRequest | None = Body(default=None),
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    req = body or PromptOptimizeRequest()
    return await prompt_service.optimize_prompt(
        db,
        prompt_id,
        user=user,
        goal=req.goal,
        custom_instruction=req.custom_instruction,
        system_message=req.system_message,
        user_template=req.user_template,
    )


@router.post("/{prompt_id}/playground/stream")
async def playground_stream(
    prompt_id: str,
    body: PromptPlaygroundRequest,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from app.services import api_key_service, config_service, usage_quota_service

    p = await prompt_service.get_prompt(db, prompt_id, user=user)
    await usage_quota_service.enforce_all_quotas(db, user)
    if user.get("api_key_id"):
        cfg = await config_service.get_effective_config(db)
        p_mc = p.get("model_config") if isinstance(p.get("model_config"), dict) else {}
        model_name = (
            body.model_override
            or str((body.draft_override or {}).get("model") or "")
            or str(p_mc.get("model") or "")
            or prompt_service.resolve_default_model(cfg)
        )
        api_key_service.ensure_api_key_model_allowed(user, model_name)
    gen = prompt_service.stream_prompt_playground(
        db,
        prompt_id=prompt_id,
        user=user,
        message=body.message,
        variable_values=body.variable_values,
        history=body.history,
        model_override=body.model_override,
        version=body.version,
        draft_override=body.draft_override,
        kb_ids=body.kb_ids or None,
        top_k=body.top_k,
    )
    return StreamingResponse(
        gen,
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/{prompt_id}/compare/stream")
async def compare_stream(
    prompt_id: str,
    body: PromptCompareRequest,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from app.services import api_key_service, config_service, usage_quota_service

    p = await prompt_service.get_prompt(db, prompt_id, user=user)
    await usage_quota_service.enforce_all_quotas(db, user)
    if user.get("api_key_id"):
        cfg = await config_service.get_effective_config(db)
        p_mc = p.get("model_config") if isinstance(p.get("model_config"), dict) else {}
        m_a = (
            str((body.side_a or {}).get("model") or "")
            or body.model_a
            or str(p_mc.get("model") or "")
            or prompt_service.resolve_default_model(cfg)
        )
        m_b = (
            str((body.side_b or {}).get("model") or "")
            or body.model_b
            or (m_a if body.compare_mode == "versions" else prompt_service.resolve_compare_model_b(cfg, m_a))
        )
        api_key_service.ensure_api_key_model_allowed(user, m_a)
        api_key_service.ensure_api_key_model_allowed(user, m_b)
    gen = prompt_service.stream_prompt_compare(
        db,
        prompt_id=prompt_id,
        user=user,
        message=body.message,
        variable_values=body.variable_values,
        compare_mode=body.compare_mode,
        model_a=body.model_a,
        model_b=body.model_b,
        side_a=body.side_a,
        side_b=body.side_b,
        kb_ids=body.kb_ids or None,
        top_k=body.top_k,
    )
    return StreamingResponse(
        gen,
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/{prompt_id}/to-eval", status_code=201)
async def prompt_to_eval(
    prompt_id: str,
    body: PromptToEvalRequest,
    request: Request,
    user: dict[str, Any] = Depends(get_current_user),
    _eval_perm: dict[str, Any] = Depends(require_permission(PERM_EVALS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    res = await prompt_service.save_prompt_run_to_eval_dataset(
        db, prompt_id, user=user, payload=body.model_dump()
    )
    await audit_service.record_audit(
        db,
        action="prompt.to_eval",
        user=user,
        resource_type="eval_dataset",
        resource_id=res["dataset_id"],
        detail={
            "prompt_id": prompt_id,
            "dataset_name": res["dataset_name"],
            "case_id": res["case_id"],
            "created_dataset": res["created_dataset"],
        },
        request=request,
    )
    return res
