"""Background jobs (Batches) service: pagination/stats, async retry, cancellation, cleanup, worker diagnostics, and SSE events."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import structlog
from sqlalchemy import desc, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import AsyncSessionLocal
from app.core.exceptions import BadRequestError, NotFoundError
from app.core.redis import redis_manager
from app.models.platform import BackgroundJob, EvalRun

logger = structlog.get_logger(__name__)

# Strong references for in-process fallback background tasks so GC cannot cancel them
_bg_job_tasks: set[asyncio.Task[Any]] = set()
_STALE_RUNNING_MINUTES = 15


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(dt: datetime | None) -> str:
    return dt.isoformat() if dt else ""


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt


def _format_duration_label(started_at: datetime | None, finished_at: datetime | None) -> str:
    s_dt = _ensure_utc(started_at)
    if s_dt is None:
        return "-"
    f_dt = _ensure_utc(finished_at) or _now()
    secs = max(0, int((f_dt - s_dt).total_seconds()))
    return f"{secs // 60:02d}:{secs % 60:02d}"


def _serialize_job(j: BackgroundJob) -> dict[str, Any]:
    return {
        "id": j.id,
        "job_type": j.job_type,
        "name": j.name,
        "status": j.status,
        "progress": int(j.progress or 0),
        "processed": int(j.processed or 0),
        "total": int(j.total or 0),
        "target_id": j.target_id or "",
        "triggered_by": j.triggered_by or "",
        "logs": list(j.logs) if isinstance(j.logs, list) else [],
        "error_message": j.error_message or "",
        "retry_count": int(j.retry_count or 0),
        "cancel_requested": bool(j.cancel_requested),
        "metadata": dict(j.job_metadata) if isinstance(j.job_metadata, dict) else {},
        "duration_label": _format_duration_label(j.started_at, j.finished_at),
        "started_at": _iso(j.started_at) or None,
        "finished_at": _iso(j.finished_at) or None,
        "created_at": _iso(j.created_at),
        "updated_at": _iso(j.updated_at),
    }


def _operator_name(user: dict[str, Any] | None) -> str:
    if not user:
        return "系统"
    return str(user.get("display_name") or user.get("username") or "管理员")


async def _dispatch_job_execution(
    job_type: str,
    job_id: str,
    target_id: str,
    *,
    triggered_by: str = "",
    user_id: str | None = None,
    username: str | None = None,
) -> None:
    from app.services import eval_service
    from app.workers.tasks import (
        process_document_task,
        reindex_all_documents_task,
        run_eval_job_task,
        run_process_document,
        run_reindex_all,
    )

    async def _run_local() -> None:
        if job_type == "doc_ingest" and target_id:
            await run_process_document(target_id)
        elif job_type == "eval_run" and target_id:
            await eval_service.execute_eval_run(
                target_id, user_id=user_id, username=username
            )
        elif job_type == "embedding_reindex":
            try:
                await run_reindex_all(target_id or job_id, triggered_by=triggered_by)
            except Exception as exc:
                # run_reindex_all already persists failed state; avoid propagating 500 on manual trigger/retry
                logger.warning("reindex_job_failed_handled", job_id=job_id, error=str(exc)[:240])
        elif job_type == "kb_reindex" and target_id:
            from app.workers.tasks import run_reindex_kb

            mode = "reembed"
            preserve_manual = True
            async with AsyncSessionLocal() as meta_db:
                row = (
                    await meta_db.execute(select(BackgroundJob).where(BackgroundJob.id == job_id))
                ).scalar_one_or_none()
                if row and isinstance(row.job_metadata, dict):
                    mode = str(row.job_metadata.get("mode") or "reembed")
                    preserve_manual = bool(row.job_metadata.get("preserve_manual_chunks", True))
            try:
                await run_reindex_kb(
                    job_id,
                    target_id,
                    mode=mode,
                    preserve_manual_chunks=preserve_manual,
                    triggered_by=triggered_by,
                )
            except Exception as exc:
                logger.warning("kb_reindex_job_failed_handled", job_id=job_id, error=str(exc)[:240])
        else:
            async with AsyncSessionLocal() as fix_db:
                row = (
                    await fix_db.execute(select(BackgroundJob).where(BackgroundJob.id == job_id))
                ).scalar_one_or_none()
                if row:
                    row.status = "completed"
                    row.progress = 100
                    row.finished_at = _now()
                    await fix_db.commit()
                    await redis_manager.publish_job_event(_serialize_job(row))

    if settings.taskiq_inmemory or settings.testing:
        await _run_local()
        return

    heartbeat = await redis_manager.get_worker_heartbeat()
    if heartbeat:
        try:
            if job_type == "doc_ingest" and target_id:
                await process_document_task.kiq(target_id)
                return
            if job_type == "eval_run" and target_id:
                await run_eval_job_task.kiq(target_id, user_id, username, False)
                return
            if job_type == "embedding_reindex":
                await reindex_all_documents_task.kiq(target_id or job_id, triggered_by)
                return
            if job_type == "kb_reindex" and target_id:
                from app.workers.tasks import reindex_kb_task

                mode = "reembed"
                preserve_manual = True
                async with AsyncSessionLocal() as meta_db:
                    row = (
                        await meta_db.execute(select(BackgroundJob).where(BackgroundJob.id == job_id))
                    ).scalar_one_or_none()
                    if row and isinstance(row.job_metadata, dict):
                        mode = str(row.job_metadata.get("mode") or "reembed")
                        preserve_manual = bool(row.job_metadata.get("preserve_manual_chunks", True))
                await reindex_kb_task.kiq(job_id, target_id, mode, preserve_manual, triggered_by)
                return
        except Exception as exc:
            logger.warning("job_taskiq_enqueue_fallback", job_id=job_id, error=str(exc)[:200])

    task = asyncio.create_task(_run_local())
    _bg_job_tasks.add(task)
    task.add_done_callback(_bg_job_tasks.discard)


async def upsert_job(
    job_id: str,
    *,
    job_type: str,
    name: str,
    status: str,
    progress: int = 0,
    processed: int = 0,
    total: int = 0,
    target_id: str = "",
    triggered_by: str = "系统",
    log_line: str = "",
    error_message: str | None = None,
    metadata: dict[str, Any] | None = None,
    retry_count: int | None = None,
    cancel_requested: bool | None = None,
) -> None:
    try:
        async with AsyncSessionLocal() as db:
            job = (
                await db.execute(select(BackgroundJob).where(BackgroundJob.id == job_id))
            ).scalar_one_or_none()
            now = _now()
            stamp = now.strftime("%H:%M:%S")
            if job is None:
                job = BackgroundJob(
                    id=job_id,
                    job_type=job_type,
                    name=name[:240],
                    status=status,
                    progress=max(0, min(100, int(progress))),
                    processed=max(0, int(processed)),
                    total=max(0, int(total)),
                    target_id=target_id[:64],
                    triggered_by=(triggered_by or "系统")[:100],
                    logs=[f"[{stamp}] {log_line}"] if log_line else [],
                    error_message=(error_message or "")[:500],
                    retry_count=max(0, int(retry_count or 0)),
                    cancel_requested=bool(cancel_requested) if cancel_requested is not None else False,
                    job_metadata=dict(metadata) if metadata else {},
                    started_at=now if status == "running" else None,
                    finished_at=now if status in ("completed", "failed", "cancelled") else None,
                )
                db.add(job)
            else:
                job.status = status
                job.progress = max(0, min(100, int(progress)))
                job.processed = max(0, int(processed))
                if total:
                    job.total = max(0, int(total))
                if name:
                    job.name = name[:240]
                if triggered_by and (not job.triggered_by or job.triggered_by == "系统"):
                    job.triggered_by = triggered_by[:100]
                if error_message is not None:
                    job.error_message = error_message[:500]
                elif status in ("queued", "running"):
                    job.error_message = ""
                if retry_count is not None:
                    job.retry_count = max(0, int(retry_count))
                if cancel_requested is not None:
                    job.cancel_requested = bool(cancel_requested)
                if metadata:
                    existing_meta = dict(job.job_metadata) if isinstance(job.job_metadata, dict) else {}
                    existing_meta.update(metadata)
                    job.job_metadata = existing_meta
                if status == "running":
                    if job.started_at is None:
                        job.started_at = now
                    job.finished_at = None
                elif status == "queued":
                    job.finished_at = None
                elif status in ("completed", "failed", "cancelled"):
                    job.finished_at = now
                if log_line:
                    job.logs = [*(job.logs or []), f"[{stamp}] {log_line}"][-150:]
            await db.commit()
            await db.refresh(job)
            payload = _serialize_job(job)
        await redis_manager.publish_job_event(payload)
    except Exception:
        # Non-fatal tracking error should never disrupt worker pipelines
        return


def _compute_stats(all_rows: list[BackgroundJob]) -> dict[str, Any]:
    counts = {"queued": 0, "running": 0, "completed": 0, "failed": 0, "cancelled": 0}
    by_type: dict[str, int] = {"doc_ingest": 0, "embedding_reindex": 0, "eval_run": 0}
    durations: list[float] = []

    for row in all_rows:
        st = row.status
        if st in counts:
            counts[st] += 1
        jt = row.job_type
        by_type[jt] = by_type.get(jt, 0) + 1
        s_dt = _ensure_utc(row.started_at)
        f_dt = _ensure_utc(row.finished_at)
        if s_dt and f_dt and f_dt >= s_dt:
            durations.append((f_dt - s_dt).total_seconds())

    denom = counts["completed"] + counts["failed"]
    success_rate = round((counts["completed"] * 100) / denom) if denom > 0 else 100
    avg_duration_seconds = round(sum(durations) / len(durations), 1) if durations else 0.0

    return {
        "total": len(all_rows),
        "queued": counts["queued"],
        "running": counts["running"],
        "active": counts["queued"] + counts["running"],
        "completed": counts["completed"],
        "failed": counts["failed"],
        "cancelled": counts["cancelled"],
        "success_rate": success_rate,
        "avg_duration_seconds": avg_duration_seconds,
        "by_type": by_type,
    }


async def list_jobs_page(
    db: AsyncSession,
    *,
    status: str = "",
    job_type: str = "",
    q: str = "",
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    all_rows = (
        await db.execute(select(BackgroundJob).order_by(desc(BackgroundJob.created_at)))
    ).scalars().all()
    stats = _compute_stats(list(all_rows))

    stmt = select(BackgroundJob)
    st_clean = status.strip().lower()
    if st_clean == "active":
        stmt = stmt.where(BackgroundJob.status.in_(("queued", "running")))
    elif st_clean == "failed_or_cancelled":
        stmt = stmt.where(BackgroundJob.status.in_(("failed", "cancelled")))
    elif st_clean:
        stmt = stmt.where(BackgroundJob.status == st_clean)

    jt_clean = job_type.strip()
    if jt_clean:
        stmt = stmt.where(BackgroundJob.job_type == jt_clean)

    q_clean = q.strip()
    if q_clean:
        pat = f"%{q_clean}%"
        stmt = stmt.where(
            or_(
                BackgroundJob.name.ilike(pat),
                BackgroundJob.id.ilike(pat),
                BackgroundJob.triggered_by.ilike(pat),
                BackgroundJob.error_message.ilike(pat),
            )
        )

    matched_rows = (
        await db.execute(stmt.order_by(desc(BackgroundJob.created_at)))
    ).scalars().all()
    total = len(matched_rows)
    safe_page = max(1, int(page))
    safe_size = max(1, min(100, int(page_size)))
    start = (safe_page - 1) * safe_size
    page_rows = matched_rows[start : start + safe_size]

    return {
        "items": [_serialize_job(j) for j in page_rows],
        "total": total,
        "page": safe_page,
        "page_size": safe_size,
        "stats": stats,
    }


async def list_jobs(db: AsyncSession, *, status: str = "") -> list[dict[str, Any]]:
    page_data = await list_jobs_page(db, status=status, page=1, page_size=100)
    return page_data["items"]


async def get_job(db: AsyncSession, job_id: str) -> dict[str, Any]:
    j = (
        await db.execute(select(BackgroundJob).where(BackgroundJob.id == job_id))
    ).scalar_one_or_none()
    if not j:
        raise NotFoundError("异步任务不存在")
    return _serialize_job(j)


async def get_worker_diagnostics(db: AsyncSession) -> dict[str, Any]:
    in_memory = bool(settings.taskiq_inmemory or settings.testing)
    nodes = await redis_manager.list_worker_nodes()
    all_rows = (await db.execute(select(BackgroundJob))).scalars().all()
    stale_cutoff = _now() - timedelta(minutes=_STALE_RUNNING_MINUTES)

    queued_count = 0
    running_count = 0
    stale_running_count = 0
    for r in all_rows:
        if r.status == "queued":
            queued_count += 1
        elif r.status == "running":
            running_count += 1
            upd = _ensure_utc(r.updated_at or r.started_at or r.created_at)
            if upd and upd < stale_cutoff:
                stale_running_count += 1

    worker_alive = True if in_memory else bool(nodes)
    return {
        "broker_mode": "in_memory" if in_memory else "redis_streams",
        "worker_alive": worker_alive,
        "nodes": nodes,
        "queued_count": queued_count,
        "running_count": running_count,
        "stale_running_count": stale_running_count,
        "checked_at": _now().isoformat(),
    }


async def retry_job(
    db: AsyncSession,
    job_id: str,
    *,
    user: dict[str, Any] | None = None,
) -> dict[str, Any]:
    j = (
        await db.execute(select(BackgroundJob).where(BackgroundJob.id == job_id))
    ).scalar_one_or_none()
    if not j:
        raise NotFoundError("异步任务不存在")

    operator = _operator_name(user)
    next_retry = int(j.retry_count or 0) + 1
    j.status = "queued"
    j.progress = 0
    j.processed = 0
    j.error_message = ""
    j.started_at = None
    j.finished_at = None
    j.cancel_requested = False
    j.retry_count = next_retry
    j.logs = [
        *(j.logs or []),
        f"[{_now().strftime('%H:%M:%S')}] {operator} 手动触发第 {next_retry} 次重试",
    ][-150:]
    job_type = j.job_type
    target_id = j.target_id or ""
    await db.commit()
    await db.refresh(j)

    await redis_manager.clear_job_cancel(job_id)
    if job_type == "eval_run" and target_id:
        await redis_manager.clear_eval_cancel(target_id)
    await redis_manager.publish_job_event(_serialize_job(j))

    await _dispatch_job_execution(
        job_type,
        job_id,
        target_id,
        triggered_by=operator,
        user_id=(user or {}).get("user_id"),
        username=(user or {}).get("username"),
    )

    await db.refresh(j)
    return _serialize_job(j)


async def batch_retry_jobs(
    db: AsyncSession,
    *,
    job_ids: list[str] | None = None,
    retry_all_failed: bool = False,
    user: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if retry_all_failed:
        targets = (
            await db.execute(select(BackgroundJob).where(BackgroundJob.status == "failed"))
        ).scalars().all()
    elif job_ids:
        targets = (
            await db.execute(select(BackgroundJob).where(BackgroundJob.id.in_(job_ids)))
        ).scalars().all()
    else:
        raise BadRequestError("请指定待重试的任务或勾选重试全部失败任务")

    retried_ids: list[str] = []
    skipped = 0
    for j in targets:
        if j.status in ("queued", "running"):
            skipped += 1
            continue
        await retry_job(db, j.id, user=user)
        retried_ids.append(j.id)

    return {
        "retried_count": len(retried_ids),
        "skipped_count": skipped,
        "job_ids": retried_ids,
    }


async def cancel_job(
    db: AsyncSession,
    job_id: str,
    *,
    force: bool = False,
    user: dict[str, Any] | None = None,
) -> dict[str, Any]:
    j = (
        await db.execute(select(BackgroundJob).where(BackgroundJob.id == job_id))
    ).scalar_one_or_none()
    if not j:
        raise NotFoundError("异步任务不存在")
    if j.status not in ("queued", "running"):
        raise BadRequestError("仅排队中或运行中的任务支持中止")

    operator = _operator_name(user)
    stamp = _now().strftime("%H:%M:%S")
    j.cancel_requested = True
    await redis_manager.request_job_cancel(job_id)

    if j.job_type == "eval_run" and j.target_id:
        await redis_manager.request_eval_cancel(j.target_id)
        if j.status == "queued" or force:
            ev = (
                await db.execute(select(EvalRun).where(EvalRun.id == j.target_id))
            ).scalar_one_or_none()
            if ev and ev.status in ("queued", "running"):
                ev.status = "cancelled"
                ev.error_message = f"任务已由 {operator} 中止"
                ev.finished_at = _now()

    if j.status == "queued" or force:
        j.status = "cancelled"
        j.finished_at = _now()
        j.error_message = f"任务已由 {operator}{'强制' if force else ''}中止"
        j.logs = [
            *(j.logs or []),
            f"[{stamp}] {operator}{'强制' if force else ''}中止任务",
        ][-150:]
    else:
        j.logs = [
            *(j.logs or []),
            f"[{stamp}] {operator} 已发送中止信号，等待当前阶段安全退出",
        ][-150:]

    await db.commit()
    await db.refresh(j)
    serialized = _serialize_job(j)
    await redis_manager.publish_job_event(serialized)
    return serialized


async def delete_job(db: AsyncSession, job_id: str) -> None:
    j = (
        await db.execute(select(BackgroundJob).where(BackgroundJob.id == job_id))
    ).scalar_one_or_none()
    if not j:
        raise NotFoundError("异步任务不存在")
    if j.status == "running":
        raise BadRequestError("运行中的任务无法直接删除，请先中止")
    await db.delete(j)
    await db.commit()


async def cleanup_jobs(
    db: AsyncSession,
    *,
    statuses: list[str] | None = None,
    older_than_days: int = 0,
    job_ids: list[str] | None = None,
) -> dict[str, Any]:
    allowed_terminal = ("completed", "failed", "cancelled")
    if job_ids:
        rows = (
            await db.execute(
                select(BackgroundJob).where(
                    BackgroundJob.id.in_(job_ids),
                    BackgroundJob.status.notin_(("queued", "running")),
                )
            )
        ).scalars().all()
    else:
        eff_statuses = [s for s in (statuses or list(allowed_terminal)) if s in allowed_terminal]
        if not eff_statuses:
            raise BadRequestError("请至少选择一个终态（已完成/失败/已中止）")
        stmt = select(BackgroundJob).where(BackgroundJob.status.in_(eff_statuses))
        if older_than_days > 0:
            cutoff = _now() - timedelta(days=int(older_than_days))
            stmt = stmt.where(BackgroundJob.created_at < cutoff)
        rows = (await db.execute(stmt)).scalars().all()

    deleted = len(rows)
    for row in rows:
        await db.delete(row)
    await db.commit()
    return {"deleted_count": deleted}


async def trigger_reindex_job(
    db: AsyncSession,
    *,
    user: dict[str, Any],
) -> dict[str, Any]:
    job_id = f"reindex-{uuid.uuid4().hex[:8]}"
    operator = _operator_name(user)
    stamp = _now().strftime("%H:%M:%S")
    job = BackgroundJob(
        id=job_id,
        job_type="embedding_reindex",
        name="知识库全量向量重索引",
        status="queued",
        progress=0,
        processed=0,
        total=0,
        target_id=job_id,
        triggered_by=operator[:100],
        logs=[f"[{stamp}] {operator} 从运维控制台发起全量向量重索引"],
        error_message="",
        retry_count=0,
        cancel_requested=False,
        job_metadata={"source": "batches_console"},
    )
    db.add(job)
    await db.commit()
    await db.refresh(job)
    await redis_manager.publish_job_event(_serialize_job(job))

    await _dispatch_job_execution(
        "embedding_reindex",
        job_id,
        job_id,
        triggered_by=operator,
        user_id=user.get("user_id"),
        username=user.get("username"),
    )

    await db.refresh(job)
    return _serialize_job(job)
