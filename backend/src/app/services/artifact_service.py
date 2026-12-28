"""Canvas Artifact persistence, versioning, export (MD/HTML/DOCX), and Save-to-KB."""

from __future__ import annotations

import hashlib
import io
import re
import uuid
from typing import Any

from docx import Document as DocxDocument
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.exceptions import BadRequestError, NotFoundError
from app.core.storage import get_doc_storage
from app.models.chat import Artifact, ArtifactVersion
from app.models.knowledge import Document, KnowledgeBase


def html_to_markdown_simple(html: str) -> str:
    text = html or ""
    text = re.sub(r"<h1[^>]*>(.*?)</h1>", r"\n# \1\n", text, flags=re.S | re.I)
    text = re.sub(r"<h2[^>]*>(.*?)</h2>", r"\n## \1\n", text, flags=re.S | re.I)
    text = re.sub(r"<h3[^>]*>(.*?)</h3>", r"\n### \1\n", text, flags=re.S | re.I)
    text = re.sub(r"<strong[^>]*>(.*?)</strong>", r"**\1**", text, flags=re.S | re.I)
    text = re.sub(r"<em[^>]*>(.*?)</em>", r"*\1*", text, flags=re.S | re.I)
    text = re.sub(r"<li[^>]*>(.*?)</li>", r"- \1\n", text, flags=re.S | re.I)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"</p>", "\n\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _serialize_version(v: ArtifactVersion) -> dict[str, Any]:
    return {
        "id": v.id,
        "version": v.version,
        "label": v.label,
        "author": v.author,
        "content_html": v.content_html,
        "content_markdown": v.content_markdown,
        "created_at": v.created_at.isoformat() if v.created_at else "",
    }


def _serialize_artifact(a: Artifact, versions: list[ArtifactVersion] | None = None) -> dict[str, Any]:
    return {
        "id": a.id,
        "conversation_id": a.conversation_id,
        "title": a.title,
        "content_html": a.content_html,
        "content_markdown": a.content_markdown,
        "active_version": a.active_version,
        "kb_saved_doc_id": a.kb_saved_doc_id,
        "created_at": a.created_at.isoformat() if a.created_at else "",
        "updated_at": a.updated_at.isoformat() if a.updated_at else "",
        "versions": [_serialize_version(v) for v in (versions or [])],
    }


async def _fetch_versions(db: AsyncSession, artifact_id: str) -> list[ArtifactVersion]:
    return list(
        (
            await db.execute(
                select(ArtifactVersion)
                .where(ArtifactVersion.artifact_id == artifact_id)
                .order_by(ArtifactVersion.version.desc())
            )
        ).scalars().all()
    )


async def list_artifacts(
    db: AsyncSession, *, user_id: str, conversation_id: str | None = None
) -> list[dict[str, Any]]:
    stmt = select(Artifact).where(Artifact.user_id == user_id)
    if conversation_id:
        stmt = stmt.where(Artifact.conversation_id == conversation_id)
    rows = (await db.execute(stmt.order_by(desc(Artifact.updated_at)))).scalars().all()
    result: list[dict[str, Any]] = []
    for a in rows:
        versions = await _fetch_versions(db, a.id)
        result.append(_serialize_artifact(a, versions))
    return result


async def get_artifact(db: AsyncSession, artifact_id: str, *, user_id: str) -> dict[str, Any]:
    a = (
        await db.execute(
            select(Artifact).where(Artifact.id == artifact_id, Artifact.user_id == user_id)
        )
    ).scalar_one_or_none()
    if not a:
        raise NotFoundError("画布文档不存在")
    return _serialize_artifact(a, await _fetch_versions(db, a.id))


async def create_artifact(
    db: AsyncSession,
    *,
    user: dict[str, Any],
    title: str,
    conversation_id: str | None = None,
    content_html: str = "",
    content_markdown: str = "",
    label: str = "v1 · 初始版本",
) -> dict[str, Any]:
    md = content_markdown or html_to_markdown_simple(content_html)
    art = Artifact(
        id=str(uuid.uuid4()),
        user_id=user["user_id"],
        conversation_id=conversation_id,
        title=title.strip()[:200],
        content_html=content_html,
        content_markdown=md,
        active_version=1,
    )
    db.add(art)
    await db.flush()
    ver = ArtifactVersion(
        artifact_id=art.id,
        version=1,
        label=label[:120],
        author=user.get("display_name") or user.get("username") or "",
        content_html=content_html,
        content_markdown=md,
    )
    db.add(ver)
    await db.commit()
    await db.refresh(art)
    return _serialize_artifact(art, [ver])


async def update_artifact(
    db: AsyncSession,
    artifact_id: str,
    *,
    user_id: str,
    updates: dict[str, Any],
) -> dict[str, Any]:
    a = (
        await db.execute(
            select(Artifact).where(Artifact.id == artifact_id, Artifact.user_id == user_id)
        )
    ).scalar_one_or_none()
    if not a:
        raise NotFoundError("画布文档不存在")
    if updates.get("title") is not None:
        a.title = str(updates["title"]).strip()[:200]
    if updates.get("content_html") is not None:
        a.content_html = str(updates["content_html"])
        if updates.get("content_markdown") is None:
            a.content_markdown = html_to_markdown_simple(a.content_html)
    if updates.get("content_markdown") is not None:
        a.content_markdown = str(updates["content_markdown"])
    await db.commit()
    await db.refresh(a)
    return _serialize_artifact(a, await _fetch_versions(db, a.id))


async def delete_artifact(db: AsyncSession, artifact_id: str, *, user_id: str) -> None:
    a = (
        await db.execute(
            select(Artifact).where(Artifact.id == artifact_id, Artifact.user_id == user_id)
        )
    ).scalar_one_or_none()
    if not a:
        raise NotFoundError("画布文档不存在")
    await db.delete(a)
    await db.commit()


async def save_artifact_version(
    db: AsyncSession,
    artifact_id: str,
    *,
    user: dict[str, Any],
    label: str = "手动保存版本",
    content_html: str | None = None,
    content_markdown: str | None = None,
) -> dict[str, Any]:
    a = (
        await db.execute(
            select(Artifact).where(Artifact.id == artifact_id, Artifact.user_id == user["user_id"])
        )
    ).scalar_one_or_none()
    if not a:
        raise NotFoundError("画布文档不存在")
    versions = await _fetch_versions(db, a.id)
    next_ver = (versions[0].version if versions else 0) + 1
    html = content_html if content_html is not None else a.content_html
    md = content_markdown if content_markdown is not None else html_to_markdown_simple(html)
    a.content_html = html
    a.content_markdown = md
    a.active_version = next_ver
    ver = ArtifactVersion(
        artifact_id=a.id,
        version=next_ver,
        label=(label or f"v{next_ver}")[:120],
        author=user.get("display_name") or user.get("username") or "",
        content_html=html,
        content_markdown=md,
    )
    db.add(ver)
    await db.commit()
    await db.refresh(a)
    return _serialize_artifact(a, await _fetch_versions(db, a.id))


async def restore_artifact_version(
    db: AsyncSession, artifact_id: str, version: int, *, user_id: str
) -> dict[str, Any]:
    a = (
        await db.execute(
            select(Artifact).where(Artifact.id == artifact_id, Artifact.user_id == user_id)
        )
    ).scalar_one_or_none()
    if not a:
        raise NotFoundError("画布文档不存在")
    target = (
        await db.execute(
            select(ArtifactVersion).where(
                ArtifactVersion.artifact_id == a.id, ArtifactVersion.version == version
            )
        )
    ).scalar_one_or_none()
    if not target:
        raise NotFoundError("指定版本不存在")
    a.content_html = target.content_html
    a.content_markdown = target.content_markdown
    a.active_version = target.version
    await db.commit()
    await db.refresh(a)
    return _serialize_artifact(a, await _fetch_versions(db, a.id))


def export_artifact_bytes(artifact: dict[str, Any], fmt: str) -> tuple[bytes, str, str]:
    title = re.sub(r'[\\/*?:"<>|]+', "_", artifact.get("title") or "document").strip() or "document"
    fmt_clean = fmt.lower().strip()
    if fmt_clean == "md":
        md = artifact.get("content_markdown") or html_to_markdown_simple(artifact.get("content_html", ""))
        return md.encode("utf-8"), "text/markdown; charset=utf-8", f"{title}.md"
    if fmt_clean == "html":
        html = artifact.get("content_html") or f"<pre>{artifact.get('content_markdown', '')}</pre>"
        doc = f"<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'><title>{title}</title></head><body>{html}</body></html>"
        return doc.encode("utf-8"), "text/html; charset=utf-8", f"{title}.html"
    if fmt_clean == "docx":
        docx = DocxDocument()
        docx.add_heading(artifact.get("title") or "文档", level=1)
        md = artifact.get("content_markdown") or html_to_markdown_simple(artifact.get("content_html", ""))
        for line in md.splitlines():
            stripped = line.strip()
            if not stripped:
                continue
            if stripped.startswith("## "):
                docx.add_heading(stripped[3:], level=2)
            elif stripped.startswith("# "):
                docx.add_heading(stripped[2:], level=1)
            elif stripped.startswith("- "):
                docx.add_paragraph(stripped[2:], style="List Bullet")
            else:
                docx.add_paragraph(stripped)
        buf = io.BytesIO()
        docx.save(buf)
        return (
            buf.getvalue(),
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            f"{title}.docx",
        )
    raise BadRequestError(f"不支持的导出格式: {fmt}")


async def save_artifact_to_kb(
    db: AsyncSession,
    artifact_id: str,
    *,
    kb_id: str,
    user: dict[str, Any],
) -> dict[str, Any]:
    a = (
        await db.execute(
            select(Artifact).where(Artifact.id == artifact_id, Artifact.user_id == user["user_id"])
        )
    ).scalar_one_or_none()
    if not a:
        raise NotFoundError("画布文档不存在")
    kb = (await db.execute(select(KnowledgeBase).where(KnowledgeBase.id == kb_id))).scalar_one_or_none()
    if not kb:
        raise NotFoundError("目标知识库不存在")
    from app.services import knowledge_service

    await knowledge_service.assert_kb_access(db, kb_id, user, admin_bypass=True)

    md = a.content_markdown or html_to_markdown_simple(a.content_html) or a.title
    raw_bytes = md.encode("utf-8")
    safe_name = re.sub(r'[\\/*?:"<>|]+', "_", a.title).strip()[:120] or "canvas_doc"
    filename = f"{safe_name}.md"
    doc_id = str(uuid.uuid4())
    storage_key = await get_doc_storage().save_bytes(f"{doc_id}_{filename}", raw_bytes)
    doc = Document(
        id=doc_id,
        kb_id=kb.id,
        filename=filename,
        storage_key=storage_key,
        content_type="md",
        file_size=len(raw_bytes),
        file_hash=hashlib.sha256(raw_bytes).hexdigest(),
        status="pending",
        progress=0,
        uploaded_by=user.get("user_id"),
    )
    db.add(doc)
    a.kb_saved_doc_id = doc.id
    await db.commit()

    from app.workers.tasks import process_document_task, run_process_document

    if settings.taskiq_inmemory or settings.testing:
        await run_process_document(doc.id)
    else:
        try:
            await process_document_task.kiq(doc.id)
        except Exception:
            await run_process_document(doc.id)

    await db.refresh(doc)
    return {"document_id": doc.id, "kb_id": kb.id, "status": doc.status, "filename": doc.filename}
