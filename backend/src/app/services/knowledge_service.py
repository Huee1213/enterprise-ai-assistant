"""Multi-knowledge-base governance, ACL, document lifecycle, chunk CRUD, storage diagnostics, and eval bridge."""

from __future__ import annotations

import asyncio
import hashlib
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import ensure_hnsw_index, is_postgres_session
from app.core.exceptions import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from app.core.storage import get_doc_storage
from app.documents.chunker import (
    SUPPORTED_CHUNK_STRATEGIES,
    estimate_tokens,
    tokenize_for_search,
)
from app.documents.parser import (
    CSV_EXTENSIONS,
    HTML_EXTENSIONS,
    SUPPORTED_EXTENSIONS,
    TEXT_EXTENSIONS,
)
from app.models.knowledge import Document, DocumentChunk, KBMember, KnowledgeBase
from app.models.platform import AgentProfile, ApiKey, EvalDataset
from app.models.user import User
from app.services import config_service, embedding_service
from app.services.retrieval_service import get_allowed_kb_ids

VALID_VISIBILITIES = ("public", "department", "private", "restricted")
VALID_DUPLICATE_POLICIES = ("keep_both", "skip", "overwrite", "reject")
VALID_BATCH_ACTIONS = ("enable", "disable", "retry", "delete", "move")
VALID_KB_ROLES = ("viewer", "editor", "owner")


def _iso(dt: datetime | None) -> str:
    return dt.isoformat() if dt else ""


def _clean_str_list(raw: list[Any] | None, *, max_items: int = 30, max_len: int = 80) -> list[str]:
    if not raw or not isinstance(raw, list):
        return []
    seen: set[str] = set()
    out: list[str] = []
    for item in raw:
        val = str(item or "").strip()[:max_len]
        if val and val not in seen:
            seen.add(val)
            out.append(val)
            if len(out) >= max_items:
                break
    return out


def _normalize_strategy(raw: str | None) -> str:
    val = str(raw or "smart_markdown").strip().lower()
    if val not in SUPPORTED_CHUNK_STRATEGIES:
        raise BadRequestError(
            f"不支持的切分策略: {raw}，可选 {', '.join(SUPPORTED_CHUNK_STRATEGIES)}"
        )
    return val


def _normalize_visibility(raw: str | None) -> str:
    val = str(raw or "public").strip().lower()
    return val if val in VALID_VISIBILITIES else "public"


def _compute_index_health(
    *,
    doc_count: int,
    ready_doc_count: int,
    failed_doc_count: int,
    chunk_count: int,
    vectorized_chunk_count: int,
    has_model_drift: bool,
    emb_ready: bool,
) -> str:
    if doc_count == 0:
        return "empty"
    if failed_doc_count > 0:
        return "error"
    if ready_doc_count > 0 and emb_ready and has_model_drift:
        return "needs_reindex"
    if chunk_count > 0 and 0 < vectorized_chunk_count < chunk_count:
        return "partial_vector"
    if ready_doc_count > 0 and emb_ready and chunk_count > 0 and vectorized_chunk_count == 0:
        return "needs_reindex"
    return "healthy"


def _kb_to_out(
    kb: KnowledgeBase,
    *,
    stats: dict[str, Any] | None = None,
    bindings: dict[str, int] | None = None,
    member_count: int = 0,
    current_emb_model: str = "",
    emb_ready: bool = False,
) -> dict[str, Any]:
    s = stats or {}
    b = bindings or {}
    doc_count = int(s.get("doc_count", 0))
    ready_doc_count = int(s.get("ready_doc_count", 0))
    processing_doc_count = int(s.get("processing_doc_count", 0))
    failed_doc_count = int(s.get("failed_doc_count", 0))
    disabled_doc_count = int(s.get("disabled_doc_count", 0))
    chunk_count = int(s.get("chunk_count", 0))
    vectorized_chunk_count = int(s.get("vectorized_chunk_count", 0))
    storage_bytes = int(s.get("storage_bytes", 0))
    has_drift = bool(s.get("has_model_drift", False))
    if (
        emb_ready
        and current_emb_model
        and ready_doc_count > 0
        and kb.embedding_model
        and kb.embedding_model != current_emb_model
    ):
        has_drift = True

    vector_coverage_pct = (
        round((vectorized_chunk_count / chunk_count) * 100.0, 1) if chunk_count > 0 else 0.0
    )
    index_health = _compute_index_health(
        doc_count=doc_count,
        ready_doc_count=ready_doc_count,
        failed_doc_count=failed_doc_count,
        chunk_count=chunk_count,
        vectorized_chunk_count=vectorized_chunk_count,
        has_model_drift=has_drift,
        emb_ready=emb_ready,
    )
    return {
        "id": kb.id,
        "name": kb.name,
        "description": kb.description,
        "visibility": kb.visibility,
        "allowed_departments": _clean_str_list(kb.allowed_departments),
        "chunk_size": int(kb.chunk_size),
        "chunk_overlap": int(kb.chunk_overlap),
        "chunk_strategy": kb.chunk_strategy or "smart_markdown",
        "custom_separator": kb.custom_separator or "",
        "storage_quota_mb": int(kb.storage_quota_mb) if kb.storage_quota_mb is not None else None,
        "tags": _clean_str_list(kb.tags),
        "is_archived": bool(kb.is_archived),
        "embedding_model": kb.embedding_model or "",
        "doc_count": doc_count,
        "ready_doc_count": ready_doc_count,
        "processing_doc_count": processing_doc_count,
        "failed_doc_count": failed_doc_count,
        "disabled_doc_count": disabled_doc_count,
        "chunk_count": chunk_count,
        "vectorized_chunk_count": vectorized_chunk_count,
        "vector_coverage_pct": vector_coverage_pct,
        "storage_bytes": storage_bytes,
        "member_count": int(member_count),
        "bound_agent_count": int(b.get("agents", 0)),
        "bound_api_key_count": int(b.get("api_keys", 0)),
        "bound_eval_dataset_count": int(b.get("eval_datasets", 0)),
        "index_health": index_health,
        "created_by": kb.created_by,
        "created_at": _iso(kb.created_at),
        "updated_at": _iso(kb.updated_at),
    }


def _doc_to_out(
    doc: Document,
    kb_name: str = "",
    *,
    uploader_name: str = "",
    duplicate_action: str | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": doc.id,
        "kb_id": doc.kb_id,
        "kb_name": kb_name,
        "filename": doc.filename,
        "content_type": doc.content_type,
        "size": int(doc.file_size or 0),
        "file_hash": doc.file_hash or "",
        "status": doc.status,
        "progress": int(doc.progress or 0),
        "error_message": doc.error_message or "",
        "chunk_count": int(doc.chunk_count or 0),
        "is_enabled": bool(doc.is_enabled),
        "source_type": doc.source_type or "upload",
        "tags": _clean_str_list(doc.tags),
        "version": int(doc.version or 1),
        "char_count": int(doc.char_count or 0),
        "token_count": int(doc.token_count or 0),
        "embedding_model": doc.embedding_model or "",
        "embedding_dim": int(doc.embedding_dim or 0),
        "last_indexed_at": _iso(doc.last_indexed_at) or None,
        "uploaded_by": doc.uploaded_by,
        "uploader_name": uploader_name,
        "uploaded_at": _iso(doc.created_at),
        "updated_at": _iso(doc.updated_at),
    }
    if duplicate_action:
        out["duplicate_action"] = duplicate_action
    return out


def _chunk_to_out(c: DocumentChunk) -> dict[str, Any]:
    return {
        "id": c.id,
        "index": int(c.chunk_index),
        "content": c.content,
        "token_count": int(c.token_count or 0),
        "char_count": len(c.content or ""),
        "metadata": dict(c.chunk_metadata) if isinstance(c.chunk_metadata, dict) else {},
        "is_enabled": bool(c.is_enabled),
        "is_edited": bool(c.is_edited),
        "has_vector": bool(c.embedding_dim and c.embedding_dim > 0),
        "embedding_dim": int(c.embedding_dim or 0),
        "embedding_model": c.embedding_model or "",
        "updated_at": _iso(c.updated_at or c.created_at),
    }


async def _collect_kb_binding_counts(
    db: AsyncSession, kb_ids: list[str]
) -> dict[str, dict[str, int]]:
    counts: dict[str, dict[str, int]] = {
        kid: {"agents": 0, "api_keys": 0, "eval_datasets": 0} for kid in kb_ids
    }
    if not kb_ids:
        return counts
    kb_set = set(kb_ids)

    agents = (await db.execute(select(AgentProfile.kb_ids))).scalars().all()
    for arr in agents:
        if isinstance(arr, list):
            for kid in {str(x) for x in arr if str(x) in kb_set}:
                counts[kid]["agents"] += 1

    keys = (await db.execute(select(ApiKey.allowed_kb_ids))).scalars().all()
    for arr in keys:
        if isinstance(arr, list):
            for kid in {str(x) for x in arr if str(x) in kb_set}:
                counts[kid]["api_keys"] += 1

    evals = (await db.execute(select(EvalDataset.default_kb_ids))).scalars().all()
    for arr in evals:
        if isinstance(arr, list):
            for kid in {str(x) for x in arr if str(x) in kb_set}:
                counts[kid]["eval_datasets"] += 1

    return counts


async def _collect_kb_stats(
    db: AsyncSession, kb_ids: list[str], current_emb_model: str
) -> dict[str, dict[str, Any]]:
    stats_map: dict[str, dict[str, Any]] = {}
    if not kb_ids:
        return stats_map

    docs = (
        await db.execute(
            select(
                Document.kb_id,
                Document.status,
                Document.is_enabled,
                Document.file_size,
                Document.chunk_count,
                Document.embedding_model,
                Document.embedding_dim,
            ).where(Document.kb_id.in_(kb_ids))
        )
    ).all()

    for kb_id, status, is_enabled, file_size, _chunk_cnt, doc_emb_model, doc_emb_dim in docs:
        entry = stats_map.setdefault(
            kb_id,
            {
                "doc_count": 0,
                "ready_doc_count": 0,
                "processing_doc_count": 0,
                "failed_doc_count": 0,
                "disabled_doc_count": 0,
                "storage_bytes": 0,
                "chunk_count": 0,
                "vectorized_chunk_count": 0,
                "has_model_drift": False,
            },
        )
        entry["doc_count"] += 1
        entry["storage_bytes"] += int(file_size or 0)
        if not is_enabled:
            entry["disabled_doc_count"] += 1
        if status == "ready":
            entry["ready_doc_count"] += 1
            if current_emb_model and (
                int(doc_emb_dim or 0) == 0
                or (doc_emb_model and doc_emb_model != current_emb_model)
            ):
                entry["has_model_drift"] = True
        elif status == "failed":
            entry["failed_doc_count"] += 1
        elif status in ("pending", "parsing", "embedding"):
            entry["processing_doc_count"] += 1

    chunk_rows = (
        await db.execute(
            select(
                DocumentChunk.kb_id,
                DocumentChunk.embedding_dim,
            ).where(DocumentChunk.kb_id.in_(kb_ids))
        )
    ).all()
    for kb_id, emb_dim in chunk_rows:
        entry = stats_map.setdefault(
            kb_id,
            {
                "doc_count": 0,
                "ready_doc_count": 0,
                "processing_doc_count": 0,
                "failed_doc_count": 0,
                "disabled_doc_count": 0,
                "storage_bytes": 0,
                "chunk_count": 0,
                "vectorized_chunk_count": 0,
                "has_model_drift": False,
            },
        )
        entry["chunk_count"] += 1
        if int(emb_dim or 0) > 0:
            entry["vectorized_chunk_count"] += 1

    return stats_map


async def _get_kb_storage_bytes(db: AsyncSession, kb_id: str) -> int:
    val = (
        await db.execute(
            select(func.coalesce(func.sum(Document.file_size), 0)).where(Document.kb_id == kb_id)
        )
    ).scalar()
    return int(val or 0)


async def _assert_kb_quota(
    db: AsyncSession, kb: KnowledgeBase, projected_bytes: int
) -> None:
    if kb.storage_quota_mb is None or int(kb.storage_quota_mb) <= 0:
        return
    limit_bytes = int(kb.storage_quota_mb) * 1024 * 1024
    if projected_bytes > limit_bytes:
        raise BadRequestError(
            f"知识库「{kb.name}」存储空间超出配额上限（{kb.storage_quota_mb} MB）",
            code="KB_STORAGE_QUOTA_EXCEEDED",
        )


async def _get_user_department(db: AsyncSession, user: dict[str, Any]) -> str:
    raw = user.get("department")
    if raw is not None and str(raw).strip():
        return str(raw).strip()
    user_id = str(user.get("user_id") or user.get("id") or "")
    if user_id:
        db_dept = (
            await db.execute(select(User.department).where(User.id == user_id))
        ).scalar_one_or_none()
        if db_dept and db_dept.strip():
            return db_dept.strip()
    return "默认部门"


# ── Access Control ────────────────────────────────────────────────────────


async def assert_kb_access(
    db: AsyncSession, kb_id: str, user: dict[str, Any], *, admin_bypass: bool = True
) -> KnowledgeBase:
    kb = (
        await db.execute(select(KnowledgeBase).where(KnowledgeBase.id == kb_id))
    ).scalar_one_or_none()
    if not kb:
        raise NotFoundError("知识库不存在")
    allowed = await get_allowed_kb_ids(
        db,
        user,
        [kb_id],
        admin_bypass=admin_bypass,
        include_archived=admin_bypass,
    )
    if not allowed:
        raise ForbiddenError("无权访问该知识库")
    return kb


async def assert_kb_write_access(
    db: AsyncSession, kb_id: str, user: dict[str, Any], *, admin_bypass: bool = True
) -> KnowledgeBase:
    kb = (
        await db.execute(select(KnowledgeBase).where(KnowledgeBase.id == kb_id))
    ).scalar_one_or_none()
    if not kb:
        raise NotFoundError("知识库不存在")

    is_super = bool(user.get("is_super_admin")) or user.get("role") == "super_admin"
    perms = set(user.get("permissions") or [])
    if is_super or (admin_bypass and "knowledge.manage" in perms):
        return kb

    # Enforce read access first (also honors API key allowed_kb_ids)
    key_kb_allowlist = user.get("api_key_allowed_kb_ids")
    if (
        isinstance(key_kb_allowlist, list)
        and len(key_kb_allowlist) > 0
        and kb_id not in {str(x) for x in key_kb_allowlist if x}
    ):
        raise ForbiddenError("API 密钥无权写入该知识库")

    if kb.visibility == "public":
        return kb

    user_id = str(user.get("user_id") or user.get("id") or "")
    if user_id and kb.created_by == user_id:
        return kb

    member_role = (
        await db.execute(
            select(KBMember.role).where(KBMember.kb_id == kb_id, KBMember.user_id == user_id)
        )
    ).scalar_one_or_none()
    if member_role in ("editor", "owner"):
        return kb

    raise ForbiddenError("当前知识库仅允许编辑者或所有者执行写入操作")


# ── Knowledge Bases CRUD & Bindings ───────────────────────────────────────


async def list_knowledge_bases(
    db: AsyncSession,
    user: dict[str, Any],
    *,
    admin_view: bool = False,
    include_archived: bool | None = None,
) -> list[dict[str, Any]]:
    eff_include_archived = admin_view if include_archived is None else include_archived
    allowed = await get_allowed_kb_ids(
        db,
        user,
        admin_bypass=admin_view,
        include_archived=eff_include_archived,
    )
    if not allowed:
        return []
    kbs = (
        await db.execute(
            select(KnowledgeBase)
            .where(KnowledgeBase.id.in_(allowed))
            .order_by(KnowledgeBase.is_archived.asc(), KnowledgeBase.created_at.asc())
        )
    ).scalars().all()

    cfg = await config_service.get_effective_config(db)
    emb_status = embedding_service.get_embedding_status(cfg)
    current_model = str(cfg.get("embedding_model") or "")
    emb_ready = bool(emb_status.get("ready"))

    stats_map = await _collect_kb_stats(db, allowed, current_model)
    binding_map = await _collect_kb_binding_counts(db, allowed)
    member_rows = (
        await db.execute(
            select(KBMember.kb_id, func.count(KBMember.id))
            .where(KBMember.kb_id.in_(allowed))
            .group_by(KBMember.kb_id)
        )
    ).all()
    member_map = {str(r[0]): int(r[1]) for r in member_rows}

    return [
        _kb_to_out(
            kb,
            stats=stats_map.get(kb.id),
            bindings=binding_map.get(kb.id),
            member_count=member_map.get(kb.id, 0),
            current_emb_model=current_model,
            emb_ready=emb_ready,
        )
        for kb in kbs
    ]


async def create_knowledge_base(
    db: AsyncSession,
    *,
    name: str,
    description: str,
    visibility: str,
    chunk_size: int,
    chunk_overlap: int,
    created_by: str,
    creator_user: dict[str, Any] | None = None,
    allowed_departments: list[str] | None = None,
    chunk_strategy: str = "smart_markdown",
    custom_separator: str = "",
    storage_quota_mb: int | None = None,
    tags: list[str] | None = None,
) -> dict[str, Any]:
    vis = _normalize_visibility(visibility)
    strategy = _normalize_strategy(chunk_strategy)
    c_size = max(100, min(8000, int(chunk_size)))
    c_overlap = max(0, min(int(chunk_overlap), c_size // 2))
    quota = int(storage_quota_mb) if storage_quota_mb is not None and int(storage_quota_mb) > 0 else None

    depts = _clean_str_list(allowed_departments)
    if vis == "department" and not depts:
        default_dept = (
            await _get_user_department(db, creator_user) if creator_user else "默认部门"
        )
        depts = [default_dept]

    cfg = await config_service.get_effective_config(db)
    emb_status = embedding_service.get_embedding_status(cfg)
    current_model = str(cfg.get("embedding_model") or "")

    kb = KnowledgeBase(
        id=str(uuid.uuid4()),
        name=name.strip(),
        description=description.strip(),
        visibility=vis,
        allowed_departments=depts,
        chunk_size=c_size,
        chunk_overlap=c_overlap,
        chunk_strategy=strategy,
        custom_separator=str(custom_separator or "")[:64],
        storage_quota_mb=quota,
        tags=_clean_str_list(tags),
        is_archived=False,
        embedding_model=current_model,
        created_by=created_by,
    )
    db.add(kb)
    await db.flush()
    if vis in ("restricted", "private", "department"):
        db.add(KBMember(kb_id=kb.id, user_id=created_by, role="owner"))
    await db.commit()
    await db.refresh(kb)
    return _kb_to_out(
        kb,
        member_count=1 if vis in ("restricted", "private", "department") else 0,
        current_emb_model=current_model,
        emb_ready=bool(emb_status.get("ready")),
    )


async def update_knowledge_base(
    db: AsyncSession, kb_id: str, updates: dict[str, Any]
) -> dict[str, Any]:
    kb = (
        await db.execute(select(KnowledgeBase).where(KnowledgeBase.id == kb_id))
    ).scalar_one_or_none()
    if not kb:
        raise NotFoundError("知识库不存在")
    if updates.get("name") is not None:
        cleaned_name = str(updates["name"]).strip()
        if not cleaned_name:
            raise BadRequestError("知识库名称不能为空")
        kb.name = cleaned_name[:120]
    if updates.get("description") is not None:
        kb.description = str(updates["description"]).strip()
    if updates.get("visibility") in VALID_VISIBILITIES:
        kb.visibility = str(updates["visibility"])
    if "allowed_departments" in updates and updates["allowed_departments"] is not None:
        kb.allowed_departments = _clean_str_list(updates["allowed_departments"])
    if updates.get("chunk_size") is not None:
        kb.chunk_size = max(100, min(8000, int(updates["chunk_size"])))
    if updates.get("chunk_overlap") is not None:
        kb.chunk_overlap = max(0, min(int(updates["chunk_overlap"]), kb.chunk_size // 2))
    else:
        kb.chunk_overlap = min(int(kb.chunk_overlap), int(kb.chunk_size) // 2)
    if updates.get("chunk_strategy") is not None:
        kb.chunk_strategy = _normalize_strategy(updates["chunk_strategy"])
    if "custom_separator" in updates and updates["custom_separator"] is not None:
        kb.custom_separator = str(updates["custom_separator"])[:64]
    if "storage_quota_mb" in updates:
        raw_q = updates["storage_quota_mb"]
        kb.storage_quota_mb = int(raw_q) if raw_q is not None and int(raw_q) > 0 else None
    if "tags" in updates and updates["tags"] is not None:
        kb.tags = _clean_str_list(updates["tags"])
    if "is_archived" in updates and updates["is_archived"] is not None:
        kb.is_archived = bool(updates["is_archived"])

    await db.commit()
    await db.refresh(kb)

    cfg = await config_service.get_effective_config(db)
    emb_status = embedding_service.get_embedding_status(cfg)
    current_model = str(cfg.get("embedding_model") or "")
    stats_map = await _collect_kb_stats(db, [kb.id], current_model)
    binding_map = await _collect_kb_binding_counts(db, [kb.id])
    member_cnt = (
        await db.execute(select(func.count()).select_from(KBMember).where(KBMember.kb_id == kb.id))
    ).scalar() or 0
    return _kb_to_out(
        kb,
        stats=stats_map.get(kb.id),
        bindings=binding_map.get(kb.id),
        member_count=int(member_cnt),
        current_emb_model=current_model,
        emb_ready=bool(emb_status.get("ready")),
    )


async def get_kb_bindings(db: AsyncSession, kb_id: str) -> dict[str, Any]:
    kb = (
        await db.execute(select(KnowledgeBase).where(KnowledgeBase.id == kb_id))
    ).scalar_one_or_none()
    if not kb:
        raise NotFoundError("知识库不存在")

    agents: list[dict[str, str]] = []
    for a in (await db.execute(select(AgentProfile))).scalars().all():
        if isinstance(a.kb_ids, list) and kb_id in [str(x) for x in a.kb_ids]:
            agents.append({"id": a.id, "name": a.name})

    api_keys: list[dict[str, str]] = []
    for k in (await db.execute(select(ApiKey))).scalars().all():
        if isinstance(k.allowed_kb_ids, list) and kb_id in [str(x) for x in k.allowed_kb_ids]:
            api_keys.append({"id": k.id, "name": k.name, "status": k.status})

    eval_datasets: list[dict[str, str]] = []
    for ds in (await db.execute(select(EvalDataset))).scalars().all():
        if isinstance(ds.default_kb_ids, list) and kb_id in [str(x) for x in ds.default_kb_ids]:
            eval_datasets.append({"id": ds.id, "name": ds.name})

    return {
        "kb_id": kb_id,
        "kb_name": kb.name,
        "agents": agents,
        "api_keys": api_keys,
        "eval_datasets": eval_datasets,
        "total_bindings": len(agents) + len(api_keys) + len(eval_datasets),
    }


async def delete_knowledge_base(db: AsyncSession, kb_id: str, *, force: bool = False) -> dict[str, Any]:
    kb = (
        await db.execute(select(KnowledgeBase).where(KnowledgeBase.id == kb_id))
    ).scalar_one_or_none()
    if not kb:
        raise NotFoundError("知识库不存在")

    bindings = await get_kb_bindings(db, kb_id)
    if bindings["total_bindings"] > 0 and not force:
        parts: list[str] = []
        if bindings["agents"]:
            parts.append(f"{len(bindings['agents'])} 个智能体")
        if bindings["api_keys"]:
            parts.append(f"{len(bindings['api_keys'])} 个 API 密钥")
        if bindings["eval_datasets"]:
            parts.append(f"{len(bindings['eval_datasets'])} 个评测集")
        raise ConflictError(
            f"该知识库当前被 {'、'.join(parts)} 绑定引用，请先解绑或确认强制删除",
            code="KB_IN_USE",
        )

    if bindings["total_bindings"] > 0 and force:
        for a in (await db.execute(select(AgentProfile))).scalars().all():
            if isinstance(a.kb_ids, list) and kb_id in [str(x) for x in a.kb_ids]:
                a.kb_ids = [x for x in a.kb_ids if str(x) != kb_id]
        for k in (await db.execute(select(ApiKey))).scalars().all():
            if isinstance(k.allowed_kb_ids, list) and kb_id in [str(x) for x in k.allowed_kb_ids]:
                k.allowed_kb_ids = [x for x in k.allowed_kb_ids if str(x) != kb_id]
        for ds in (await db.execute(select(EvalDataset))).scalars().all():
            if isinstance(ds.default_kb_ids, list) and kb_id in [str(x) for x in ds.default_kb_ids]:
                ds.default_kb_ids = [x for x in ds.default_kb_ids if str(x) != kb_id]

    docs = (await db.execute(select(Document).where(Document.kb_id == kb_id))).scalars().all()
    storage = get_doc_storage()
    for d in docs:
        await storage.delete(d.storage_key)
    await db.execute(delete(DocumentChunk).where(DocumentChunk.kb_id == kb_id))
    await db.execute(delete(Document).where(Document.kb_id == kb_id))
    await db.execute(delete(KBMember).where(KBMember.kb_id == kb_id))
    await db.delete(kb)
    await db.commit()
    return {"status": "deleted", "detached_bindings": bindings["total_bindings"]}


async def list_kb_members(db: AsyncSession, kb_id: str) -> list[dict[str, Any]]:
    rows = (
        await db.execute(
            select(KBMember, User.username, User.display_name, User.department)
            .join(User, User.id == KBMember.user_id)
            .where(KBMember.kb_id == kb_id)
        )
    ).all()
    return [
        {
            "user_id": m.user_id,
            "username": username,
            "display_name": display_name or username,
            "department": department or "默认部门",
            "role": m.role,
        }
        for m, username, display_name, department in rows
    ]


async def replace_kb_members(
    db: AsyncSession, kb_id: str, members: list[dict[str, str]]
) -> list[dict[str, Any]]:
    kb = (
        await db.execute(select(KnowledgeBase).where(KnowledgeBase.id == kb_id))
    ).scalar_one_or_none()
    if not kb:
        raise NotFoundError("知识库不存在")
    await db.execute(delete(KBMember).where(KBMember.kb_id == kb_id))
    seen: set[str] = set()
    for m in members:
        uid = str(m.get("user_id") or "").strip()
        if not uid or uid in seen:
            continue
        seen.add(uid)
        role = str(m.get("role") or "viewer").strip()
        if role not in VALID_KB_ROLES:
            role = "viewer"
        db.add(KBMember(kb_id=kb_id, user_id=uid, role=role))
    await db.commit()
    return await list_kb_members(db, kb_id)


async def list_kb_departments(db: AsyncSession) -> list[str]:
    rows = (await db.execute(select(User.department).distinct())).scalars().all()
    depts = {str(d).strip() for d in rows if d and str(d).strip()}
    depts.add("默认部门")
    return sorted(depts)


async def list_kb_member_candidates(db: AsyncSession, *, q: str = "") -> list[dict[str, Any]]:
    rows = (
        await db.execute(
            select(User.id, User.username, User.display_name, User.department, User.role)
            .where(User.is_active.is_(True))
            .order_by(User.department.asc(), User.display_name.asc(), User.username.asc())
        )
    ).all()
    kw = (q or "").strip().lower()
    out: list[dict[str, Any]] = []
    for uid, username, display_name, department, role in rows:
        disp = display_name or username
        dept = department or "默认部门"
        if kw and kw not in username.lower() and kw not in disp.lower() and kw not in dept.lower():
            continue
        out.append(
            {
                "id": uid,
                "username": username,
                "display_name": disp,
                "department": dept,
                "role": role,
            }
        )
    return out


# ── Documents Lifecycle ───────────────────────────────────────────────────


async def list_documents(
    db: AsyncSession,
    user: dict[str, Any],
    kb_id: str | None = None,
    *,
    q: str = "",
    status: str = "",
    content_type: str = "",
    enabled: bool | None = None,
    tag: str = "",
    sort_by: str = "created_at",
    sort_order: str = "desc",
) -> list[dict[str, Any]]:
    allowed = await get_allowed_kb_ids(
        db,
        user,
        [kb_id] if kb_id else None,
        admin_bypass=True,
        include_archived=True,
    )
    if not allowed:
        return []

    stmt = (
        select(Document, KnowledgeBase.name, User.display_name, User.username)
        .join(KnowledgeBase, KnowledgeBase.id == Document.kb_id)
        .outerjoin(User, User.id == Document.uploaded_by)
        .where(Document.kb_id.in_(allowed))
    )
    if status and status != "all":
        if status == "processing":
            stmt = stmt.where(Document.status.in_(("pending", "parsing", "embedding")))
        else:
            stmt = stmt.where(Document.status == status)
    if content_type and content_type != "all":
        stmt = stmt.where(Document.content_type == content_type.lstrip(".").lower())
    if enabled is not None:
        stmt = stmt.where(Document.is_enabled.is_(enabled))

    sort_col_map = {
        "created_at": Document.created_at,
        "updated_at": Document.updated_at,
        "filename": Document.filename,
        "size": Document.file_size,
        "chunk_count": Document.chunk_count,
    }
    col = sort_col_map.get(sort_by, Document.created_at)
    stmt = stmt.order_by(col.asc() if str(sort_order).lower() == "asc" else col.desc())

    rows = (await db.execute(stmt)).all()
    kw = (q or "").strip().lower()
    tag_kw = (tag or "").strip().lower()

    results: list[dict[str, Any]] = []
    for doc, kb_name, disp_name, username in rows:
        if kw and kw not in doc.filename.lower() and kw not in (doc.file_hash or "").lower():
            tags_lower = " ".join(_clean_str_list(doc.tags)).lower()
            if kw not in tags_lower:
                continue
        if tag_kw:
            doc_tags = {t.lower() for t in _clean_str_list(doc.tags)}
            if tag_kw not in doc_tags:
                continue
        results.append(
            _doc_to_out(
                doc,
                kb_name,
                uploader_name=(disp_name or username or ""),
            )
        )
    return results


async def create_document_record(
    db: AsyncSession,
    *,
    kb_id: str,
    filename: str,
    content: bytes,
    uploaded_by: str,
    user: dict[str, Any] | None = None,
    duplicate_policy: str = "keep_both",
    source_type: str = "upload",
    tags: list[str] | None = None,
) -> dict[str, Any]:
    if user is not None:
        kb = await assert_kb_write_access(db, kb_id, user, admin_bypass=True)
    else:
        kb = (
            await db.execute(select(KnowledgeBase).where(KnowledgeBase.id == kb_id))
        ).scalar_one_or_none()
        if not kb:
            raise NotFoundError("知识库不存在")

    policy = str(duplicate_policy or "keep_both").strip().lower()
    if policy not in VALID_DUPLICATE_POLICIES:
        policy = "keep_both"

    safe_name = Path(filename.replace("\\", "/")).name or "document.txt"
    ext = Path(safe_name).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise BadRequestError(
            f"不支持的文件类型: {ext}，支持 {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
        )
    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    if len(content) > max_bytes:
        raise BadRequestError(f"文件大小超过上限 {settings.max_upload_size_mb}MB")

    file_hash = hashlib.sha256(content).hexdigest()
    cleaned_tags = _clean_str_list(tags)

    existing_hash = (
        await db.execute(
            select(Document)
            .where(Document.kb_id == kb_id, Document.file_hash == file_hash)
            .order_by(Document.updated_at.desc())
        )
    ).scalars().first()

    if policy == "skip" and existing_hash:
        return _doc_to_out(existing_hash, kb.name, duplicate_action="skipped")

    if policy == "reject" and existing_hash:
        raise ConflictError(
            f"知识库中已存在相同内容的文档「{existing_hash.filename}」",
            code="DOCUMENT_DUPLICATE",
        )

    existing_for_overwrite: Document | None = None
    if policy == "overwrite":
        existing_for_overwrite = existing_hash or (
            await db.execute(
                select(Document)
                .where(Document.kb_id == kb_id, Document.filename == safe_name)
                .order_by(Document.updated_at.desc())
            )
        ).scalars().first()

    current_bytes = await _get_kb_storage_bytes(db, kb_id)
    storage = get_doc_storage()

    if existing_for_overwrite is not None:
        projected = max(0, current_bytes - int(existing_for_overwrite.file_size or 0)) + len(content)
        await _assert_kb_quota(db, kb, projected)
        old_key = existing_for_overwrite.storage_key
        new_key = f"{kb_id}/{existing_for_overwrite.id}_v{int(existing_for_overwrite.version or 1) + 1}{ext}"
        await storage.save_bytes(new_key, content)
        if old_key and old_key != new_key:
            await storage.delete(old_key)

        existing_for_overwrite.filename = safe_name
        existing_for_overwrite.storage_key = new_key
        existing_for_overwrite.content_type = ext.lstrip(".")
        existing_for_overwrite.file_size = len(content)
        existing_for_overwrite.file_hash = file_hash
        existing_for_overwrite.version = int(existing_for_overwrite.version or 1) + 1
        existing_for_overwrite.status = "pending"
        existing_for_overwrite.progress = 0
        existing_for_overwrite.error_message = ""
        if cleaned_tags:
            existing_for_overwrite.tags = cleaned_tags
        existing_for_overwrite.source_type = source_type or existing_for_overwrite.source_type
        if uploaded_by:
            existing_for_overwrite.uploaded_by = uploaded_by
        await db.commit()
        await db.refresh(existing_for_overwrite)
        return _doc_to_out(existing_for_overwrite, kb.name, duplicate_action="overwritten")

    await _assert_kb_quota(db, kb, current_bytes + len(content))

    doc_id = str(uuid.uuid4())
    storage_key = f"{kb_id}/{doc_id}{ext}"
    await storage.save_bytes(storage_key, content)

    doc = Document(
        id=doc_id,
        kb_id=kb_id,
        filename=safe_name,
        storage_key=storage_key,
        content_type=ext.lstrip("."),
        file_size=len(content),
        file_hash=file_hash,
        status="pending",
        progress=0,
        error_message="",
        chunk_count=0,
        is_enabled=True,
        source_type=source_type or "upload",
        tags=cleaned_tags,
        version=1,
        uploaded_by=uploaded_by or None,
    )
    db.add(doc)
    await db.commit()
    await db.refresh(doc)
    return _doc_to_out(doc, kb.name)


async def create_text_document(
    db: AsyncSession,
    *,
    kb_id: str,
    title: str,
    content: str,
    fmt: str = "md",
    tags: list[str] | None = None,
    user: dict[str, Any],
) -> dict[str, Any]:
    clean_title = (title or "").strip()
    if not clean_title:
        raise BadRequestError("文档标题不能为空")
    if not (content or "").strip():
        raise BadRequestError("文档正文不能为空")
    ext = "txt" if str(fmt).strip().lower() == "txt" else "md"
    safe_base = "".join(ch if ch not in '\\/*?:"<>|' else "_" for ch in clean_title)[:180].strip() or "note"
    filename = safe_base if safe_base.lower().endswith(f".{ext}") else f"{safe_base}.{ext}"
    raw_bytes = content.encode("utf-8")
    return await create_document_record(
        db,
        kb_id=kb_id,
        filename=filename,
        content=raw_bytes,
        uploaded_by=str(user.get("user_id") or ""),
        user=user,
        duplicate_policy="keep_both",
        source_type="manual_text",
        tags=tags,
    )


async def update_document(
    db: AsyncSession,
    doc_id: str,
    updates: dict[str, Any],
    user: dict[str, Any],
) -> dict[str, Any]:
    doc = (await db.execute(select(Document).where(Document.id == doc_id))).scalar_one_or_none()
    if not doc:
        raise NotFoundError("文档不存在")
    kb = await assert_kb_write_access(db, doc.kb_id, user, admin_bypass=True)

    if updates.get("filename") is not None:
        raw_name = Path(str(updates["filename"]).replace("\\", "/")).name.strip()
        if not raw_name:
            raise BadRequestError("文件名不能为空")
        new_ext = Path(raw_name).suffix.lower()
        orig_ext = f".{doc.content_type}" if doc.content_type else ""
        if not new_ext and orig_ext:
            raw_name = f"{raw_name}{orig_ext}"
        elif new_ext and new_ext not in SUPPORTED_EXTENSIONS:
            raise BadRequestError(f"不支持的文件扩展名: {new_ext}")
        doc.filename = raw_name[:255]

    if "is_enabled" in updates and updates["is_enabled"] is not None:
        doc.is_enabled = bool(updates["is_enabled"])
    if "tags" in updates and updates["tags"] is not None:
        doc.tags = _clean_str_list(updates["tags"])

    await db.commit()
    await db.refresh(doc)
    return _doc_to_out(doc, kb.name)


async def replace_document_file(
    db: AsyncSession,
    doc_id: str,
    *,
    filename: str,
    content: bytes,
    user: dict[str, Any],
) -> dict[str, Any]:
    doc = (await db.execute(select(Document).where(Document.id == doc_id))).scalar_one_or_none()
    if not doc:
        raise NotFoundError("文档不存在")
    kb = await assert_kb_write_access(db, doc.kb_id, user, admin_bypass=True)

    safe_name = Path(filename.replace("\\", "/")).name or doc.filename
    ext = Path(safe_name).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise BadRequestError(
            f"不支持的文件类型: {ext}，支持 {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
        )
    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    if len(content) > max_bytes:
        raise BadRequestError(f"文件大小超过上限 {settings.max_upload_size_mb}MB")

    current_bytes = await _get_kb_storage_bytes(db, doc.kb_id)
    projected = max(0, current_bytes - int(doc.file_size or 0)) + len(content)
    await _assert_kb_quota(db, kb, projected)

    next_ver = int(doc.version or 1) + 1
    new_key = f"{doc.kb_id}/{doc.id}_v{next_ver}{ext}"
    old_key = doc.storage_key
    storage = get_doc_storage()
    await storage.save_bytes(new_key, content)
    if old_key and old_key != new_key:
        await storage.delete(old_key)

    doc.filename = safe_name
    doc.storage_key = new_key
    doc.content_type = ext.lstrip(".")
    doc.file_size = len(content)
    doc.file_hash = hashlib.sha256(content).hexdigest()
    doc.version = next_ver
    doc.status = "pending"
    doc.progress = 0
    doc.error_message = ""
    await db.commit()
    await db.refresh(doc)
    return _doc_to_out(doc, kb.name)


async def get_document_detail(
    db: AsyncSession, doc_id: str, user: dict[str, Any]
) -> dict[str, Any]:
    row = (
        await db.execute(
            select(Document, KnowledgeBase.name, User.display_name, User.username)
            .join(KnowledgeBase, KnowledgeBase.id == Document.kb_id)
            .outerjoin(User, User.id == Document.uploaded_by)
            .where(Document.id == doc_id)
        )
    ).one_or_none()
    if not row:
        raise NotFoundError("文档不存在")
    doc, kb_name, disp_name, username = row
    await assert_kb_access(db, doc.kb_id, user, admin_bypass=True)

    chunks = (
        await db.execute(
            select(DocumentChunk)
            .where(DocumentChunk.doc_id == doc_id)
            .order_by(DocumentChunk.chunk_index.asc())
        )
    ).scalars().all()

    original_content = ""
    if f".{doc.content_type}" in (TEXT_EXTENSIONS | HTML_EXTENSIONS | CSV_EXTENSIONS):
        try:
            raw = await get_doc_storage().read_bytes(doc.storage_key)
            original_content = raw.decode("utf-8", errors="replace")
        except Exception:
            original_content = ""

    return {
        **_doc_to_out(doc, kb_name, uploader_name=(disp_name or username or "")),
        "original_content": original_content,
        "chunks": [_chunk_to_out(c) for c in chunks],
    }


async def delete_document(db: AsyncSession, doc_id: str, user: dict[str, Any]) -> None:
    doc = (await db.execute(select(Document).where(Document.id == doc_id))).scalar_one_or_none()
    if not doc:
        raise NotFoundError("文档不存在")
    await assert_kb_write_access(db, doc.kb_id, user, admin_bypass=True)
    await get_doc_storage().delete(doc.storage_key)
    await db.execute(delete(DocumentChunk).where(DocumentChunk.doc_id == doc.id))
    await db.delete(doc)
    await db.commit()


async def batch_delete_documents(
    db: AsyncSession, doc_ids: list[str], user: dict[str, Any]
) -> int:
    if not doc_ids:
        return 0
    docs = (await db.execute(select(Document).where(Document.id.in_(doc_ids)))).scalars().all()
    storage = get_doc_storage()
    deleted = 0
    for doc in docs:
        try:
            await assert_kb_write_access(db, doc.kb_id, user, admin_bypass=True)
        except (ForbiddenError, NotFoundError):
            continue
        await storage.delete(doc.storage_key)
        await db.execute(delete(DocumentChunk).where(DocumentChunk.doc_id == doc.id))
        await db.delete(doc)
        deleted += 1
    await db.commit()
    return deleted


async def batch_document_action(
    db: AsyncSession,
    *,
    ids: list[str],
    action: str,
    user: dict[str, Any],
    target_kb_id: str | None = None,
) -> dict[str, Any]:
    act = str(action or "").strip().lower()
    if act not in VALID_BATCH_ACTIONS:
        raise BadRequestError(f"不支持的批量操作: {action}")
    if not ids:
        return {"action": act, "affected": 0, "skipped": 0, "retry_doc_ids": []}

    docs = (await db.execute(select(Document).where(Document.id.in_(ids)))).scalars().all()
    storage = get_doc_storage()

    target_kb: KnowledgeBase | None = None
    target_bytes = 0
    if act == "move":
        if not target_kb_id:
            raise BadRequestError("跨库移动必须指定目标知识库")
        target_kb = await assert_kb_write_access(db, target_kb_id, user, admin_bypass=True)
        target_bytes = await _get_kb_storage_bytes(db, target_kb.id)

    affected = 0
    skipped = 0
    retry_doc_ids: list[str] = []

    for doc in docs:
        try:
            await assert_kb_write_access(db, doc.kb_id, user, admin_bypass=True)
        except (ForbiddenError, NotFoundError):
            skipped += 1
            continue

        if act == "enable":
            doc.is_enabled = True
            affected += 1
        elif act == "disable":
            doc.is_enabled = False
            affected += 1
        elif act == "retry":
            doc.status = "pending"
            doc.progress = 0
            doc.error_message = ""
            retry_doc_ids.append(doc.id)
            affected += 1
        elif act == "delete":
            await storage.delete(doc.storage_key)
            await db.execute(delete(DocumentChunk).where(DocumentChunk.doc_id == doc.id))
            await db.delete(doc)
            affected += 1
        elif act == "move" and target_kb is not None:
            if doc.kb_id == target_kb.id:
                skipped += 1
                continue
            projected = target_bytes + int(doc.file_size or 0)
            await _assert_kb_quota(db, target_kb, projected)
            ext = f".{doc.content_type}" if doc.content_type else Path(doc.storage_key).suffix
            new_key = f"{target_kb.id}/{doc.id}_v{int(doc.version or 1)}{ext}"
            if storage.exists(doc.storage_key):
                old_key = doc.storage_key
                await storage.copy(old_key, new_key)
                await storage.delete(old_key)
                doc.storage_key = new_key
            doc.kb_id = target_kb.id
            chunks = (
                await db.execute(select(DocumentChunk).where(DocumentChunk.doc_id == doc.id))
            ).scalars().all()
            for ch in chunks:
                ch.kb_id = target_kb.id
            target_bytes = projected
            affected += 1

    await db.commit()
    return {
        "action": act,
        "affected": affected,
        "skipped": skipped,
        "retry_doc_ids": retry_doc_ids,
    }


# ── Chunk Online CRUD ─────────────────────────────────────────────────────


async def _refresh_doc_chunk_totals(db: AsyncSession, doc: Document) -> None:
    rows = (
        await db.execute(
            select(DocumentChunk.token_count).where(DocumentChunk.doc_id == doc.id)
        )
    ).scalars().all()
    doc.chunk_count = len(rows)
    doc.token_count = sum(int(t or 0) for t in rows)


async def list_document_chunks(
    db: AsyncSession,
    doc_id: str,
    user: dict[str, Any],
    *,
    q: str = "",
    enabled: bool | None = None,
    edited: bool | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    doc = (await db.execute(select(Document).where(Document.id == doc_id))).scalar_one_or_none()
    if not doc:
        raise NotFoundError("文档不存在")
    await assert_kb_access(db, doc.kb_id, user, admin_bypass=True)

    stmt = select(DocumentChunk).where(DocumentChunk.doc_id == doc_id)
    if enabled is not None:
        stmt = stmt.where(DocumentChunk.is_enabled.is_(enabled))
    if edited is not None:
        stmt = stmt.where(DocumentChunk.is_edited.is_(edited))
    stmt = stmt.order_by(DocumentChunk.chunk_index.asc())

    rows = (await db.execute(stmt)).scalars().all()
    kw = (q or "").strip().lower()
    if kw:
        rows = [c for c in rows if kw in (c.content or "").lower()]

    total = len(rows)
    safe_page = max(1, int(page))
    safe_size = max(1, min(100, int(page_size)))
    start = (safe_page - 1) * safe_size
    page_items = rows[start : start + safe_size]

    return {
        "doc_id": doc_id,
        "total": total,
        "page": safe_page,
        "page_size": safe_size,
        "items": [_chunk_to_out(c) for c in page_items],
    }


async def create_document_chunk(
    db: AsyncSession,
    doc_id: str,
    user: dict[str, Any],
    *,
    content: str,
    metadata: dict[str, Any] | None = None,
    is_enabled: bool = True,
) -> dict[str, Any]:
    doc = (await db.execute(select(Document).where(Document.id == doc_id))).scalar_one_or_none()
    if not doc:
        raise NotFoundError("文档不存在")
    await assert_kb_write_access(db, doc.kb_id, user, admin_bypass=True)

    text_val = (content or "").strip()
    if not text_val:
        raise BadRequestError("切片内容不能为空")

    max_idx = (
        await db.execute(
            select(func.max(DocumentChunk.chunk_index)).where(DocumentChunk.doc_id == doc_id)
        )
    ).scalar()
    next_idx = (int(max_idx) + 1) if max_idx is not None else 0

    cfg = await config_service.get_effective_config(db)
    emb_status = embedding_service.get_embedding_status(cfg)
    vec: list[float] | None = None
    dim = 0
    embed_model = ""
    if emb_status.get("ready"):
        vectors, dim, embed_model = await embedding_service.embed_texts([text_val], cfg)
        vec = vectors[0] if vectors else None

    tokens_str = tokenize_for_search(text_val)
    tok_count = estimate_tokens(text_val)
    meta = {
        **(metadata or {}),
        "source": doc.filename,
        "doc_id": doc.id,
        "kb_id": doc.kb_id,
        "chunk_index": next_idx,
        "manual": True,
    }
    chunk = DocumentChunk(
        id=str(uuid.uuid4()),
        doc_id=doc.id,
        kb_id=doc.kb_id,
        chunk_index=next_idx,
        content=text_val,
        search_tokens=tokens_str,
        token_count=tok_count,
        chunk_metadata=meta,
        embedding=vec,
        embedding_dim=dim if vec else 0,
        embedding_model=embed_model if vec else "",
        is_enabled=bool(is_enabled),
        is_edited=True,
    )
    db.add(chunk)
    await db.flush()

    if is_postgres_session(db):
        await db.execute(
            text(
                "UPDATE document_chunks SET search_vector = to_tsvector('simple', search_tokens) "
                "WHERE id = :cid"
            ),
            {"cid": chunk.id},
        )
        if dim > 0:
            await ensure_hnsw_index(db, dim)

    await _refresh_doc_chunk_totals(db, doc)
    if doc.status != "ready":
        doc.status = "ready"
        doc.progress = 100
    await db.commit()
    await db.refresh(chunk)
    return _chunk_to_out(chunk)


async def update_document_chunk(
    db: AsyncSession,
    doc_id: str,
    chunk_id: str,
    user: dict[str, Any],
    updates: dict[str, Any],
) -> dict[str, Any]:
    doc = (await db.execute(select(Document).where(Document.id == doc_id))).scalar_one_or_none()
    if not doc:
        raise NotFoundError("文档不存在")
    await assert_kb_write_access(db, doc.kb_id, user, admin_bypass=True)

    chunk = (
        await db.execute(
            select(DocumentChunk).where(
                DocumentChunk.id == chunk_id, DocumentChunk.doc_id == doc_id
            )
        )
    ).scalar_one_or_none()
    if not chunk:
        raise NotFoundError("切片不存在")

    content_changed = False
    if updates.get("content") is not None:
        new_content = str(updates["content"]).strip()
        if not new_content:
            raise BadRequestError("切片内容不能为空")
        if new_content != chunk.content:
            chunk.content = new_content
            chunk.search_tokens = tokenize_for_search(new_content)
            chunk.token_count = estimate_tokens(new_content)
            chunk.is_edited = True
            content_changed = True

    if updates.get("metadata") is not None and isinstance(updates["metadata"], dict):
        chunk.chunk_metadata = {**updates["metadata"], "chunk_index": chunk.chunk_index}
        chunk.is_edited = True

    if "is_enabled" in updates and updates["is_enabled"] is not None:
        chunk.is_enabled = bool(updates["is_enabled"])

    if content_changed:
        cfg = await config_service.get_effective_config(db)
        emb_status = embedding_service.get_embedding_status(cfg)
        if emb_status.get("ready"):
            vectors, dim, embed_model = await embedding_service.embed_texts([chunk.content], cfg)
            if vectors:
                chunk.embedding = vectors[0]
                chunk.embedding_dim = dim
                chunk.embedding_model = embed_model
        else:
            chunk.embedding = None
            chunk.embedding_dim = 0
            chunk.embedding_model = ""

    await db.flush()
    if content_changed and is_postgres_session(db):
        await db.execute(
            text(
                "UPDATE document_chunks SET search_vector = to_tsvector('simple', search_tokens) "
                "WHERE id = :cid"
            ),
            {"cid": chunk.id},
        )
        if chunk.embedding_dim > 0:
            await ensure_hnsw_index(db, chunk.embedding_dim)

    await _refresh_doc_chunk_totals(db, doc)
    await db.commit()
    await db.refresh(chunk)
    return _chunk_to_out(chunk)


async def delete_document_chunk(
    db: AsyncSession, doc_id: str, chunk_id: str, user: dict[str, Any]
) -> None:
    doc = (await db.execute(select(Document).where(Document.id == doc_id))).scalar_one_or_none()
    if not doc:
        raise NotFoundError("文档不存在")
    await assert_kb_write_access(db, doc.kb_id, user, admin_bypass=True)

    chunk = (
        await db.execute(
            select(DocumentChunk).where(
                DocumentChunk.id == chunk_id, DocumentChunk.doc_id == doc_id
            )
        )
    ).scalar_one_or_none()
    if not chunk:
        raise NotFoundError("切片不存在")

    await db.delete(chunk)
    await db.flush()
    await _refresh_doc_chunk_totals(db, doc)
    await db.commit()


# ── Summary, Storage Diagnostics & Orphan Cleanup ─────────────────────────


async def get_knowledge_summary(db: AsyncSession, user: dict[str, Any]) -> dict[str, Any]:
    kbs = await list_knowledge_bases(db, user, admin_view=True, include_archived=True)
    cfg = await config_service.get_effective_config(db)
    emb_status = embedding_service.get_embedding_status(cfg)
    storage_stats = await asyncio.to_thread(get_doc_storage().get_storage_stats)

    total_docs = sum(k["doc_count"] for k in kbs)
    ready_docs = sum(k["ready_doc_count"] for k in kbs)
    processing_docs = sum(k["processing_doc_count"] for k in kbs)
    failed_docs = sum(k["failed_doc_count"] for k in kbs)
    disabled_docs = sum(k["disabled_doc_count"] for k in kbs)
    total_chunks = sum(k["chunk_count"] for k in kbs)
    vectorized_chunks = sum(k["vectorized_chunk_count"] for k in kbs)
    total_storage_bytes = sum(k["storage_bytes"] for k in kbs)
    drifted_kb_count = sum(1 for k in kbs if k["index_health"] == "needs_reindex")
    archived_kb_count = sum(1 for k in kbs if k["is_archived"])

    return {
        "total_kbs": len(kbs),
        "active_kbs": len(kbs) - archived_kb_count,
        "archived_kbs": archived_kb_count,
        "drifted_kb_count": drifted_kb_count,
        "total_docs": total_docs,
        "ready_docs": ready_docs,
        "processing_docs": processing_docs,
        "failed_docs": failed_docs,
        "disabled_docs": disabled_docs,
        "total_chunks": total_chunks,
        "vectorized_chunks": vectorized_chunks,
        "vector_coverage_pct": (
            round((vectorized_chunks / total_chunks) * 100.0, 1) if total_chunks > 0 else 0.0
        ),
        "total_storage_bytes": total_storage_bytes,
        "storage_backend": storage_stats["backend"],
        "disk_free_bytes": storage_stats["disk_free_bytes"],
        "disk_total_bytes": storage_stats["disk_total_bytes"],
        "current_embedding_model": str(cfg.get("embedding_model") or ""),
        "embedding_status": emb_status,
    }


async def get_storage_diagnostics(db: AsyncSession) -> dict[str, Any]:
    storage = get_doc_storage()
    storage_stats = await asyncio.to_thread(storage.get_storage_stats)
    disk_objects = await asyncio.to_thread(storage.list_objects)
    disk_map = {obj.key: obj for obj in disk_objects}

    cfg = await config_service.get_effective_config(db)
    emb_status = embedding_service.get_embedding_status(cfg)
    current_model = str(cfg.get("embedding_model") or "")
    emb_ready = bool(emb_status.get("ready"))

    docs = (
        await db.execute(
            select(Document, KnowledgeBase.name).join(
                KnowledgeBase, KnowledgeBase.id == Document.kb_id
            )
        )
    ).all()
    referenced_keys: set[str] = set()
    missing_files: list[dict[str, Any]] = []
    for doc, kb_name in docs:
        norm_key = (doc.storage_key or "").lstrip("/\\").replace("\\", "/")
        if norm_key:
            referenced_keys.add(norm_key)
        if not norm_key or norm_key not in disk_map:
            missing_files.append(
                {
                    "doc_id": doc.id,
                    "kb_id": doc.kb_id,
                    "kb_name": kb_name,
                    "filename": doc.filename,
                    "storage_key": norm_key,
                    "file_size": int(doc.file_size or 0),
                }
            )

    orphan_files = [
        {
            "key": obj.key,
            "size_bytes": obj.size_bytes,
            "updated_at": obj.updated_at,
        }
        for obj in disk_objects
        if obj.key not in referenced_keys
    ]

    # Embedding model / dimension distribution across chunks
    dist_rows = (
        await db.execute(
            select(
                DocumentChunk.embedding_model,
                DocumentChunk.embedding_dim,
                func.count(DocumentChunk.id),
            ).group_by(DocumentChunk.embedding_model, DocumentChunk.embedding_dim)
        )
    ).all()
    embedding_distribution = [
        {
            "model": (m or "未向量化"),
            "dim": int(d or 0),
            "chunk_count": int(cnt or 0),
            "is_current": bool(current_model and m == current_model and int(d or 0) > 0),
        }
        for m, d, cnt in dist_rows
    ]
    embedding_distribution.sort(key=lambda x: (-int(x["chunk_count"]), x["model"]))

    kbs = (
        await db.execute(select(KnowledgeBase).order_by(KnowledgeBase.created_at.asc()))
    ).scalars().all()
    kb_ids = [kb.id for kb in kbs]
    stats_map = await _collect_kb_stats(db, kb_ids, current_model)
    binding_map = await _collect_kb_binding_counts(db, kb_ids)
    member_rows = (
        await db.execute(
            select(KBMember.kb_id, func.count(KBMember.id)).group_by(KBMember.kb_id)
        )
    ).all()
    member_map = {str(r[0]): int(r[1]) for r in member_rows}
    per_kb_breakdown = [
        _kb_to_out(
            kb,
            stats=stats_map.get(kb.id),
            bindings=binding_map.get(kb.id),
            member_count=member_map.get(kb.id, 0),
            current_emb_model=current_model,
            emb_ready=emb_ready,
        )
        for kb in kbs
    ]

    return {
        "storage": storage_stats,
        "orphan_count": len(orphan_files),
        "orphan_total_bytes": sum(o["size_bytes"] for o in orphan_files),
        "orphan_files": orphan_files,
        "missing_count": len(missing_files),
        "missing_files": missing_files,
        "embedding_distribution": embedding_distribution,
        "current_embedding_model": current_model,
        "embedding_status": emb_status,
        "per_kb_breakdown": per_kb_breakdown,
    }


async def cleanup_orphan_files(db: AsyncSession) -> dict[str, Any]:
    storage = get_doc_storage()
    disk_objects = await asyncio.to_thread(storage.list_objects)
    db_keys_rows = (await db.execute(select(Document.storage_key))).scalars().all()
    referenced = {
        str(k or "").lstrip("/\\").replace("\\", "/") for k in db_keys_rows if k
    }
    deleted_keys: list[str] = []
    freed_bytes = 0
    for obj in disk_objects:
        if obj.key not in referenced:
            await storage.delete(obj.key)
            deleted_keys.append(obj.key)
            freed_bytes += obj.size_bytes
    return {
        "deleted_count": len(deleted_keys),
        "freed_bytes": freed_bytes,
        "deleted_keys": deleted_keys,
    }


# ── Retrieval -> Eval Dataset Bridge ──────────────────────────────────────


async def save_retrieval_to_eval_dataset(
    db: AsyncSession,
    *,
    user: dict[str, Any],
    payload: dict[str, Any],
) -> dict[str, Any]:
    dataset_id = str(payload.get("dataset_id") or "").strip() or None
    new_name = str(payload.get("new_dataset_name") or "").strip()
    if not dataset_id and not new_name:
        raise BadRequestError("请选择目标评测集或填写新建评测集名称", code="INVALID_DATASET")

    case_input = str(payload.get("query") or payload.get("input") or "").strip()
    if not case_input:
        raise BadRequestError("用例问题不能为空", code="INVALID_CASE_INPUT")

    case_expected = str(payload.get("expected") or "").strip()
    case_cat = (str(payload.get("category") or "召回回归").strip() or "召回回归")[:80]
    context_hint = str(payload.get("context_hint") or "").strip()[:2000]
    kb_ids = _clean_str_list(payload.get("kb_ids"))
    tags = _clean_str_list(payload.get("tags") or ["from-retrieval"])
    if "from-retrieval" not in tags:
        tags.append("from-retrieval")

    case_id = f"case-{uuid.uuid4().hex[:8]}"
    new_case = {
        "id": case_id,
        "category": case_cat,
        "input": case_input,
        "expected": case_expected,
        "context_hint": context_hint,
        "tags": tags,
    }

    if dataset_id:
        ds = (
            await db.execute(select(EvalDataset).where(EvalDataset.id == dataset_id))
        ).scalar_one_or_none()
        if not ds:
            raise NotFoundError("目标评测集不存在", code="DATASET_NOT_FOUND")
        existing = list(ds.cases) if isinstance(ds.cases, list) else []
        ds.cases = [*existing, new_case]
        await db.commit()
        await db.refresh(ds)
        return {
            "dataset_id": ds.id,
            "dataset_name": ds.name,
            "created_dataset": False,
            "case_id": case_id,
            "case_count": len(ds.cases),
        }

    ds = EvalDataset(
        id=str(uuid.uuid4()),
        name=new_name[:160],
        description="由知识库召回测试工坊沉淀的检索回归评测集",
        tags=["from-retrieval"],
        default_kb_ids=kb_ids,
        cases=[new_case],
        created_by=str(user.get("display_name") or user.get("username") or "管理员"),
    )
    db.add(ds)
    await db.commit()
    await db.refresh(ds)
    return {
        "dataset_id": ds.id,
        "dataset_name": ds.name,
        "created_dataset": True,
        "case_id": case_id,
        "case_count": 1,
    }
