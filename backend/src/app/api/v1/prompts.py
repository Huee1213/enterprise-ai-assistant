"""Prompt Hub, Prompt Studio, AI generate/optimize, and Playground/Compare SSE routes."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_permission
from app.core.database import get_db
from app.core.permissions import PERM_PROMPTS_MANAGE
from app.schemas import (
    PromptCompareRequest,
    PromptCreate,
    PromptGenerateRequest,
    PromptPlaygroundRequest,
    PromptPublishRequest,
    PromptUpdate,
)
from app.services import audit_service, prompt_service

router = APIRouter(prefix="/prompts", tags=["Prompts"])


@router.get("")
async def list_prompts(
    _user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return {"items": await prompt_service.list_prompts(db)}


@router.get("/{prompt_id}")
async def get_prompt(
    prompt_id: str,
    _user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await prompt_service.get_prompt(db, prompt_id)


@router.post("", status_code=201)
async def create_prompt(
    body: PromptCreate,
    request: Request,
    user: dict[str, Any] = Depends(require_permission(PERM_PROMPTS_MANAGE)),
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
        detail={"name": created["name"]},
        request=request,
    )
    return created


@router.put("/{prompt_id}")
async def update_prompt(
    prompt_id: str,
    body: PromptUpdate,
    user: dict[str, Any] = Depends(require_permission(PERM_PROMPTS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    _ = user
    return await prompt_service.update_prompt(
        db, prompt_id, body.model_dump(exclude_none=True, by_alias=True)
    )


@router.delete("/{prompt_id}")
async def delete_prompt(
    prompt_id: str,
    request: Request,
    user: dict[str, Any] = Depends(require_permission(PERM_PROMPTS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    await prompt_service.delete_prompt(db, prompt_id)
    await audit_service.record_audit(
        db,
        action="prompt.delete",
        user=user,
        resource_type="prompt",
        resource_id=prompt_id,
        request=request,
    )
    return {"status": "deleted"}


@router.post("/{prompt_id}/publish")
async def publish_prompt(
    prompt_id: str,
    body: PromptPublishRequest,
    request: Request,
    user: dict[str, Any] = Depends(require_permission(PERM_PROMPTS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    res = await prompt_service.publish_prompt(db, prompt_id, note=body.note, user=user)
    await audit_service.record_audit(
        db,
        action="prompt.publish",
        user=user,
        resource_type="prompt",
        resource_id=prompt_id,
        detail={"version": res["current_version"], "name": res["name"]},
        request=request,
    )
    return res


@router.post("/generate", status_code=201)
async def generate_prompt(
    body: PromptGenerateRequest,
    user: dict[str, Any] = Depends(require_permission(PERM_PROMPTS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    return await prompt_service.generate_prompt_draft(db, idea=body.idea, user=user)


@router.post("/{prompt_id}/optimize")
async def optimize_prompt(
    prompt_id: str,
    _user: dict[str, Any] = Depends(require_permission(PERM_PROMPTS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    return await prompt_service.optimize_prompt(db, prompt_id)


@router.post("/{prompt_id}/playground/stream")
async def playground_stream(
    prompt_id: str,
    body: PromptPlaygroundRequest,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from app.services import api_key_service, config_service, usage_quota_service

    p = await prompt_service.get_prompt(db, prompt_id)
    await usage_quota_service.enforce_all_quotas(db, user)
    if user.get("api_key_id"):
        cfg = await config_service.get_effective_config(db)
        p_mc = p.get("model_config") if isinstance(p.get("model_config"), dict) else {}
        model_name = (
            body.model_override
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
        model_override=body.model_override,
        kb_ids=body.kb_ids or None,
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

    p = await prompt_service.get_prompt(db, prompt_id)
    await usage_quota_service.enforce_all_quotas(db, user)
    if user.get("api_key_id"):
        cfg = await config_service.get_effective_config(db)
        p_mc = p.get("model_config") if isinstance(p.get("model_config"), dict) else {}
        m_a = (
            body.model_a
            or str(p_mc.get("model") or "")
            or prompt_service.resolve_default_model(cfg)
        )
        m_b = body.model_b or prompt_service.resolve_compare_model_b(cfg, m_a)
        api_key_service.ensure_api_key_model_allowed(user, m_a)
        api_key_service.ensure_api_key_model_allowed(user, m_b)
    gen = prompt_service.stream_prompt_compare(
        db,
        prompt_id=prompt_id,
        user=user,
        message=body.message,
        variable_values=body.variable_values,
        model_a=body.model_a,
        model_b=body.model_b,
        kb_ids=body.kb_ids or None,
    )
    return StreamingResponse(
        gen,
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
