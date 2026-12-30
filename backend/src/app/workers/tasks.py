"""Taskiq async background tasks: document ingestion, full reindex, eval runs, and chat memory extraction."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime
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
                chunk_strategy = str(kb.chunk_strategy or "smart_markdown")
                custom_separator = str(kb.custom_separator or "")

                chunks = await asyncio.to_thread(
                    chunk_text,
                    content,
                    chunk_size=chunk_size,
                    chunk_overlap=chunk_overlap,
                    is_markdown=(doc.content_type in ("md", "markdown", "pdf")),
                    base_metadata={
                        "source": doc.filename,
                        "doc_id": doc.id,
                        "kb_id": doc.kb_id,
                        "file_hash": doc.file_hash,
                    },
                    strategy=chunk_strategy,
                    custom_separator=custom_separator,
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
                    log_line=f"文档切分完成（{len(chunks)} 片，策略 {chunk_strategy}），开始向量化",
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
                total_tokens = 0
                for idx, ch in enumerate(chunks):
                    vec = vectors[idx] if idx < len(vectors) else None
                    total_tokens += int(ch.token_count or 0)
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
                        is_enabled=True,
                        is_edited=False,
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
                doc.char_count = len(content)
                doc.token_count = total_tokens
                doc.embedding_model = embed_model if (dim > 0 and vectors) else ""
                doc.embedding_dim = dim if vectors else 0
                doc.last_indexed_at = datetime.now(UTC)
                doc.error_message = ""
                if dim > 0 and embed_model:
                    kb.embedding_model = embed_model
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
                    log_line=f"解析完成，共写入 {len(chunk_rows)} 个分片（{total_tokens} tokens）",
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


async def run_reindex_kb(
    job_id: str,
    kb_id: str,
    *,
    mode: str = "reembed",
    preserve_manual_chunks: bool = True,
    triggered_by: str = "",
) -> dict[str, Any]:
    """Re-embed or re-chunk a single knowledge base as a tracked BackgroundJob."""
    from app.services import job_service

    eff_mode = "rechunk" if str(mode).lower() == "rechunk" else "reembed"
    record_worker_task_start()
    task_ok = False
    try:
        async with AsyncSessionLocal() as db:
            kb = (
                await db.execute(select(KnowledgeBase).where(KnowledgeBase.id == kb_id))
            ).scalar_one_or_none()
            if not kb:
                await job_service.upsert_job(
                    job_id,
                    job_type="kb_reindex",
                    name=f"知识库重索引（{kb_id[:8]}）",
                    status="failed",
                    progress=0,
                    target_id=kb_id,
                    triggered_by=triggered_by or "系统",
                    metadata={"kb_id": kb_id, "mode": eff_mode, "preserve_manual_chunks": preserve_manual_chunks},
                    error_message="目标知识库不存在",
                    log_line="ERROR: 目标知识库不存在",
                )
                return {"status": "missing_kb", "kb_id": kb_id}

            cfg = await config_service.get_effective_config(db, use_cache=False)
            label_mode = "重新切分与索引" if eff_mode == "rechunk" else "重算向量"
            job_name = f"知识库「{kb.name}」{label_mode}"
            base_meta = {
                "kb_id": kb.id,
                "kb_name": kb.name,
                "mode": eff_mode,
                "preserve_manual_chunks": preserve_manual_chunks,
            }

            if eff_mode == "reembed":
                chunks = (
                    await db.execute(
                        select(DocumentChunk)
                        .where(DocumentChunk.kb_id == kb_id)
                        .order_by(DocumentChunk.doc_id.asc(), DocumentChunk.chunk_index.asc())
                    )
                ).scalars().all()
                total = len(chunks)
                await job_service.upsert_job(
                    job_id,
                    job_type="kb_reindex",
                    name=job_name,
                    status="running",
                    progress=0,
                    processed=0,
                    total=total,
                    target_id=kb_id,
                    triggered_by=triggered_by or "系统",
                    metadata=base_meta,
                    log_line=f"准备为 {total} 个分片重算向量",
                )
                if total == 0:
                    await job_service.upsert_job(
                        job_id,
                        job_type="kb_reindex",
                        name=job_name,
                        status="completed",
                        progress=100,
                        processed=0,
                        total=0,
                        target_id=kb_id,
                        triggered_by=triggered_by or "系统",
                        metadata=base_meta,
                        log_line="当前知识库无分片需要重算",
                    )
                    task_ok = True
                    return {"status": "completed", "kb_id": kb_id, "mode": eff_mode, "done": 0, "total": 0, "dim": 0}

                emb_status = embedding_service.get_embedding_status(cfg)
                if not emb_status.get("ready"):
                    err_msg = f"嵌入引擎未就绪（{emb_status.get('reason') or 'unknown'}），请先配置嵌入模型"
                    await job_service.upsert_job(
                        job_id,
                        job_type="kb_reindex",
                        name=job_name,
                        status="failed",
                        progress=0,
                        processed=0,
                        total=total,
                        target_id=kb_id,
                        triggered_by=triggered_by or "系统",
                        metadata=base_meta,
                        error_message=err_msg,
                        log_line=f"ERROR: {err_msg}",
                    )
                    return {"status": "failed", "kb_id": kb_id, "error": err_msg}

                batch_size = 32
                done = 0
                dim = 0
                model_name = ""
                try:
                    for i in range(0, total, batch_size):
                        if await redis_manager.is_job_cancelled(job_id):
                            await job_service.upsert_job(
                                job_id,
                                job_type="kb_reindex",
                                name=job_name,
                                status="cancelled",
                                progress=round((done / total) * 100),
                                processed=done,
                                total=total,
                                target_id=kb_id,
                                triggered_by=triggered_by or "系统",
                                metadata={**base_meta, "dim": dim, "model": model_name},
                                error_message="任务已由管理员中止",
                                log_line=f"检测到中止信号，已停止（{done}/{total}）",
                            )
                            task_ok = True
                            return {"status": "cancelled", "kb_id": kb_id, "done": done, "total": total}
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
                        await job_service.upsert_job(
                            job_id,
                            job_type="kb_reindex",
                            name=job_name,
                            status="running",
                            progress=min(99, pct),
                            processed=done,
                            total=total,
                            target_id=kb_id,
                            triggered_by=triggered_by or "系统",
                            metadata={**base_meta, "dim": dim, "model": model_name},
                            log_line=f"已重算 {done}/{total} 个分片向量",
                        )

                    if dim > 0 and is_postgres_session(db):
                        await ensure_hnsw_index(db, dim)

                    now = datetime.now(UTC)
                    docs = (
                        await db.execute(select(Document).where(Document.kb_id == kb_id))
                    ).scalars().all()
                    for doc in docs:
                        if doc.status == "ready" or doc.chunk_count > 0:
                            doc.embedding_model = model_name
                            doc.embedding_dim = dim
                            doc.last_indexed_at = now
                    if dim > 0 and model_name:
                        kb.embedding_model = model_name
                    await db.commit()

                    await job_service.upsert_job(
                        job_id,
                        job_type="kb_reindex",
                        name=job_name,
                        status="completed",
                        progress=100,
                        processed=done,
                        total=total,
                        target_id=kb_id,
                        triggered_by=triggered_by or "系统",
                        metadata={**base_meta, "dim": dim, "model": model_name},
                        log_line=f"重算向量完成（model={model_name}, dim={dim}）",
                    )
                    task_ok = True
                    return {"status": "completed", "kb_id": kb_id, "mode": eff_mode, "done": done, "total": total, "dim": dim}
                except Exception as exc:
                    await db.rollback()
                    err_msg = str(exc)[:500]
                    logger.exception("kb_reembed_failed", job_id=job_id, kb_id=kb_id, error=err_msg)
                    await job_service.upsert_job(
                        job_id,
                        job_type="kb_reindex",
                        name=job_name,
                        status="failed",
                        progress=0,
                        processed=done,
                        total=total,
                        target_id=kb_id,
                        triggered_by=triggered_by or "系统",
                        metadata=base_meta,
                        error_message=err_msg,
                        log_line=f"ERROR: {err_msg[:200]}",
                    )
                    raise

            # eff_mode == "rechunk"
            docs = (
                await db.execute(
                    select(Document).where(Document.kb_id == kb_id).order_by(Document.created_at.asc())
                )
            ).scalars().all()
            total_docs = len(docs)
            await job_service.upsert_job(
                job_id,
                job_type="kb_reindex",
                name=job_name,
                status="running",
                progress=0,
                processed=0,
                total=total_docs,
                target_id=kb_id,
                triggered_by=triggered_by or "系统",
                metadata=base_meta,
                log_line=f"准备按策略 {kb.chunk_strategy} 重新切分 {total_docs} 篇文档",
            )
            if total_docs == 0:
                await job_service.upsert_job(
                    job_id,
                    job_type="kb_reindex",
                    name=job_name,
                    status="completed",
                    progress=100,
                    processed=0,
                    total=0,
                    target_id=kb_id,
                    triggered_by=triggered_by or "系统",
                    metadata=base_meta,
                    log_line="当前知识库无文档可重新切分",
                )
                task_ok = True
                return {"status": "completed", "kb_id": kb_id, "mode": eff_mode, "done": 0, "total": 0, "skipped": 0}

            storage = get_doc_storage()
            is_pg = is_postgres_session(db)
            emb_status = embedding_service.get_embedding_status(cfg)
            emb_ready = bool(emb_status.get("ready"))
            done_docs = 0
            skipped_docs = 0
            last_dim = 0
            last_model = str(cfg.get("embedding_model") or "")
            chunk_size = int(kb.chunk_size or cfg.get("chunk_size") or 1000)
            chunk_overlap = int(kb.chunk_overlap or cfg.get("chunk_overlap") or 200)
            chunk_strategy = str(kb.chunk_strategy or "smart_markdown")
            custom_separator = str(kb.custom_separator or "")

            try:
                for doc in docs:
                    if await redis_manager.is_job_cancelled(job_id):
                        await job_service.upsert_job(
                            job_id,
                            job_type="kb_reindex",
                            name=job_name,
                            status="cancelled",
                            progress=round((done_docs / total_docs) * 100),
                            processed=done_docs,
                            total=total_docs,
                            target_id=kb_id,
                            triggered_by=triggered_by or "系统",
                            metadata={**base_meta, "skipped": skipped_docs},
                            error_message="任务已由管理员中止",
                            log_line=f"检测到中止信号，已停止（{done_docs}/{total_docs}）",
                        )
                        task_ok = True
                        return {"status": "cancelled", "kb_id": kb_id, "done": done_docs, "total": total_docs, "skipped": skipped_docs}

                    try:
                        file_path = storage.resolve_path(doc.storage_key)
                    except Exception:
                        skipped_docs += 1
                        done_docs += 1
                        continue
                    if not file_path.is_file():
                        logger.warning("kb_rechunk_missing_file", kb_id=kb_id, doc_id=doc.id, key=doc.storage_key)
                        skipped_docs += 1
                        done_docs += 1
                        await job_service.upsert_job(
                            job_id,
                            job_type="kb_reindex",
                            name=job_name,
                            status="running",
                            progress=min(99, round((done_docs / total_docs) * 100)),
                            processed=done_docs,
                            total=total_docs,
                            target_id=kb_id,
                            triggered_by=triggered_by or "系统",
                            metadata={**base_meta, "skipped": skipped_docs},
                            log_line=f"跳过缺失原文件的文档：{doc.filename}",
                        )
                        continue

                    content = await asyncio.to_thread(parse_file, file_path)
                    if not content or not content.strip():
                        skipped_docs += 1
                        done_docs += 1
                        continue

                    manual_chunks: list[DocumentChunk] = []
                    if preserve_manual_chunks:
                        manual_chunks = list(
                            (
                                await db.execute(
                                    select(DocumentChunk)
                                    .where(
                                        DocumentChunk.doc_id == doc.id,
                                        DocumentChunk.is_edited.is_(True),
                                    )
                                    .order_by(DocumentChunk.chunk_index.asc())
                                )
                            ).scalars().all()
                        )
                    preserved_snapshots = [
                        {
                            "content": mc.content,
                            "search_tokens": mc.search_tokens,
                            "token_count": int(mc.token_count or 0),
                            "chunk_metadata": dict(mc.chunk_metadata) if isinstance(mc.chunk_metadata, dict) else {},
                            "embedding": mc.embedding,
                            "embedding_dim": int(mc.embedding_dim or 0),
                            "embedding_model": mc.embedding_model or "",
                            "is_enabled": bool(mc.is_enabled),
                        }
                        for mc in manual_chunks
                    ]

                    new_chunks = await asyncio.to_thread(
                        chunk_text,
                        content,
                        chunk_size=chunk_size,
                        chunk_overlap=chunk_overlap,
                        is_markdown=(doc.content_type in ("md", "markdown", "pdf")),
                        base_metadata={
                            "source": doc.filename,
                            "doc_id": doc.id,
                            "kb_id": doc.kb_id,
                            "file_hash": doc.file_hash,
                        },
                        strategy=chunk_strategy,
                        custom_separator=custom_separator,
                    )

                    vectors: list[list[float]] = []
                    dim = 0
                    embed_model = str(cfg.get("embedding_model") or "")
                    if emb_ready and new_chunks:
                        vectors, dim, embed_model = await embedding_service.embed_texts(
                            [c.content for c in new_chunks], cfg
                        )
                        if dim > 0:
                            last_dim = dim
                            last_model = embed_model

                    await db.execute(delete(DocumentChunk).where(DocumentChunk.doc_id == doc.id))
                    rows: list[DocumentChunk] = []
                    total_tokens = 0
                    for idx, ch in enumerate(new_chunks):
                        vec = vectors[idx] if idx < len(vectors) else None
                        total_tokens += int(ch.token_count or 0)
                        rows.append(
                            DocumentChunk(
                                id=str(uuid.uuid4()),
                                doc_id=doc.id,
                                kb_id=doc.kb_id,
                                chunk_index=idx,
                                content=ch.content,
                                search_tokens=ch.search_tokens,
                                token_count=ch.token_count,
                                chunk_metadata=ch.metadata,
                                embedding=vec,
                                embedding_dim=dim if vec else 0,
                                embedding_model=embed_model if vec else "",
                                is_enabled=True,
                                is_edited=False,
                            )
                        )
                    base_idx = len(rows)
                    for offset, snap in enumerate(preserved_snapshots):
                        total_tokens += snap["token_count"]
                        snap_meta = {**snap["chunk_metadata"], "chunk_index": base_idx + offset}
                        rows.append(
                            DocumentChunk(
                                id=str(uuid.uuid4()),
                                doc_id=doc.id,
                                kb_id=doc.kb_id,
                                chunk_index=base_idx + offset,
                                content=snap["content"],
                                search_tokens=snap["search_tokens"],
                                token_count=snap["token_count"],
                                chunk_metadata=snap_meta,
                                embedding=snap["embedding"],
                                embedding_dim=snap["embedding_dim"],
                                embedding_model=snap["embedding_model"],
                                is_enabled=snap["is_enabled"],
                                is_edited=True,
                            )
                        )
                    db.add_all(rows)
                    await db.flush()
                    if is_pg:
                        await db.execute(
                            text(
                                "UPDATE document_chunks "
                                "SET search_vector = to_tsvector('simple', search_tokens) "
                                "WHERE doc_id = :doc_id"
                            ),
                            {"doc_id": doc.id},
                        )
                    doc.chunk_count = len(rows)
                    doc.char_count = len(content)
                    doc.token_count = total_tokens
                    doc.embedding_model = embed_model if (dim > 0 and vectors) else doc.embedding_model
                    doc.embedding_dim = dim if vectors else doc.embedding_dim
                    doc.last_indexed_at = datetime.now(UTC)
                    doc.status = "ready"
                    doc.progress = 100
                    doc.error_message = ""
                    await db.commit()
                    done_docs += 1
                    await job_service.upsert_job(
                        job_id,
                        job_type="kb_reindex",
                        name=job_name,
                        status="running",
                        progress=min(99, round((done_docs / total_docs) * 100)),
                        processed=done_docs,
                        total=total_docs,
                        target_id=kb_id,
                        triggered_by=triggered_by or "系统",
                        metadata={**base_meta, "skipped": skipped_docs, "dim": last_dim, "model": last_model},
                        log_line=f"已完成文档重切分：{doc.filename}（{len(rows)} 片，保留手工修订 {len(preserved_snapshots)} 片）",
                    )

                if last_dim > 0 and is_pg:
                    await ensure_hnsw_index(db, last_dim)
                if last_dim > 0 and last_model:
                    kb.embedding_model = last_model
                    await db.commit()

                await job_service.upsert_job(
                    job_id,
                    job_type="kb_reindex",
                    name=job_name,
                    status="completed",
                    progress=100,
                    processed=done_docs,
                    total=total_docs,
                    target_id=kb_id,
                    triggered_by=triggered_by or "系统",
                    metadata={**base_meta, "skipped": skipped_docs, "dim": last_dim, "model": last_model},
                    log_line=f"知识库重切分完成（处理 {done_docs}/{total_docs}，跳过 {skipped_docs}）",
                )
                task_ok = True
                return {
                    "status": "completed",
                    "kb_id": kb_id,
                    "mode": eff_mode,
                    "done": done_docs,
                    "total": total_docs,
                    "skipped": skipped_docs,
                    "dim": last_dim,
                }
            except Exception as exc:
                await db.rollback()
                err_msg = str(exc)[:500]
                logger.exception("kb_rechunk_failed", job_id=job_id, kb_id=kb_id, error=err_msg)
                await job_service.upsert_job(
                    job_id,
                    job_type="kb_reindex",
                    name=job_name,
                    status="failed",
                    progress=0,
                    processed=done_docs,
                    total=total_docs,
                    target_id=kb_id,
                    triggered_by=triggered_by or "系统",
                    metadata={**base_meta, "skipped": skipped_docs},
                    error_message=err_msg,
                    log_line=f"ERROR: {err_msg[:200]}",
                )
                raise
    finally:
        await redis_manager.clear_job_cancel(job_id)
        record_worker_task_end(task_ok)


@broker.task
async def process_document_task(doc_id: str) -> dict[str, Any]:
    return await run_process_document(doc_id)


@broker.task
async def reindex_all_documents_task(job_id: str, triggered_by: str = "") -> dict[str, Any]:
    return await run_reindex_all(job_id, triggered_by=triggered_by)


@broker.task
async def reindex_kb_task(
    job_id: str,
    kb_id: str,
    mode: str = "reembed",
    preserve_manual_chunks: bool = True,
    triggered_by: str = "",
) -> dict[str, Any]:
    return await run_reindex_kb(
        job_id,
        kb_id,
        mode=mode,
        preserve_manual_chunks=preserve_manual_chunks,
        triggered_by=triggered_by,
    )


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
