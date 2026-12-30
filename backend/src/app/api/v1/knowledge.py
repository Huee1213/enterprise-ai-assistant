"""Multi-knowledge-base governance, storage diagnostics, document lifecycle, chunk CRUD, SSE progress, and retrieval playground routes."""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from collections.abc import AsyncGenerator
from typing import Any

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, require_permission
from app.core.config import settings
from app.core.database import get_db
from app.core.exceptions import NotFoundError
from app.core.permissions import (
    PERM_EVALS_MANAGE,
    PERM_KB_DELETE,
    PERM_KB_DOWNLOAD,
    PERM_KB_MANAGE,
    PERM_KB_UPLOAD,
    PERM_KB_VIEW,
)
from app.core.redis import DOC_PROGRESS_CHANNEL_PREFIX, redis_manager
from app.core.storage import get_doc_storage
from app.documents.chunker import preview_chunks
from app.models.knowledge import Document
from app.schemas import (
    BatchDeleteDocsRequest,
    BatchDocActionRequest,
    ChunkCreateRequest,
    ChunkOut,
    ChunkPreviewRequest,
    ChunkUpdateRequest,
    DocumentDetailOut,
    DocumentOut,
    DocumentUpdateRequest,
    KBMemberOut,
    KBMemberUpdateRequest,
    KBReindexRequest,
    KnowledgeBaseCreate,
    KnowledgeBaseOut,
    KnowledgeBaseUpdate,
    RetrievalHit,
    RetrieveTestRequest,
    RetrieveToEvalRequest,
    TextDocumentCreateRequest,
)
from app.services import audit_service, job_service, knowledge_service, retrieval_service
from app.workers.tasks import (
    process_document_task,
    reindex_kb_task,
    run_process_document,
    run_reindex_kb,
)

router = APIRouter(prefix="/knowledge", tags=["Knowledge Bases & RAG"])

# Keep strong references for in-process fallback tasks
_bg_kb_tasks: set[asyncio.Task[Any]] = set()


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


async def _enqueue_kb_reindex(
    job_id: str,
    kb_id: str,
    *,
    mode: str,
    preserve_manual_chunks: bool,
    triggered_by: str,
) -> None:
    if settings.taskiq_inmemory or settings.testing:
        try:
            await run_reindex_kb(
                job_id,
                kb_id,
                mode=mode,
                preserve_manual_chunks=preserve_manual_chunks,
                triggered_by=triggered_by,
            )
        except Exception:
            pass
        return

    heartbeat = await redis_manager.get_worker_heartbeat()
    if heartbeat:
        try:
            await reindex_kb_task.kiq(job_id, kb_id, mode, preserve_manual_chunks, triggered_by)
            return
        except Exception:
            pass

    async def _run_bg() -> None:
        try:
            await run_reindex_kb(
                job_id,
                kb_id,
                mode=mode,
                preserve_manual_chunks=preserve_manual_chunks,
                triggered_by=triggered_by,
            )
        except Exception:
            pass

    task = asyncio.create_task(_run_bg())
    _bg_kb_tasks.add(task)
    task.add_done_callback(_bg_kb_tasks.discard)


# ── Summary, Governance & Storage Diagnostics (static routes first) ───────


@router.get("/summary")
async def knowledge_summary(
    user: dict[str, Any] = Depends(require_permission(PERM_KB_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    return await knowledge_service.get_knowledge_summary(db, user)


@router.get("/departments")
async def knowledge_departments(
    _admin: dict[str, Any] = Depends(require_permission(PERM_KB_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    return {"items": await knowledge_service.list_kb_departments(db)}


@router.get("/member-candidates")
async def knowledge_member_candidates(
    q: str = Query(""),
    _admin: dict[str, Any] = Depends(require_permission(PERM_KB_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    return {"items": await knowledge_service.list_kb_member_candidates(db, q=q)}


@router.get("/storage/diagnostics")
async def storage_diagnostics(
    _admin: dict[str, Any] = Depends(require_permission(PERM_KB_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    return await knowledge_service.get_storage_diagnostics(db)


@router.post("/storage/cleanup-orphans")
async def storage_cleanup_orphans(
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_KB_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    res = await knowledge_service.cleanup_orphan_files(db)
    await audit_service.record_audit(
        db,
        action="knowledge_storage.cleanup_orphans",
        user=admin_user,
        resource_type="knowledge_storage",
        detail={
            "deleted_count": res["deleted_count"],
            "freed_bytes": res["freed_bytes"],
        },
        request=request,
    )
    return res


@router.post("/chunk-preview")
async def chunk_preview(
    body: ChunkPreviewRequest,
    _user: dict[str, Any] = Depends(require_permission(PERM_KB_VIEW)),
):
    return await asyncio.to_thread(
        preview_chunks,
        body.content,
        strategy=body.strategy,
        chunk_size=body.chunk_size,
        chunk_overlap=body.chunk_overlap,
        custom_separator=body.custom_separator,
        is_markdown=body.is_markdown,
    )


# ── Knowledge Bases ───────────────────────────────────────────────────────


@router.get("/bases", response_model=list[KnowledgeBaseOut])
async def list_bases(
    admin_view: bool = Query(False),
    include_archived: bool | None = Query(None),
    current_user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await knowledge_service.list_knowledge_bases(
        db,
        current_user,
        admin_view=admin_view,
        include_archived=include_archived,
    )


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
        allowed_departments=body.allowed_departments,
        chunk_size=body.chunk_size,
        chunk_overlap=body.chunk_overlap,
        chunk_strategy=body.chunk_strategy,
        custom_separator=body.custom_separator,
        storage_quota_mb=body.storage_quota_mb,
        tags=body.tags,
        created_by=admin_user["user_id"],
        creator_user=admin_user,
    )
    await audit_service.record_audit(
        db,
        action="knowledge_base.create",
        user=admin_user,
        resource_type="knowledge_base",
        resource_id=kb["id"],
        detail={
            "name": kb["name"],
            "visibility": kb["visibility"],
            "chunk_strategy": kb["chunk_strategy"],
        },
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
    updates = body.model_dump(exclude_unset=True)
    kb = await knowledge_service.update_knowledge_base(db, kb_id, updates)
    await audit_service.record_audit(
        db,
        action="knowledge_base.update",
        user=admin_user,
        resource_type="knowledge_base",
        resource_id=kb_id,
        detail=updates,
        request=request,
    )
    return kb


@router.get("/bases/{kb_id}/bindings")
async def get_base_bindings(
    kb_id: str,
    _admin: dict[str, Any] = Depends(require_permission(PERM_KB_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    return await knowledge_service.get_kb_bindings(db, kb_id)


@router.delete("/bases/{kb_id}")
async def delete_base(
    kb_id: str,
    request: Request,
    force: bool = Query(False),
    admin_user: dict[str, Any] = Depends(require_permission(PERM_KB_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    res = await knowledge_service.delete_knowledge_base(db, kb_id, force=force)
    await audit_service.record_audit(
        db,
        action="knowledge_base.delete",
        user=admin_user,
        resource_type="knowledge_base",
        resource_id=kb_id,
        detail={"force": force, "detached_bindings": res["detached_bindings"]},
        request=request,
    )
    return res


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


@router.post("/bases/{kb_id}/reindex", status_code=202)
async def reindex_base(
    kb_id: str,
    body: KBReindexRequest,
    request: Request,
    admin_user: dict[str, Any] = Depends(require_permission(PERM_KB_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    kb = await knowledge_service.assert_kb_access(db, kb_id, admin_user, admin_bypass=True)
    job_id = str(uuid.uuid4())
    operator = str(admin_user.get("display_name") or admin_user.get("username") or "管理员")
    label_mode = "重新切分与索引" if body.mode == "rechunk" else "重算向量"
    await job_service.upsert_job(
        job_id,
        job_type="kb_reindex",
        name=f"知识库「{kb.name}」{label_mode}",
        status="queued",
        progress=0,
        target_id=kb.id,
        triggered_by=operator,
        metadata={
            "kb_id": kb.id,
            "kb_name": kb.name,
            "mode": body.mode,
            "preserve_manual_chunks": body.preserve_manual_chunks,
        },
        log_line=f"已提交知识库重索引任务（mode={body.mode}）",
    )
    await _enqueue_kb_reindex(
        job_id,
        kb.id,
        mode=body.mode,
        preserve_manual_chunks=body.preserve_manual_chunks,
        triggered_by=operator,
    )
    await audit_service.record_audit(
        db,
        action="knowledge_base.reindex",
        user=admin_user,
        resource_type="knowledge_base",
        resource_id=kb.id,
        detail={
            "job_id": job_id,
            "mode": body.mode,
            "preserve_manual_chunks": body.preserve_manual_chunks,
        },
        request=request,
    )
    return {"status": "accepted", "job_id": job_id, "kb_id": kb.id, "mode": body.mode}


# ── Documents ─────────────────────────────────────────────────────────────


@router.get("/documents", response_model=list[DocumentOut])
async def list_all_documents(
    kb_id: str | None = Query(None),
    q: str = Query(""),
    status: str = Query(""),
    content_type: str = Query(""),
    enabled: bool | None = Query(None),
    tag: str = Query(""),
    sort_by: str = Query("created_at"),
    sort_order: str = Query("desc"),
    user: dict[str, Any] = Depends(require_permission(PERM_KB_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    return await knowledge_service.list_documents(
        db,
        user,
        kb_id=kb_id,
        q=q,
        status=status,
        content_type=content_type,
        enabled=enabled,
        tag=tag,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@router.get("/bases/{kb_id}/documents", response_model=list[DocumentOut])
async def list_kb_documents(
    kb_id: str,
    q: str = Query(""),
    status: str = Query(""),
    content_type: str = Query(""),
    enabled: bool | None = Query(None),
    tag: str = Query(""),
    sort_by: str = Query("created_at"),
    sort_order: str = Query("desc"),
    user: dict[str, Any] = Depends(require_permission(PERM_KB_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    return await knowledge_service.list_documents(
        db,
        user,
        kb_id=kb_id,
        q=q,
        status=status,
        content_type=content_type,
        enabled=enabled,
        tag=tag,
        sort_by=sort_by,
        sort_order=sort_order,
    )


@router.post("/bases/{kb_id}/documents/upload", response_model=DocumentOut, status_code=202)
async def upload_document(
    kb_id: str,
    request: Request,
    file: UploadFile = File(...),
    duplicate_policy: str = Query("keep_both"),
    duplicate_policy_form: str | None = Form(None, alias="duplicate_policy"),
    user: dict[str, Any] = Depends(require_permission(PERM_KB_UPLOAD)),
    db: AsyncSession = Depends(get_db),
):
    eff_policy = (duplicate_policy_form or duplicate_policy or "keep_both").strip().lower()
    content = await file.read()
    doc = await knowledge_service.create_document_record(
        db,
        kb_id=kb_id,
        filename=file.filename or "document.txt",
        content=content,
        uploaded_by=user["user_id"],
        user=user,
        duplicate_policy=eff_policy,
    )
    if doc.get("duplicate_action") != "skipped":
        await _enqueue_document_processing(doc["id"])
        refreshed = (
            await db.execute(select(Document).where(Document.id == doc["id"]))
        ).scalar_one_or_none()
        if refreshed:
            doc["status"] = refreshed.status
            doc["progress"] = refreshed.progress
            doc["chunk_count"] = refreshed.chunk_count
            doc["char_count"] = refreshed.char_count
            doc["token_count"] = refreshed.token_count
            doc["embedding_model"] = refreshed.embedding_model
            doc["embedding_dim"] = refreshed.embedding_dim
            doc["error_message"] = refreshed.error_message
    await audit_service.record_audit(
        db,
        action="document.upload",
        user=user,
        resource_type="document",
        resource_id=doc["id"],
        detail={
            "kb_id": kb_id,
            "filename": doc["filename"],
            "duplicate_policy": eff_policy,
            "duplicate_action": doc.get("duplicate_action") or "created",
        },
        request=request,
    )
    return doc


@router.post("/bases/{kb_id}/documents/upload-bulk", status_code=202)
async def upload_documents_bulk(
    kb_id: str,
    request: Request,
    files: list[UploadFile] = File(...),
    duplicate_policy: str = Query("keep_both"),
    duplicate_policy_form: str | None = Form(None, alias="duplicate_policy"),
    user: dict[str, Any] = Depends(require_permission(PERM_KB_UPLOAD)),
    db: AsyncSession = Depends(get_db),
):
    eff_policy = (duplicate_policy_form or duplicate_policy or "keep_both").strip().lower()
    results: list[dict[str, Any]] = []
    success = 0
    skipped = 0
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
                user=user,
                duplicate_policy=eff_policy,
            )
            action = doc.get("duplicate_action")
            if action == "skipped":
                results.append(
                    {
                        "id": doc["id"],
                        "filename": doc["filename"],
                        "status": "skipped",
                        "message": "内容重复，已跳过",
                    }
                )
                skipped += 1
            else:
                await _enqueue_document_processing(doc["id"])
                results.append(
                    {
                        "id": doc["id"],
                        "filename": doc["filename"],
                        "status": action or "accepted",
                        "message": "已覆盖更新为新版本" if action == "overwritten" else "",
                    }
                )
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
        detail={
            "total": len(files),
            "success": success,
            "skipped": skipped,
            "failed": failed,
            "duplicate_policy": eff_policy,
        },
        request=request,
    )
    return {
        "total": len(files),
        "success": success,
        "skipped": skipped,
        "failed": failed,
        "results": results,
    }


@router.post("/bases/{kb_id}/documents/text", response_model=DocumentOut, status_code=202)
async def create_text_document(
    kb_id: str,
    body: TextDocumentCreateRequest,
    request: Request,
    user: dict[str, Any] = Depends(require_permission(PERM_KB_UPLOAD)),
    db: AsyncSession = Depends(get_db),
):
    doc = await knowledge_service.create_text_document(
        db,
        kb_id=kb_id,
        title=body.title,
        content=body.content,
        fmt=body.format,
        tags=body.tags,
        user=user,
    )
    await _enqueue_document_processing(doc["id"])
    refreshed = (
        await db.execute(select(Document).where(Document.id == doc["id"]))
    ).scalar_one_or_none()
    if refreshed:
        doc["status"] = refreshed.status
        doc["progress"] = refreshed.progress
        doc["chunk_count"] = refreshed.chunk_count
        doc["char_count"] = refreshed.char_count
        doc["token_count"] = refreshed.token_count
        doc["error_message"] = refreshed.error_message
    await audit_service.record_audit(
        db,
        action="document.text_create",
        user=user,
        resource_type="document",
        resource_id=doc["id"],
        detail={"kb_id": kb_id, "filename": doc["filename"]},
        request=request,
    )
    return doc


# Static batch document routes MUST precede /documents/{doc_id}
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


@router.post("/documents/batch-action")
async def batch_action_documents(
    body: BatchDocActionRequest,
    request: Request,
    user: dict[str, Any] = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from app.core.exceptions import ForbiddenError
    from app.core.permissions import user_has_permission

    if body.action == "delete":
        if not user_has_permission(user, PERM_KB_DELETE):
            raise ForbiddenError("缺少权限: knowledge.delete")
    elif not user_has_permission(user, PERM_KB_UPLOAD):
        raise ForbiddenError("缺少权限: knowledge.upload")

    res = await knowledge_service.batch_document_action(
        db,
        ids=body.ids,
        action=body.action,
        user=user,
        target_kb_id=body.target_kb_id,
    )
    for did in res.get("retry_doc_ids", []):
        await _enqueue_document_processing(did)
    await audit_service.record_audit(
        db,
        action="document.batch_action",
        user=user,
        resource_type="document",
        detail={
            "action": body.action,
            "requested": len(body.ids),
            "affected": res["affected"],
            "skipped": res["skipped"],
            "target_kb_id": body.target_kb_id,
        },
        request=request,
    )
    return {
        "status": "ok",
        "action": res["action"],
        "affected": res["affected"],
        "skipped": res["skipped"],
    }


@router.get("/documents/{doc_id}", response_model=DocumentDetailOut)
async def get_document(
    doc_id: str,
    user: dict[str, Any] = Depends(require_permission(PERM_KB_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    return await knowledge_service.get_document_detail(db, doc_id, user)


@router.patch("/documents/{doc_id}", response_model=DocumentOut)
async def update_document(
    doc_id: str,
    body: DocumentUpdateRequest,
    request: Request,
    user: dict[str, Any] = Depends(require_permission(PERM_KB_UPLOAD)),
    db: AsyncSession = Depends(get_db),
):
    updates = body.model_dump(exclude_unset=True)
    doc = await knowledge_service.update_document(db, doc_id, updates, user)
    await audit_service.record_audit(
        db,
        action="document.update",
        user=user,
        resource_type="document",
        resource_id=doc_id,
        detail=updates,
        request=request,
    )
    return doc


@router.post("/documents/{doc_id}/replace", response_model=DocumentOut, status_code=202)
async def replace_document(
    doc_id: str,
    request: Request,
    file: UploadFile = File(...),
    user: dict[str, Any] = Depends(require_permission(PERM_KB_UPLOAD)),
    db: AsyncSession = Depends(get_db),
):
    content = await file.read()
    doc = await knowledge_service.replace_document_file(
        db, doc_id, filename=file.filename or "document.txt", content=content, user=user
    )
    await _enqueue_document_processing(doc["id"])
    refreshed = (
        await db.execute(select(Document).where(Document.id == doc["id"]))
    ).scalar_one_or_none()
    if refreshed:
        doc["status"] = refreshed.status
        doc["progress"] = refreshed.progress
        doc["chunk_count"] = refreshed.chunk_count
        doc["char_count"] = refreshed.char_count
        doc["token_count"] = refreshed.token_count
        doc["error_message"] = refreshed.error_message
    await audit_service.record_audit(
        db,
        action="document.replace",
        user=user,
        resource_type="document",
        resource_id=doc_id,
        detail={"filename": doc["filename"], "version": doc["version"]},
        request=request,
    )
    return doc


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
    await knowledge_service.assert_kb_write_access(db, doc.kb_id, user, admin_bypass=True)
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


# ── Chunks Online Governance ──────────────────────────────────────────────


@router.get("/documents/{doc_id}/chunks")
async def list_chunks(
    doc_id: str,
    q: str = Query(""),
    enabled: bool | None = Query(None),
    edited: bool | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: dict[str, Any] = Depends(require_permission(PERM_KB_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    return await knowledge_service.list_document_chunks(
        db, doc_id, user, q=q, enabled=enabled, edited=edited, page=page, page_size=page_size
    )


@router.post("/documents/{doc_id}/chunks", response_model=ChunkOut, status_code=201)
async def create_chunk(
    doc_id: str,
    body: ChunkCreateRequest,
    request: Request,
    user: dict[str, Any] = Depends(require_permission(PERM_KB_UPLOAD)),
    db: AsyncSession = Depends(get_db),
):
    chunk = await knowledge_service.create_document_chunk(
        db,
        doc_id,
        user,
        content=body.content,
        metadata=body.metadata,
        is_enabled=body.is_enabled,
    )
    await audit_service.record_audit(
        db,
        action="document.chunk.create",
        user=user,
        resource_type="document",
        resource_id=doc_id,
        detail={"chunk_id": chunk["id"], "index": chunk["index"]},
        request=request,
    )
    return chunk


@router.put("/documents/{doc_id}/chunks/{chunk_id}", response_model=ChunkOut)
async def update_chunk(
    doc_id: str,
    chunk_id: str,
    body: ChunkUpdateRequest,
    request: Request,
    user: dict[str, Any] = Depends(require_permission(PERM_KB_UPLOAD)),
    db: AsyncSession = Depends(get_db),
):
    updates = body.model_dump(exclude_unset=True)
    chunk = await knowledge_service.update_document_chunk(db, doc_id, chunk_id, user, updates)
    await audit_service.record_audit(
        db,
        action="document.chunk.update",
        user=user,
        resource_type="document",
        resource_id=doc_id,
        detail={"chunk_id": chunk_id, "fields": sorted(updates.keys())},
        request=request,
    )
    return chunk


@router.delete("/documents/{doc_id}/chunks/{chunk_id}")
async def delete_chunk(
    doc_id: str,
    chunk_id: str,
    request: Request,
    user: dict[str, Any] = Depends(require_permission(PERM_KB_UPLOAD)),
    db: AsyncSession = Depends(get_db),
):
    await knowledge_service.delete_document_chunk(db, doc_id, chunk_id, user)
    await audit_service.record_audit(
        db,
        action="document.chunk.delete",
        user=user,
        resource_type="document",
        resource_id=doc_id,
        detail={"chunk_id": chunk_id},
        request=request,
    )
    return {"status": "deleted"}


# ── Retrieval Playground & Eval Bridge ────────────────────────────────────


@router.post("/retrieve-test", response_model=list[RetrievalHit])
async def retrieve_test(
    body: RetrieveTestRequest,
    response: Response,
    user: dict[str, Any] = Depends(require_permission(PERM_KB_VIEW)),
    db: AsyncSession = Depends(get_db),
):
    t0 = time.perf_counter()
    allowed = await retrieval_service.get_allowed_kb_ids(
        db,
        user,
        body.kb_ids or None,
        admin_bypass=True,
        include_archived=False,
    )
    eff_mode = (body.mode or "hybrid").lower()
    if not allowed:
        latency_ms = max(0, int((time.perf_counter() - t0) * 1000))
        response.headers["X-Retrieval-Latency-Ms"] = str(latency_ms)
        response.headers["X-Retrieval-Mode"] = eff_mode
        return []
    hits = await retrieval_service.retrieve(
        db,
        query=body.query,
        allowed_kb_ids=allowed,
        doc_ids=body.doc_ids or None,
        mode=body.mode,
        top_k=body.top_k,
        use_rerank=body.use_rerank,
        score_threshold=body.score_threshold,
        rrf_vector_weight=body.rrf_vector_weight,
        rrf_keyword_weight=body.rrf_keyword_weight,
    )
    latency_ms = max(0, int((time.perf_counter() - t0) * 1000))
    response.headers["X-Retrieval-Latency-Ms"] = str(latency_ms)
    response.headers["X-Retrieval-Mode"] = eff_mode
    return hits


@router.post("/retrieve-to-eval")
async def retrieve_to_eval(
    body: RetrieveToEvalRequest,
    request: Request,
    user: dict[str, Any] = Depends(require_permission(PERM_EVALS_MANAGE)),
    db: AsyncSession = Depends(get_db),
):
    res = await knowledge_service.save_retrieval_to_eval_dataset(
        db,
        user=user,
        payload=body.model_dump(),
    )
    await audit_service.record_audit(
        db,
        action="knowledge.retrieve_to_eval",
        user=user,
        resource_type="eval_dataset",
        resource_id=res["dataset_id"],
        detail={"case_id": res["case_id"], "created_dataset": res["created_dataset"]},
        request=request,
    )
    return res
