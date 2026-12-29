"""Taskiq async background tasks: document ingestion, full reindex, eval runs, and chat memory extraction."""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

import structlog
from sqlalchemy import delete, func, select, text

from app.core.database import AsyncSessionLocal, ensure_hnsw_index, is_postgres_session
from app.core.redis import (
    DOC_PROGRESS_CHANNEL_PREFIX,
    REINDEX_PROGRESS_CHANNEL,
    redis_manager,
)
from app.core.storage import get_doc_storage
from app.documents.chunker import chunk_text
from app.documents.parser import parse_file
from app.models.knowledge import Document, DocumentChunk, KnowledgeBase
from app.models.user import User
from app.services import config_service, embedding_service
from app.workers.broker import broker, record_worker_task_end, record_worker_task_start

logger = structlog.get_logger(__name__)


async def _publish_doc_status(
    doc_id: str, status: str, progress: int, *, error: str = "", chunk_count: int = 0
) -> None:
    await redis_manager.publish_json(
        f"{DOC_PROGRESS_CHANNEL_PREFIX}{doc_id}",
        {
            "doc_id": doc_id,
            "status": status,
            "progress": progress,
            "error_message": error,
            "chunk_count": chunk_count,
        },
    )


async def run_process_document(doc_id: str) -> dict[str, Any]:
    """Core async ingestion pipeline (directly callable in tests or via Taskiq)."""
    from app.services import job_service

    job_id = f"doc-{doc_id[:8]}"
    record_worker_task_start()
    task_ok = False
    try:
        async with AsyncSessionLocal() as db:
            doc = (await db.execute(select(Document).where(Document.id == doc_id))).scalar_one_or_none()
            if not doc:
                task_ok = True
                return {"status": "missing", "doc_id": doc_id}
            kb = (
                await db.execute(select(KnowledgeBase).where(KnowledgeBase.id == doc.kb_id))
            ).scalar_one_or_none()
            if not kb:
                task_ok = True
                return {"status": "missing_kb", "doc_id": doc_id}

            uploader_name = "系统"
            if doc.uploaded_by:
                uploader = (
                    await db.execute(select(User).where(User.id == doc.uploaded_by))
                ).scalar_one_or_none()
                if uploader:
                    uploader_name = uploader.display_name or uploader.username or "系统"

            doc_meta = {
                "kb_id": doc.kb_id,
                "kb_name": kb.name,
                "filename": doc.filename,
                "file_size": int(doc.file_size or 0),
            }

            try:
                if await redis_manager.is_job_cancelled(job_id):
                    doc.status = "failed"
                    doc.error_message = "任务已由管理员中止"
                    await db.commit()
                    await _publish_doc_status(doc_id, "failed", 0, error="任务已由管理员中止")
                    await job_service.upsert_job(
                        job_id,
                        job_type="doc_ingest",
                        name=f"{doc.filename} 解析与向量化",
                        status="cancelled",
                        progress=0,
                        target_id=doc_id,
                        triggered_by=uploader_name,
                        metadata=doc_meta,
                        error_message="任务已由管理员中止",
                        log_line="检测到中止信号，跳过解析",
                    )
                    task_ok = True
                    return {"status": "cancelled", "doc_id": doc_id}

                doc.status = "parsing"
                doc.progress = 15
                doc.error_message = ""
                await db.commit()
                await _publish_doc_status(doc_id, "parsing", 15)
                await job_service.upsert_job(
                    job_id,
                    job_type="doc_ingest",
                    name=f"{doc.filename} 解析与向量化",
                    status="running",
                    progress=15,
                    processed=0,
                    total=1,
                    target_id=doc_id,
                    triggered_by=uploader_name,
                    metadata=doc_meta,
                    log_line="开始解析文档内容",
                )

                file_path = get_doc_storage().resolve_path(doc.storage_key)
                content = await asyncio.to_thread(parse_file, file_path)
                if not content or not content.strip():
                    raise ValueError("文档内容为空或无法解析文本")

                cfg = await config_service.get_effective_config(db)
                chunk_size = int(kb.chunk_size or cfg.get("chunk_size") or 1000)
                chunk_overlap = int(kb.chunk_overlap or cfg.get("chunk_overlap") or 200)

                chunks = await asyncio.to_thread(
                    chunk_text,
                    content,
                    chunk_size=chunk_size,
                    chunk_overlap=chunk_overlap,
                    is_markdown=(doc.content_type == "md" or doc.content_type == "pdf"),
                    base_metadata={
                        "source": doc.filename,
                        "doc_id": doc.id,
                        "kb_id": doc.kb_id,
                        "file_hash": doc.file_hash,
                    },
                )
                if not chunks:
                    raise ValueError("文档未能切分出有效文本块")

                if await redis_manager.is_job_cancelled(job_id):
                    doc.status = "failed"
                    doc.error_message = "任务已由管理员中止"
                    await db.commit()
                    await _publish_doc_status(doc_id, "failed", 0, error="任务已由管理员中止")
                    await job_service.upsert_job(
                        job_id,
                        job_type="doc_ingest",
                        name=f"{doc.filename} 解析与向量化",
                        status="cancelled",
                        progress=50,
                        processed=0,
                        total=len(chunks),
                        target_id=doc_id,
                        triggered_by=uploader_name,
                        metadata=doc_meta,
                        error_message="任务已由管理员中止",
                        log_line="向量化前检测到中止信号，已安全退出",
                    )
                    task_ok = True
                    return {"status": "cancelled", "doc_id": doc_id}

                doc.status = "embedding"
                doc.progress = 50
                await db.commit()
                await _publish_doc_status(doc_id, "embedding", 50)
                await job_service.upsert_job(
                    job_id,
                    job_type="doc_ingest",
                    name=f"{doc.filename} 解析与向量化",
                    status="running",
                    progress=50,
                    processed=0,
                    total=len(chunks),
                    target_id=doc_id,
                    triggered_by=uploader_name,
                    metadata={**doc_meta, "chunk_count": len(chunks)},
                    log_line=f"文档切分完成（{len(chunks)} 片），开始向量化",
                )

                # Compute embeddings if embedding backend is ready; otherwise store lexical chunks cleanly
                vectors: list[list[float]] = []
                dim = 0
                embed_model = str(cfg.get("embedding_model") or "")
                emb_status = embedding_service.get_embedding_status(cfg)
                if emb_status.get("ready"):
                    vectors, dim, embed_model = await embedding_service.embed_texts(
                        [c.content for c in chunks], cfg
                    )
                else:
                    logger.warning(
                        "embedding_not_ready_during_ingest",
                        doc_id=doc_id,
                        reason=emb_status.get("reason"),
                    )

                # Replace existing chunks idempotently
                await db.execute(delete(DocumentChunk).where(DocumentChunk.doc_id == doc_id))

                is_pg = is_postgres_session(db)
                chunk_rows: list[DocumentChunk] = []
                for idx, ch in enumerate(chunks):
                    vec = vectors[idx] if idx < len(vectors) else None
                    row = DocumentChunk(
                        id=str(uuid.uuid4()),
                        doc_id=doc.id,
                        kb_id=doc.kb_id,
                        chunk_index=ch.index,
                        content=ch.content,
                        search_tokens=ch.search_tokens,
                        token_count=ch.token_count,
                        chunk_metadata=ch.metadata,
                        embedding=vec,
                        embedding_dim=dim if vec else 0,
                        embedding_model=embed_model if vec else "",
                    )
                    chunk_rows.append(row)
                db.add_all(chunk_rows)
                await db.flush()

                if is_pg:
                    await db.execute(
                        text(
                            "UPDATE document_chunks "
                            "SET search_vector = to_tsvector('simple', search_tokens) "
                            "WHERE doc_id = :doc_id"
                        ),
                        {"doc_id": doc_id},
                    )
                    if dim > 0:
                        await ensure_hnsw_index(db, dim)

                doc.status = "ready"
                doc.progress = 100
                doc.chunk_count = len(chunk_rows)
                doc.error_message = ""
                await db.commit()
                await _publish_doc_status(doc_id, "ready", 100, chunk_count=len(chunk_rows))
                await job_service.upsert_job(
                    job_id,
                    job_type="doc_ingest",
                    name=f"{doc.filename} 解析与向量化",
                    status="completed",
                    progress=100,
                    processed=len(chunk_rows),
                    total=len(chunk_rows),
                    target_id=doc_id,
                    triggered_by=uploader_name,
                    metadata={**doc_meta, "chunk_count": len(chunk_rows), "dim": dim},
                    log_line=f"解析完成，共写入 {len(chunk_rows)} 个分片",
                )
                task_ok = True
                return {
                    "status": "ready",
                    "doc_id": doc_id,
                    "chunk_count": len(chunk_rows),
                    "dim": dim,
                }

            except Exception as exc:
                logger.exception("document_ingest_failed", doc_id=doc_id, error=str(exc))
                await db.rollback()
                err_doc = (
                    await db.execute(select(Document).where(Document.id == doc_id))
                ).scalar_one_or_none()
                if err_doc:
                    err_doc.status = "failed"
                    err_doc.error_message = str(exc)[:500]
                    await db.commit()
                await _publish_doc_status(doc_id, "failed", 0, error=str(exc)[:500])
                await job_service.upsert_job(
                    job_id,
                    job_type="doc_ingest",
                    name=f"{doc.filename} 解析与向量化",
                    status="failed",
                    progress=0,
                    target_id=doc_id,
                    triggered_by=uploader_name,
                    metadata=doc_meta,
                    error_message=str(exc)[:500],
                    log_line=f"ERROR: {str(exc)[:200]}",
                )
                return {"status": "failed", "doc_id": doc_id, "error": str(exc)[:500]}
    finally:
        await redis_manager.clear_job_cancel(job_id)
        record_worker_task_end(task_ok)


async def run_reindex_all(job_id: str, triggered_by: str = "") -> dict[str, Any]:
    from app.services import job_service

    record_worker_task_start()
    task_ok = False
    try:
        async with AsyncSessionLocal() as db:
            cfg = await config_service.get_effective_config(db, use_cache=False)
            total = (
                await db.execute(select(func.count()).select_from(DocumentChunk))
            ).scalar() or 0

            await job_service.upsert_job(
                job_id,
                job_type="embedding_reindex",
                name="知识库全量向量重索引",
                status="running",
                progress=0,
                processed=0,
                total=int(total),
                target_id=job_id,
                triggered_by=triggered_by or "系统",
                log_line=f"准备重索引 {total} 个分片",
            )
            await redis_manager.publish_json(
                REINDEX_PROGRESS_CHANNEL,
                {"job_id": job_id, "stage": "start", "progress": 0, "done": 0, "total": total},
            )
            if total == 0:
                await redis_manager.publish_json(
                    REINDEX_PROGRESS_CHANNEL,
                    {"job_id": job_id, "stage": "done", "progress": 100, "done": 0, "total": 0},
                )
                await job_service.upsert_job(
                    job_id,
                    job_type="embedding_reindex",
                    name="知识库全量向量重索引",
                    status="completed",
                    progress=100,
                    processed=0,
                    total=0,
                    target_id=job_id,
                    triggered_by=triggered_by or "系统",
                    log_line="无待重索引分片",
                )
                task_ok = True
                return {"done": 0, "total": 0, "dim": 0}

            try:
                chunks = (
                    await db.execute(select(DocumentChunk).order_by(DocumentChunk.created_at.asc()))
                ).scalars().all()
                batch_size = 32
                done = 0
                dim = 0
                model_name = ""
                for i in range(0, len(chunks), batch_size):
                    if await redis_manager.is_job_cancelled(job_id):
                        await redis_manager.publish_json(
                            REINDEX_PROGRESS_CHANNEL,
                            {
                                "job_id": job_id,
                                "stage": "error",
                                "error": "任务已由管理员中止",
                            },
                        )
                        await job_service.upsert_job(
                            job_id,
                            job_type="embedding_reindex",
                            name="知识库全量向量重索引",
                            status="cancelled",
                            progress=round((done / total) * 100),
                            processed=done,
                            total=int(total),
                            target_id=job_id,
                            triggered_by=triggered_by or "系统",
                            metadata={"dim": dim, "model": model_name},
                            error_message="任务已由管理员中止",
                            log_line=f"检测到中止信号，已停止（已完成 {done}/{total}）",
                        )
                        task_ok = True
                        return {"status": "cancelled", "done": done, "total": total}

                    batch = chunks[i : i + batch_size]
                    vectors, b_dim, model_name = await embedding_service.embed_texts(
                        [c.content for c in batch], cfg
                    )
                    if b_dim:
                        dim = b_dim
                    for ch, vec in zip(batch, vectors, strict=False):
                        ch.embedding = vec
                        ch.embedding_dim = b_dim
                        ch.embedding_model = model_name
                    await db.commit()
                    done += len(batch)
                    pct = round((done / total) * 100)
                    await redis_manager.publish_json(
                        REINDEX_PROGRESS_CHANNEL,
                        {
                            "job_id": job_id,
                            "stage": "reindexing",
                            "progress": pct,
                            "done": done,
                            "total": total,
                            "dim": dim,
                        },
                    )
                    await job_service.upsert_job(
                        job_id,
                        job_type="embedding_reindex",
                        name="知识库全量向量重索引",
                        status="running",
                        progress=min(99, pct),
                        processed=done,
                        total=int(total),
                        target_id=job_id,
                        triggered_by=triggered_by or "系统",
                        metadata={"dim": dim, "model": model_name},
                        log_line=f"已重索引 {done}/{total} 个分片",
                    )

                if dim > 0 and is_postgres_session(db):
                    await ensure_hnsw_index(db, dim)

                await redis_manager.publish_json(
                    REINDEX_PROGRESS_CHANNEL,
                    {
                        "job_id": job_id,
                        "stage": "done",
                        "progress": 100,
                        "done": done,
                        "total": total,
                        "dim": dim,
                    },
                )
                await job_service.upsert_job(
                    job_id,
                    job_type="embedding_reindex",
                    name="知识库全量向量重索引",
                    status="completed",
                    progress=100,
                    processed=done,
                    total=int(total),
                    target_id=job_id,
                    triggered_by=triggered_by or "系统",
                    metadata={"dim": dim, "model": model_name},
                    log_line=f"重索引完成（dim={dim}）",
                )
                task_ok = True
                return {"done": done, "total": total, "dim": dim}
            except Exception as exc:
                await db.rollback()
                err_msg = str(exc)[:500]
                logger.exception("reindex_all_failed", job_id=job_id, error=err_msg)
                await redis_manager.publish_json(
                    REINDEX_PROGRESS_CHANNEL,
                    {"job_id": job_id, "stage": "error", "error": err_msg},
                )
                await job_service.upsert_job(
                    job_id,
                    job_type="embedding_reindex",
                    name="知识库全量向量重索引",
                    status="failed",
                    progress=0,
                    processed=0,
                    total=int(total),
                    target_id=job_id,
                    triggered_by=triggered_by or "系统",
                    error_message=err_msg,
                    log_line=f"ERROR: {err_msg[:200]}",
                )
                raise
    finally:
        await redis_manager.clear_job_cancel(job_id)
        record_worker_task_end(task_ok)


async def run_post_chat_memory(
    user_id: str, conversation_id: str, user_message: str, assistant_reply: str
) -> None:
    from app.services import memory_service

    async with AsyncSessionLocal() as db:
        cfg = await config_service.get_effective_config(db)
        await memory_service.process_post_turn_memory(
            db,
            user_id=user_id,
            conversation_id=conversation_id,
            user_message=user_message,
            assistant_reply=assistant_reply,
            cfg=cfg,
        )


@broker.task
async def process_document_task(doc_id: str) -> dict[str, Any]:
    return await run_process_document(doc_id)


@broker.task
async def reindex_all_documents_task(job_id: str, triggered_by: str = "") -> dict[str, Any]:
    return await run_reindex_all(job_id, triggered_by=triggered_by)


@broker.task
async def post_chat_memory_task(
    user_id: str, conversation_id: str, user_message: str, assistant_reply: str
) -> None:
    await run_post_chat_memory(user_id, conversation_id, user_message, assistant_reply)


@broker.task
async def run_eval_job_task(
    run_id: str,
    user_id: str | None = None,
    username: str | None = None,
    failed_only: bool = False,
) -> dict[str, Any]:
    from app.services import eval_service

    record_worker_task_start()
    ok = False
    try:
        res = await eval_service.execute_eval_run(
            run_id,
            user_id=user_id,
            username=username,
            failed_only=failed_only,
        )
        ok = str(res.get("status") or "") not in ("failed",)
        return res
    finally:
        record_worker_task_end(ok)
