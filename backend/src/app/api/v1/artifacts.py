"""Canvas Artifacts CRUD, versioning, export (MD/HTML/DOCX), and Save-to-KB routes."""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.schemas import (
    ArtifactAiEditRequest,
    ArtifactCreate,
    ArtifactSaveToKbRequest,
    ArtifactUpdate,
    ArtifactVersionCreate,
)
from app.services import artifact_service, config_service

router = APIRouter(prefix="/artifacts", tags=["Artifacts"])


@router.get("")
async def list_artifacts(
    conversation_id: str | None = Query(None),
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return {
        "items": await artifact_service.list_artifacts(
            db, user_id=user["user_id"], conversation_id=conversation_id
        )
    }


@router.post("", status_code=201)
async def create_artifact(
    body: ArtifactCreate,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await artifact_service.create_artifact(
        db,
        user=user,
        title=body.title,
        conversation_id=body.conversation_id,
        content_html=body.content_html,
        content_markdown=body.content_markdown,
        label=body.label,
    )


@router.get("/{artifact_id}")
async def get_artifact(
    artifact_id: str,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await artifact_service.get_artifact(db, artifact_id, user_id=user["user_id"])


@router.put("/{artifact_id}")
async def update_artifact(
    artifact_id: str,
    body: ArtifactUpdate,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await artifact_service.update_artifact(
        db, artifact_id, user_id=user["user_id"], updates=body.model_dump(exclude_none=True)
    )


@router.delete("/{artifact_id}")
async def delete_artifact(
    artifact_id: str,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await artifact_service.delete_artifact(db, artifact_id, user_id=user["user_id"])
    return {"status": "deleted"}


@router.post("/{artifact_id}/versions", status_code=201)
async def save_version(
    artifact_id: str,
    body: ArtifactVersionCreate,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await artifact_service.save_artifact_version(
        db,
        artifact_id,
        user=user,
        label=body.label,
        content_html=body.content_html,
        content_markdown=body.content_markdown,
    )


@router.post("/{artifact_id}/versions/{version}/restore")
async def restore_version(
    artifact_id: str,
    version: int,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await artifact_service.restore_artifact_version(
        db, artifact_id, version, user_id=user["user_id"]
    )


@router.get("/{artifact_id}/diff")
async def diff_versions(
    artifact_id: str,
    from_version: int = Query(..., ge=1),
    to_version: str = Query("draft"),
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await artifact_service.diff_artifact_versions(
        db,
        artifact_id,
        user_id=user["user_id"],
        from_version=from_version,
        to_version=to_version,
    )


@router.post("/{artifact_id}/ai-edit")
async def ai_edit(
    artifact_id: str,
    body: ArtifactAiEditRequest,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    cfg = await config_service.get_effective_config(db)
    return await artifact_service.ai_edit_artifact(
        db,
        artifact_id,
        user=user,
        cfg=cfg,
        payload=body.model_dump(),
    )


@router.post("/{artifact_id}/export")
async def export_artifact(
    artifact_id: str,
    fmt: str = Query("md"),
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    art = await artifact_service.get_artifact(db, artifact_id, user_id=user["user_id"])
    raw, media_type, filename = artifact_service.export_artifact_bytes(art, fmt)
    encoded_name = quote(filename)
    return Response(
        content=raw,
        media_type=media_type,
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{encoded_name}"},
    )


@router.post("/{artifact_id}/save-to-kb")
async def save_to_kb(
    artifact_id: str,
    body: ArtifactSaveToKbRequest,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await artifact_service.save_artifact_to_kb(
        db, artifact_id, kb_id=body.kb_id, user=user
    )
