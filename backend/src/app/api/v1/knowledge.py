"""Multi-knowledge-base, async document ingestion, SSE progress, and retrieval playground routes."""

from __future__ import annotations

import json
from collections.abc import AsyncGenerator
from typing import Any

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_permission
from app.core.config import settings
from app.core.database import get_db
from app.core.exceptions import NotFoundError
from app.core.permissions import (
    PERM_KB_DELETE,
    PERM_KB_DOWNLOAD,
    PERM_KB_MANAGE,
    PERM_KB_UPLOAD,
    PERM_KB_VIEW,
)
from app.core.redis import DOC_PROGRESS_CHANNEL_PREFIX, redis_manager
from app.core.storage import get_doc_storage
from app.models.knowledge import Document
from app.schemas import (
    BatchDeleteDocsRequest,
    DocumentDetailOut,
    DocumentOut,
    KBMemberOut,
    KBMemberUpdateRequest,
    KnowledgeBaseCreate,
    KnowledgeBaseOut,
    KnowledgeBaseUpdate,
    RetrievalHit,
    RetrieveTestRequest,
)
from app.services import audit_service, knowledge_service, retrieval_service
from app.workers.tasks import process_document_task, run_process_document

router = APIRouter(prefix="/knowledge", tags=["Knowledge Bases & RAG"])


def _sse(event: str, data: Any) -> str:
    return f"data: {json.dumps({'event': event, 'data': data}, ensure_ascii=False)}\n\n"


async def _enqueue_document_processing(doc_id: str) -> None:
    if settings.taskiq_inmemory or settings.testing:
        await run_process_document(doc_id)
        return
    try:
        await process_document_task.kiq(doc_id)
    except Exception:
        # Graceful fallback if broker connection hiccups during dev
        await run_process_document(doc_id)


# ── Knowledge Bases ───────────────────────────────────────────────────────


@router.get("/bases", response_model=list[KnowledgeBaseOut])
async def list_bases(
    admin_view: bool = Query(False),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await knowledge_service.list_knowledge_bases(db, current_user, admin_view=admin_view)


@router.post("/bases", response_model=KnowledgeBaseOut, status_code=201)
async def create_base(
    body: KnowledgeBaseCreate,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_KB_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    kb = await knowledge_service.create_knowledge_base(
        db,
        name=body.name,
        description=body.description,
        visibility=body.visibility,
        chunk_size=body.chunk_size,
        chunk_overlap=body.chunk_overlap,
        created_by=admin_user["user_id"],
    )
    await audit_service.record_audit(
        db,
        action="knowledge_base.create",
        user=admin_user,
        resource_type="knowledge_base",
        resource_id=kb["id"],
        detail={"name": kb["name"], "visibility": kb["visibility"]},
        request=request,
    )
    return kb


@router.put("/bases/{kb_id}", response_model=KnowledgeBaseOut)
async def update_base(
    kb_id: str,
    body: KnowledgeBaseUpdate,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_KB_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    kb = await knowledge_service.update_knowledge_base(db, kb_id, body.model_dump(exclude_none=True))
    await audit_service.record_audit(
        db,
        action="knowledge_base.update",
        user=admin_user,
        resource_type="knowledge_base",
        resource_id=kb_id,
        detail=body.model_dump(exclude_none=True),
        request=request,
    )
    return kb


@router.delete("/bases/{kb_id}")
async def delete_base(
    kb_id: str,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_KB_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    await knowledge_service.delete_knowledge_base(db, kb_id)
    await audit_service.record_audit(
        db,
        action="knowledge_base.delete",
        user=admin_user,
        resource_type="knowledge_base",
        resource_id=kb_id,
        request=request,
    )
    return {"status": "deleted"}


@router.get("/bases/{kb_id}/members", response_model=list[KBMemberOut])
async def get_base_members(
    kb_id: str,
    _admin: dict[str, Any] = Depends(require_permission(PERM_KB_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    return await knowledge_service.list_kb_members(db, kb_id)


@router.put("/bases/{kb_id}/members", response_model=list[KBMemberOut])
async def update_base_members(
    kb_id: str,
    body: KBMemberUpdateRequest,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_KB_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    members = await knowledge_service.replace_kb_members(
        db, kb_id, [m.model_dump() for m in body.members]
    )
    await audit_service.record_audit(
        db,
        action="knowledge_base.members.update",
        user=admin_user,
        resource_type="knowledge_base",
        resource_id=kb_id,
        detail={"count": len(members)},
        request=request,
    )
    return members


# ── Documents ─────────────────────────────────────────────────────────────


@router.get("/documents", response_model=list[DocumentOut])
async def list_all_documents(
    kb_id: str | None = Query(None),
    user: dict[str, Any] = Depends(require_permission(PERM_KB_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    return await knowledge_service.list_documents(db, user, kb_id=kb_id)


@router.get("/bases/{kb_id}/documents", response_model=list[DocumentOut])
async def list_kb_documents(
    kb_id: str,
    user: dict[str, Any] = Depends(require_permission(PERM_KB_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    return await knowledge_service.list_documents(db, user, kb_id=kb_id)


@router.post("/bases/{kb_id}/documents/upload", response_model=DocumentOut, status_code=202)
async def upload_document(
    kb_id: str,
    request: Request,
    file: UploadFile = File(...),
    user: dict[str, Any] = Depends(require_permission(PERM_KB_UPLOAD)),
    db: AsyncSession = Depends(get_db),
):
    content = await file.read()
    doc = await knowledge_service.create_document_record(
        db,
        kb_id=kb_id,
        filename=file.filename or "document.txt",
        content=content,
        uploaded_by=user["user_id"],
    )
    await _enqueue_document_processing(doc["id"])
    # Refresh in case in-memory execution completed immediately
    refreshed = (
        await db.execute(select(Document).where(Document.id == doc["id"]))
    ).scalar_one_or_none()
    if refreshed:
        doc["status"] = refreshed.status
        doc["progress"] = refreshed.progress
        doc["chunk_count"] = refreshed.chunk_count
        doc["error_message"] = refreshed.error_message
    await audit_service.record_audit(
        db,
        action="document.upload",
        user=user,
        resource_type="document",
        resource_id=doc["id"],
        detail={"kb_id": kb_id, "filename": doc["filename"]},
        request=request,
    )
    return doc


@router.post("/bases/{kb_id}/documents/upload-bulk", status_code=202)
async def upload_documents_bulk(
    kb_id: str,
    request: Request,
    files: list[UploadFile] = File(...),
    user: dict[str, Any] = Depends(require_permission(PERM_KB_UPLOAD)),
    db: AsyncSession = Depends(get_db),
):
    results: list[dict[str, Any]] = []
    success = 0
    failed = 0
    for f in files:
        try:
            content = await f.read()
            doc = await knowledge_service.create_document_record(
                db,
                kb_id=kb_id,
                filename=f.filename or "document.txt",
                content=content,
                uploaded_by=user["user_id"],
            )
            await _enqueue_document_processing(doc["id"])
            results.append({"id": doc["id"], "filename": doc["filename"], "status": "accepted"})
            success += 1
        except Exception as exc:
            detail = getattr(exc, "detail", str(exc))
            results.append(
                {
                    "id": "",
                    "filename": f.filename or "",
                    "status": "failed",
                    "message": str(detail),
                }
            )
            failed += 1
    await audit_service.record_audit(
        db,
        action="document.upload_bulk",
        user=user,
        resource_type="knowledge_base",
        resource_id=kb_id,
        detail={"total": len(files), "success": success, "failed": failed},
        request=request,
    )
    return {"total": len(files), "success": success, "failed": failed, "results": results}


@router.get("/documents/{doc_id}", response_model=DocumentDetailOut)
async def get_document(
    doc_id: str,
    user: dict[str, Any] = Depends(require_permission(PERM_KB_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    return await knowledge_service.get_document_detail(db, doc_id, user)


@router.get("/documents/{doc_id}/file")
async def download_document(
    doc_id: str,
    user: dict[str, Any] = Depends(require_permission(PERM_KB_DOWNLOAD)),
    db: AsyncSession = Depends(get_db),
):
    doc = (await db.execute(select(Document).where(Document.id == doc_id))).scalar_one_or_none()
    if not doc:
        raise NotFoundError("文档不存在")
    await knowledge_service.assert_kb_access(db, doc.kb_id, user, admin_bypass=True)
    path = get_doc_storage().resolve_path(doc.storage_key)
    if not path.is_file():
        raise NotFoundError("原文件不存在")
    return FileResponse(path=str(path), filename=doc.filename)


@router.get("/documents/{doc_id}/events")
async def document_progress_events(
    doc_id: str,
    user: dict[str, Any] = Depends(require_permission(PERM_KB_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    doc = (await db.execute(select(Document).where(Document.id == doc_id))).scalar_one_or_none()
    if not doc:
        raise NotFoundError("文档不存在")
    await knowledge_service.assert_kb_access(db, doc.kb_id, user, admin_bypass=True)

    async def _gen() -> AsyncGenerator[str, None]:
        initial = {
            "doc_id": doc.id,
            "status": doc.status,
            "progress": doc.progress,
            "error_message": doc.error_message,
            "chunk_count": doc.chunk_count,
        }
        yield _sse("progress", initial)
        if doc.status in ("ready", "failed"):
            yield _sse("done", initial)
            return

        channel = f"{DOC_PROGRESS_CHANNEL_PREFIX}{doc_id}"
        max_ticks = 120
        ticks = 0
        async for msg in redis_manager.subscribe_json(channel, timeout=1.0):
            ticks += 1
            if msg:
                yield _sse("progress", msg)
                if msg.get("status") in ("ready", "failed"):
                    yield _sse("done", msg)
                    return
            if ticks >= max_ticks:
                return

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/documents/{doc_id}/retry", status_code=202)
async def retry_document(
    doc_id: str,
    user: dict[str, Any] = Depends(require_permission(PERM_KB_UPLOAD)),
    db: AsyncSession = Depends(get_db),
):
    doc = (await db.execute(select(Document).where(Document.id == doc_id))).scalar_one_or_none()
    if not doc:
        raise NotFoundError("文档不存在")
    await knowledge_service.assert_kb_access(db, doc.kb_id, user, admin_bypass=True)
    doc.status = "pending"
    doc.progress = 0
    doc.error_message = ""
    await db.commit()
    await _enqueue_document_processing(doc_id)
    return {"status": "accepted", "doc_id": doc_id}


@router.delete("/documents/{doc_id}")
async def delete_document(
    doc_id: str,
    request: Request,
    user: dict[str, Any] = Depends(require_permission(PERM_KB_DELETE)),
    db: AsyncSession = Depends(get_db),
):
    await knowledge_service.delete_document(db, doc_id, user)
    await audit_service.record_audit(
        db,
        action="document.delete",
        user=user,
        resource_type="document",
        resource_id=doc_id,
        request=request,
    )
    return {"status": "deleted"}


@router.post("/documents/batch-delete")
async def batch_delete_documents(
    body: BatchDeleteDocsRequest,
    request: Request,
    user: dict[str, Any] = Depends(require_permission(PERM_KB_DELETE)),
    db: AsyncSession = Depends(get_db),
):
    deleted = await knowledge_service.batch_delete_documents(db, body.ids, user)
    await audit_service.record_audit(
        db,
        action="document.batch_delete",
        user=user,
        resource_type="document",
        detail={"requested": len(body.ids), "deleted": deleted},
        request=request,
    )
    return {"status": "ok", "deleted": deleted}


# ── Retrieval Playground ──────────────────────────────────────────────────


@router.post("/retrieve-test", response_model=list[RetrievalHit])
async def retrieve_test(
    body: RetrieveTestRequest,
    user: dict[str, Any] = Depends(require_permission(PERM_KB_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    allowed = await retrieval_service.get_allowed_kb_ids(
        db, user, body.kb_ids or None, admin_bypass=True
    )
    if not allowed:
        return []
    return await retrieval_service.retrieve(
        db,
        query=body.query,
        allowed_kb_ids=allowed,
        mode=body.mode,
        top_k=body.top_k,
        use_rerank=body.use_rerank,
    )
