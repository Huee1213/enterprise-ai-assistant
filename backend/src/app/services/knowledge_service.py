"""Multi-knowledge-base and document lifecycle service."""

from __future__ import annotations

import hashlib
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import BadRequestError, ForbiddenError, NotFoundError
from app.core.storage import get_doc_storage
from app.documents.parser import (
    CSV_EXTENSIONS,
    HTML_EXTENSIONS,
    SUPPORTED_EXTENSIONS,
    TEXT_EXTENSIONS,
)
from app.models.knowledge import Document, DocumentChunk, KBMember, KnowledgeBase
from app.models.user import User
from app.services.retrieval_service import get_allowed_kb_ids


async def list_knowledge_bases(
    db: AsyncSession, user: dict[str, Any], *, admin_view: bool = False
) -> list[dict[str, Any]]:
    allowed = await get_allowed_kb_ids(db, user, admin_bypass=admin_view)
    if not allowed:
        return []
    kbs = (
        await db.execute(
            select(KnowledgeBase)
            .where(KnowledgeBase.id.in_(allowed))
            .order_by(KnowledgeBase.created_at.asc())
        )
    ).scalars().all()
    counts_rows = (
        await db.execute(
            select(
                Document.kb_id,
                func.count(Document.id),
                func.coalesce(func.sum(Document.chunk_count), 0),
            )
            .where(Document.kb_id.in_(allowed))
            .group_by(Document.kb_id)
        )
    ).all()
    counts_map = {r[0]: (int(r[1]), int(r[2])) for r in counts_rows}

    return [
        {
            "id": kb.id,
            "name": kb.name,
            "description": kb.description,
            "visibility": kb.visibility,
            "chunk_size": kb.chunk_size,
            "chunk_overlap": kb.chunk_overlap,
            "embedding_model": kb.embedding_model,
            "doc_count": counts_map.get(kb.id, (0, 0))[0],
            "chunk_count": counts_map.get(kb.id, (0, 0))[1],
            "created_by": kb.created_by,
            "created_at": kb.created_at.isoformat() if kb.created_at else "",
            "updated_at": kb.updated_at.isoformat() if kb.updated_at else "",
        }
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
) -> dict[str, Any]:
    vis = visibility if visibility in ("public", "department", "private", "restricted") else "public"
    kb = KnowledgeBase(
        id=str(uuid.uuid4()),
        name=name.strip(),
        description=description.strip(),
        visibility=vis,
        chunk_size=chunk_size,
        chunk_overlap=min(chunk_overlap, chunk_size // 2),
        embedding_model=settings.embedding_model,
        created_by=created_by,
    )
    db.add(kb)
    await db.flush()
    if vis in ("restricted", "private", "department"):
        db.add(KBMember(kb_id=kb.id, user_id=created_by, role="owner"))
    await db.commit()
    await db.refresh(kb)
    return {
        "id": kb.id,
        "name": kb.name,
        "description": kb.description,
        "visibility": kb.visibility,
        "chunk_size": kb.chunk_size,
        "chunk_overlap": kb.chunk_overlap,
        "embedding_model": kb.embedding_model,
        "doc_count": 0,
        "chunk_count": 0,
        "created_by": kb.created_by,
        "created_at": kb.created_at.isoformat() if kb.created_at else "",
        "updated_at": kb.updated_at.isoformat() if kb.updated_at else "",
    }


async def update_knowledge_base(
    db: AsyncSession, kb_id: str, updates: dict[str, Any]
) -> dict[str, Any]:
    kb = (await db.execute(select(KnowledgeBase).where(KnowledgeBase.id == kb_id))).scalar_one_or_none()
    if not kb:
        raise NotFoundError("知识库不存在")
    if updates.get("name") is not None:
        kb.name = str(updates["name"]).strip()
    if updates.get("description") is not None:
        kb.description = str(updates["description"]).strip()
    if updates.get("visibility") in ("public", "department", "private", "restricted"):
        kb.visibility = str(updates["visibility"])
    if updates.get("chunk_size") is not None:
        kb.chunk_size = int(updates["chunk_size"])
    if updates.get("chunk_overlap") is not None:
        kb.chunk_overlap = min(int(updates["chunk_overlap"]), kb.chunk_size // 2)
    await db.commit()
    await db.refresh(kb)
    doc_cnt = (
        await db.execute(select(func.count()).select_from(Document).where(Document.kb_id == kb.id))
    ).scalar() or 0
    chunk_cnt = (
        await db.execute(select(func.coalesce(func.sum(Document.chunk_count), 0)).where(Document.kb_id == kb.id))
    ).scalar() or 0
    return {
        "id": kb.id,
        "name": kb.name,
        "description": kb.description,
        "visibility": kb.visibility,
        "chunk_size": kb.chunk_size,
        "chunk_overlap": kb.chunk_overlap,
        "embedding_model": kb.embedding_model,
        "doc_count": int(doc_cnt),
        "chunk_count": int(chunk_cnt),
        "created_by": kb.created_by,
        "created_at": kb.created_at.isoformat() if kb.created_at else "",
        "updated_at": kb.updated_at.isoformat() if kb.updated_at else "",
    }


async def delete_knowledge_base(db: AsyncSession, kb_id: str) -> None:
    kb = (await db.execute(select(KnowledgeBase).where(KnowledgeBase.id == kb_id))).scalar_one_or_none()
    if not kb:
        raise NotFoundError("知识库不存在")
    docs = (await db.execute(select(Document).where(Document.kb_id == kb_id))).scalars().all()
    storage = get_doc_storage()
    for d in docs:
        await storage.delete(d.storage_key)
    await db.delete(kb)
    await db.commit()


async def list_kb_members(db: AsyncSession, kb_id: str) -> list[dict[str, Any]]:
    rows = (
        await db.execute(
            select(KBMember, User.username, User.display_name)
            .join(User, User.id == KBMember.user_id)
            .where(KBMember.kb_id == kb_id)
        )
    ).all()
    return [
        {
            "user_id": m.user_id,
            "username": username,
            "display_name": display_name or username,
            "role": m.role,
        }
        for m, username, display_name in rows
    ]


async def replace_kb_members(
    db: AsyncSession, kb_id: str, members: list[dict[str, str]]
) -> list[dict[str, Any]]:
    kb = (await db.execute(select(KnowledgeBase).where(KnowledgeBase.id == kb_id))).scalar_one_or_none()
    if not kb:
        raise NotFoundError("知识库不存在")
    await db.execute(delete(KBMember).where(KBMember.kb_id == kb_id))
    seen: set[str] = set()
    for m in members:
        uid = m.get("user_id", "")
        if not uid or uid in seen:
            continue
        seen.add(uid)
        role = m.get("role", "viewer")
        if role not in ("viewer", "editor", "owner"):
            role = "viewer"
        db.add(KBMember(kb_id=kb_id, user_id=uid, role=role))
    await db.commit()
    return await list_kb_members(db, kb_id)


def _doc_to_out(doc: Document, kb_name: str = "") -> dict[str, Any]:
    return {
        "id": doc.id,
        "kb_id": doc.kb_id,
        "kb_name": kb_name,
        "filename": doc.filename,
        "content_type": doc.content_type,
        "size": doc.file_size,
        "status": doc.status,
        "progress": doc.progress,
        "error_message": doc.error_message,
        "chunk_count": doc.chunk_count,
        "uploaded_at": doc.created_at.isoformat() if doc.created_at else "",
        "updated_at": doc.updated_at.isoformat() if doc.updated_at else "",
    }


async def assert_kb_access(
    db: AsyncSession, kb_id: str, user: dict[str, Any], *, admin_bypass: bool = True
) -> KnowledgeBase:
    kb = (await db.execute(select(KnowledgeBase).where(KnowledgeBase.id == kb_id))).scalar_one_or_none()
    if not kb:
        raise NotFoundError("知识库不存在")
    allowed = await get_allowed_kb_ids(db, user, [kb_id], admin_bypass=admin_bypass)
    if not allowed:
        raise ForbiddenError("无权访问该知识库")
    return kb


async def list_documents(
    db: AsyncSession, user: dict[str, Any], kb_id: str | None = None
) -> list[dict[str, Any]]:
    allowed = await get_allowed_kb_ids(
        db, user, [kb_id] if kb_id else None, admin_bypass=True
    )
    if not allowed:
        return []
    rows = (
        await db.execute(
            select(Document, KnowledgeBase.name)
            .join(KnowledgeBase, KnowledgeBase.id == Document.kb_id)
            .where(Document.kb_id.in_(allowed))
            .order_by(Document.created_at.desc())
        )
    ).all()
    return [_doc_to_out(doc, kb_name) for doc, kb_name in rows]


async def create_document_record(
    db: AsyncSession,
    *,
    kb_id: str,
    filename: str,
    content: bytes,
    uploaded_by: str,
) -> dict[str, Any]:
    kb = (await db.execute(select(KnowledgeBase).where(KnowledgeBase.id == kb_id))).scalar_one_or_none()
    if not kb:
        raise NotFoundError("知识库不存在")

    safe_name = Path(filename.replace("\\", "/")).name or "document.txt"
    ext = Path(safe_name).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise BadRequestError(
            f"不支持的文件类型: {ext}，支持 {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
        )
    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    if len(content) > max_bytes:
        raise BadRequestError(f"文件大小超过上限 {settings.max_upload_size_mb}MB")

    doc_id = str(uuid.uuid4())
    storage_key = f"{kb_id}/{doc_id}{ext}"
    await get_doc_storage().save_bytes(storage_key, content)

    doc = Document(
        id=doc_id,
        kb_id=kb_id,
        filename=safe_name,
        storage_key=storage_key,
        content_type=ext.lstrip("."),
        file_size=len(content),
        file_hash=hashlib.sha256(content).hexdigest(),
        status="pending",
        progress=0,
        error_message="",
        chunk_count=0,
        uploaded_by=uploaded_by,
    )
    db.add(doc)
    await db.commit()
    await db.refresh(doc)
    return _doc_to_out(doc, kb.name)


async def get_document_detail(
    db: AsyncSession, doc_id: str, user: dict[str, Any]
) -> dict[str, Any]:
    row = (
        await db.execute(
            select(Document, KnowledgeBase.name)
            .join(KnowledgeBase, KnowledgeBase.id == Document.kb_id)
            .where(Document.id == doc_id)
        )
    ).one_or_none()
    if not row:
        raise NotFoundError("文档不存在")
    doc, kb_name = row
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
        **_doc_to_out(doc, kb_name),
        "original_content": original_content,
        "chunks": [
            {
                "index": c.chunk_index,
                "content": c.content,
                "token_count": c.token_count,
                "metadata": c.chunk_metadata or {},
            }
            for c in chunks
        ],
    }


async def delete_document(db: AsyncSession, doc_id: str, user: dict[str, Any]) -> None:
    doc = (await db.execute(select(Document).where(Document.id == doc_id))).scalar_one_or_none()
    if not doc:
        raise NotFoundError("文档不存在")
    await assert_kb_access(db, doc.kb_id, user, admin_bypass=True)
    await get_doc_storage().delete(doc.storage_key)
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
        allowed = await get_allowed_kb_ids(db, user, [doc.kb_id], admin_bypass=True)
        if not allowed:
            continue
        await storage.delete(doc.storage_key)
        await db.delete(doc)
        deleted += 1
    await db.commit()
    return deleted
