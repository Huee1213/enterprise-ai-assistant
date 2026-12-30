"""Canvas Artifact persistence, versioning, export (MD/HTML/DOCX), and Save-to-KB."""

from __future__ import annotations

import difflib
import html as html_lib
import io
import re
import time
import uuid
from typing import Any

from docx import Document as DocxDocument
from langchain_core.messages import HumanMessage, SystemMessage
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.llm_factory import build_chat_model
from app.core.config import settings
from app.core.exceptions import BadRequestError, NotFoundError
from app.models.chat import Artifact, ArtifactVersion
from app.models.knowledge import Document, KnowledgeBase


def _strip_inline_tags(fragment: str) -> str:
    text = re.sub(r"<strong[^>]*>(.*?)</strong>", r"**\1**", fragment, flags=re.S | re.I)
    text = re.sub(r"<b[^>]*>(.*?)</b>", r"**\1**", text, flags=re.S | re.I)
    text = re.sub(r"<em[^>]*>(.*?)</em>", r"*\1*", text, flags=re.S | re.I)
    text = re.sub(r"<i[^>]*>(.*?)</i>", r"*\1*", text, flags=re.S | re.I)
    text = re.sub(r"<code[^>]*>(.*?)</code>", r"`\1`", text, flags=re.S | re.I)
    text = re.sub(r"<br\s*/?>", " ", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    return html_lib.unescape(text).strip()


def _convert_html_table(table_html: str) -> str:
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", table_html, flags=re.S | re.I)
    if not rows:
        return ""
    md_rows: list[str] = []
    for r_idx, row in enumerate(rows):
        cells = re.findall(r"<(?:th|td)[^>]*>(.*?)</(?:th|td)>", row, flags=re.S | re.I)
        if not cells:
            continue
        cleaned = [_strip_inline_tags(c).replace("\n", " ").replace("|", "\\|") for c in cells]
        md_rows.append("| " + " | ".join(cleaned) + " |")
        if r_idx == 0:
            md_rows.append("| " + " | ".join("---" for _ in cleaned) + " |")
    return "\n" + "\n".join(md_rows) + "\n\n"


def _convert_ordered_list(ol_html: str) -> str:
    items = re.findall(r"<li[^>]*>(.*?)</li>", ol_html, flags=re.S | re.I)
    return "\n" + "\n".join(f"{idx}. {_strip_inline_tags(it)}" for idx, it in enumerate(items, 1)) + "\n\n"


def html_to_markdown_simple(html: str) -> str:
    text = html or ""
    # Code blocks first so inner HTML stays untouched
    def _code_repl(match: re.Match[str]) -> str:
        inner = html_lib.unescape(re.sub(r"<[^>]+>", "", match.group(1)))
        return f"\n```\n{inner.strip()}\n```\n\n"

    text = re.sub(r"<pre[^>]*><code[^>]*>(.*?)</code></pre>", _code_repl, text, flags=re.S | re.I)
    text = re.sub(r"<pre[^>]*>(.*?)</pre>", _code_repl, text, flags=re.S | re.I)
    text = re.sub(r"<table[^>]*>(.*?)</table>", lambda m: _convert_html_table(m.group(1)), text, flags=re.S | re.I)
    text = re.sub(r"<ol[^>]*>(.*?)</ol>", lambda m: _convert_ordered_list(m.group(1)), text, flags=re.S | re.I)
    text = re.sub(
        r"<blockquote[^>]*>(.*?)</blockquote>",
        lambda m: "\n" + "\n".join(f"> {ln}" for ln in _strip_inline_tags(m.group(1)).splitlines() if ln.strip()) + "\n\n",
        text,
        flags=re.S | re.I,
    )
    text = re.sub(r"<hr\s*/?>", "\n---\n\n", text, flags=re.I)
    text = re.sub(r"<h1[^>]*>(.*?)</h1>", lambda m: f"\n# {_strip_inline_tags(m.group(1))}\n\n", text, flags=re.S | re.I)
    text = re.sub(r"<h2[^>]*>(.*?)</h2>", lambda m: f"\n## {_strip_inline_tags(m.group(1))}\n\n", text, flags=re.S | re.I)
    text = re.sub(r"<h3[^>]*>(.*?)</h3>", lambda m: f"\n### {_strip_inline_tags(m.group(1))}\n\n", text, flags=re.S | re.I)
    text = re.sub(r"<li[^>]*>(.*?)</li>", lambda m: f"- {_strip_inline_tags(m.group(1))}\n", text, flags=re.S | re.I)
    text = re.sub(r"<strong[^>]*>(.*?)</strong>", r"**\1**", text, flags=re.S | re.I)
    text = re.sub(r"<b[^>]*>(.*?)</b>", r"**\1**", text, flags=re.S | re.I)
    text = re.sub(r"<em[^>]*>(.*?)</em>", r"*\1*", text, flags=re.S | re.I)
    text = re.sub(r"<i[^>]*>(.*?)</i>", r"*\1*", text, flags=re.S | re.I)
    text = re.sub(r"<code[^>]*>(.*?)</code>", r"`\1`", text, flags=re.S | re.I)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.I)
    text = re.sub(r"</p>", "\n\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    text = html_lib.unescape(text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def markdown_to_html_simple(md: str) -> str:
    """Convert basic Markdown (headings, lists, blockquotes, tables, code blocks, paragraphs) to HTML for Tiptap."""
    lines = (md or "").splitlines()
    out: list[str] = []
    in_code = False
    code_buf: list[str] = []
    in_ul = False
    in_ol = False
    table_buf: list[str] = []

    def _inline(s: str) -> str:
        esc = html_lib.escape(s)
        esc = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", esc)
        esc = re.sub(r"\*(.+?)\*", r"<em>\1</em>", esc)
        esc = re.sub(r"`([^`]+)`", r"<code>\1</code>", esc)
        return esc

    def _close_lists() -> None:
        nonlocal in_ul, in_ol
        if in_ul:
            out.append("</ul>")
            in_ul = False
        if in_ol:
            out.append("</ol>")
            in_ol = False

    def _flush_table() -> None:
        nonlocal table_buf
        if not table_buf:
            return
        rows = []
        for raw in table_buf:
            cells = [c.strip() for c in raw.strip().strip("|").split("|")]
            if all(re.match(r"^:?-{2,}:?$", c) for c in cells if c):
                continue
            rows.append(cells)
        if rows:
            out.append("<table>")
            for idx, cells in enumerate(rows):
                tag = "th" if idx == 0 else "td"
                out.append("<tr>" + "".join(f"<{tag}>{_inline(c)}</{tag}>" for c in cells) + "</tr>")
            out.append("</table>")
        table_buf = []

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("```"):
            _close_lists()
            _flush_table()
            if in_code:
                out.append("<pre><code>" + html_lib.escape("\n".join(code_buf)) + "</code></pre>")
                code_buf = []
                in_code = False
            else:
                in_code = True
            continue
        if in_code:
            code_buf.append(line)
            continue
        if stripped.startswith("|") and stripped.endswith("|") and "|" in stripped[1:-1]:
            _close_lists()
            table_buf.append(stripped)
            continue
        if table_buf:
            _flush_table()
        if not stripped:
            _close_lists()
            continue
        if stripped == "---":
            _close_lists()
            out.append("<hr />")
        elif stripped.startswith("### "):
            _close_lists()
            out.append(f"<h3>{_inline(stripped[4:])}</h3>")
        elif stripped.startswith("## "):
            _close_lists()
            out.append(f"<h2>{_inline(stripped[3:])}</h2>")
        elif stripped.startswith("# "):
            _close_lists()
            out.append(f"<h1>{_inline(stripped[2:])}</h1>")
        elif stripped.startswith("> "):
            _close_lists()
            out.append(f"<blockquote><p>{_inline(stripped[2:])}</p></blockquote>")
        elif re.match(r"^[-*]\s+", stripped):
            if in_ol:
                out.append("</ol>")
                in_ol = False
            if not in_ul:
                out.append("<ul>")
                in_ul = True
            item_text = re.sub(r"^[-*]\s+", "", stripped)
            out.append(f"<li>{_inline(item_text)}</li>")
        elif re.match(r"^\d+\.\s+", stripped):
            if in_ul:
                out.append("</ul>")
                in_ul = False
            if not in_ol:
                out.append("<ol>")
                in_ol = True
            item_text = re.sub(r"^\d+\.\s+", "", stripped)
            out.append(f"<li>{_inline(item_text)}</li>")
        else:
            _close_lists()
            out.append(f"<p>{_inline(stripped)}</p>")

    _close_lists()
    _flush_table()
    if in_code and code_buf:
        out.append("<pre><code>" + html_lib.escape("\n".join(code_buf)) + "</code></pre>")
    return "\n".join(out)


def build_line_diff(old_text: str, new_text: str) -> dict[str, Any]:
    """Build structured line-level diff payload matching PromptOptimizeSheet format."""
    old_lines = (old_text or "").splitlines()
    new_lines = (new_text or "").splitlines()
    matcher = difflib.SequenceMatcher(a=old_lines, b=new_lines)
    diff_lines: list[dict[str, str]] = []
    added = 0
    removed = 0
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for ln in old_lines[i1:i2]:
                diff_lines.append({"type": "equal", "text": ln})
        elif tag == "delete":
            for ln in old_lines[i1:i2]:
                diff_lines.append({"type": "remove", "text": ln})
                removed += 1
        elif tag == "insert":
            for ln in new_lines[j1:j2]:
                diff_lines.append({"type": "add", "text": ln})
                added += 1
        elif tag == "replace":
            for ln in old_lines[i1:i2]:
                diff_lines.append({"type": "remove", "text": ln})
                removed += 1
            for ln in new_lines[j1:j2]:
                diff_lines.append({"type": "add", "text": ln})
                added += 1
    return {
        "diff_lines": diff_lines,
        "added_lines": added,
        "removed_lines": removed,
    }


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

    md = a.content_markdown or html_to_markdown_simple(a.content_html) or a.title
    raw_bytes = md.encode("utf-8")
    safe_name = re.sub(r'[\\/*?:"<>|]+', "_", a.title).strip()[:120] or "canvas_doc"
    filename = f"{safe_name}.md"
    doc_dict = await knowledge_service.create_document_record(
        db,
        kb_id=kb.id,
        filename=filename,
        content=raw_bytes,
        uploaded_by=str(user.get("user_id") or ""),
        user=user,
        duplicate_policy="keep_both",
        source_type="canvas_artifact",
    )
    a.kb_saved_doc_id = doc_dict["id"]
    await db.commit()

    from app.workers.tasks import process_document_task, run_process_document

    if settings.taskiq_inmemory or settings.testing:
        await run_process_document(doc_dict["id"])
    else:
        try:
            await process_document_task.kiq(doc_dict["id"])
        except Exception:
            await run_process_document(doc_dict["id"])

    refreshed = (
        await db.execute(select(Document).where(Document.id == doc_dict["id"]))
    ).scalar_one_or_none()
    return {
        "document_id": doc_dict["id"],
        "kb_id": kb.id,
        "status": refreshed.status if refreshed else doc_dict["status"],
        "filename": doc_dict["filename"],
    }


async def diff_artifact_versions(
    db: AsyncSession,
    artifact_id: str,
    *,
    user_id: str,
    from_version: int,
    to_version: str = "draft",
) -> dict[str, Any]:
    a = (
        await db.execute(
            select(Artifact).where(Artifact.id == artifact_id, Artifact.user_id == user_id)
        )
    ).scalar_one_or_none()
    if not a:
        raise NotFoundError("画布文档不存在")

    src_ver = (
        await db.execute(
            select(ArtifactVersion).where(
                ArtifactVersion.artifact_id == a.id, ArtifactVersion.version == from_version
            )
        )
    ).scalar_one_or_none()
    if not src_ver:
        raise NotFoundError(f"起始版本 v{from_version} 不存在")
    from_md = src_ver.content_markdown or html_to_markdown_simple(src_ver.content_html)
    from_label = src_ver.label or f"v{src_ver.version}"

    to_clean = str(to_version or "draft").strip().lower()
    if to_clean == "draft":
        to_md = a.content_markdown or html_to_markdown_simple(a.content_html)
        to_label = "当前草稿"
    else:
        try:
            tv = int(to_clean.lstrip("v"))
        except ValueError as exc:
            raise BadRequestError("目标版本号格式无效") from exc
        dst_ver = (
            await db.execute(
                select(ArtifactVersion).where(
                    ArtifactVersion.artifact_id == a.id, ArtifactVersion.version == tv
                )
            )
        ).scalar_one_or_none()
        if not dst_ver:
            raise NotFoundError(f"目标版本 v{tv} 不存在")
        to_md = dst_ver.content_markdown or html_to_markdown_simple(dst_ver.content_html)
        to_label = dst_ver.label or f"v{dst_ver.version}"

    diff = build_line_diff(from_md, to_md)
    return {
        "artifact_id": a.id,
        "from_version": str(from_version),
        "from_label": from_label,
        "to_version": to_clean,
        "to_label": to_label,
        "from_markdown": from_md,
        "to_markdown": to_md,
        **diff,
    }


_ACTION_PROMPTS: dict[str, str] = {
    "polish": "润色表达：优化语言流畅度、专业性与段落节奏，保留全部核心事实与结构。",
    "expand": "扩写细节：补充关键论证、实施步骤、风控提示或示例说明，增强可执行性。",
    "shorten": "精简要点：删去冗余修饰语，将核心信息提炼为更紧凑的要点。",
    "formal": "正式公文风：改写为严谨规范的企业正式公文与管理报告语气。",
    "fix_grammar": "纠错校对：修正错别字、标点规范、重复用词及病句，尽量保持原结构。",
    "summarize_table": "提炼行动项表格：保留必要背景后，将任务与要点整理为清晰的 Markdown 表格（事项 | 说明 | 责任/优先级）。",
    "custom": "按用户自定义指令修改当前文档。",
}


def _offline_ai_edit(action: str, source_md: str, instruction: str) -> tuple[str, str]:
    text = (source_md or "").strip()
    if not text:
        return "", "文档内容为空，未生成修改。"
    if action == "shorten":
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        kept = [ln for ln in lines if ln.startswith("#") or ln.startswith("-") or ln.startswith("|") or len(ln) <= 90]
        if not kept:
            kept = [ln[:80] + ("..." if len(ln) > 80 else "") for ln in lines[:6]]
        return "\n\n".join(kept[: min(len(kept), max(3, len(lines) // 2 + 1))]), "已精简冗余段落（离线规则模式）"
    if action == "summarize_table":
        bullets = [
            re.sub(r"^[-*\d.\s]+", "", ln.strip())
            for ln in text.splitlines()
            if ln.strip() and not ln.strip().startswith("#") and not ln.strip().startswith("|")
        ][:8]
        rows = ["| 序号 | 关键事项 / 要点 | 建议优先级 |", "| --- | --- | --- |"]
        for i, b in enumerate(bullets, 1):
            rows.append(f"| {i} | {b[:80].replace('|', '/')} | 中 |")
        return text + "\n\n## 行动项汇总\n\n" + "\n".join(rows), "已提炼行动项 Markdown 表格（离线规则模式）"
    if action == "expand":
        return (
            text + "\n\n## 补充说明与执行要点\n\n- 明确责任人与时间节点，确保可落地追踪。\n- 对关键指标设定验收标准与复盘节奏。",
            "已追加执行要点框架（离线规则模式）",
        )
    if action == "formal":
        revised = text.replace("咱们", "本团队").replace("我觉得", "经评估建议").replace("！", "。")
        return revised, "已完成正式语气规整（离线规则模式）"
    if action == "fix_grammar":
        revised = re.sub(r"[ \t]+", " ", text)
        revised = revised.replace(",,", "，").replace("。。", "。").replace(";;", "；")
        return revised, "已完成基础标点与空白校对（离线规则模式）"
    if action == "custom" and instruction.strip():
        return (
            text + f"\n\n> AI 修订备注（未配置外部 LLM，已记录指令）：{instruction.strip()}",
            "当前未配置外部 LLM，已附加自定义指令备注",
        )
    # polish fallback
    cleaned = "\n".join(ln.rstrip() for ln in text.splitlines())
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    if cleaned == text:
        cleaned = f"{cleaned}\n\n> 提示：已进行基础排版规整；配置外部 LLM 密钥后可获得深度智能润色。"
    return cleaned, "已完成基础排版润色（离线规则模式）"


async def ai_edit_artifact(
    db: AsyncSession,
    artifact_id: str,
    *,
    user: dict[str, Any],
    cfg: dict[str, Any],
    payload: dict[str, Any],
) -> dict[str, Any]:
    from app.services import audit_service

    a = (
        await db.execute(
            select(Artifact).where(Artifact.id == artifact_id, Artifact.user_id == user["user_id"])
        )
    ).scalar_one_or_none()
    if not a:
        raise NotFoundError("画布文档不存在")

    action = str(payload.get("action") or "polish").strip().lower()
    instruction = str(payload.get("instruction") or "").strip()
    source_html = payload.get("content_html") if payload.get("content_html") is not None else a.content_html
    source_md = (
        str(payload["content_markdown"])
        if payload.get("content_markdown") is not None
        else html_to_markdown_simple(str(source_html or ""))
    )
    selected_text = str(payload.get("selected_text") or "").strip()
    target_text = selected_text or source_md

    has_live_llm = bool(str(cfg.get("llm_api_key") or "").strip()) or (
        str(cfg.get("llm_provider") or "").lower() == "ollama"
    )
    active_model = str(cfg.get("llm_model") or "")
    t0 = time.perf_counter()
    usage: dict[str, int] = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "latency_ms": 0}
    summary = ""
    revised_target = ""

    if has_live_llm and target_text.strip():
        action_guide = _ACTION_PROMPTS.get(action, _ACTION_PROMPTS["polish"])
        sys_msg = (
            "你是企业专业文档编辑助手。请严格遵循编辑任务改写用户提供的 Markdown 文本，"
            "直接输出修订后的完整 Markdown 正文，不要添加多余寒暄或外层代码围栏。"
        )
        user_msg = f"【编辑任务】{action_guide}"
        if instruction:
            user_msg += f"\n【补充指令】{instruction}"
        user_msg += f"\n\n【原始文本】\n{target_text[:16000]}"
        try:
            llm = build_chat_model(cfg, streaming=False)
            resp = await llm.ainvoke([SystemMessage(content=sys_msg), HumanMessage(content=user_msg)])
            revised_target = str(resp.content or "").strip()
            # Strip accidental outer ```markdown fences
            fence_match = re.match(r"^```(?:markdown|md)?\s*\n([\s\S]*?)\n```$", revised_target, flags=re.I)
            if fence_match:
                revised_target = fence_match.group(1).strip()
            um = getattr(resp, "usage_metadata", None) or {}
            if isinstance(um, dict):
                pt = int(um.get("input_tokens") or 0)
                ct = int(um.get("output_tokens") or 0)
                usage["prompt_tokens"] = pt
                usage["completion_tokens"] = ct
                usage["total_tokens"] = int(um.get("total_tokens") or (pt + ct))
            summary = f"已按「{action}」完成 AI 修订"
        except Exception:
            revised_target, summary = _offline_ai_edit(action, target_text, instruction)
    else:
        revised_target, summary = _offline_ai_edit(action, target_text, instruction)

    usage["latency_ms"] = max(0, int((time.perf_counter() - t0) * 1000))
    revised_md = (
        source_md.replace(selected_text, revised_target, 1)
        if selected_text and selected_text in source_md
        else revised_target
    )
    revised_html = markdown_to_html_simple(revised_md)
    diff = build_line_diff(source_md, revised_md)

    await audit_service.record_llm_usage(
        db,
        user_id=user["user_id"],
        username=user.get("username", ""),
        conversation_id=a.conversation_id,
        api_key_id=user.get("api_key_id"),
        mode="artifact_edit",
        provider=str(cfg.get("llm_provider") or ""),
        model=active_model,
        prompt_tokens=usage["prompt_tokens"],
        completion_tokens=usage["completion_tokens"],
        total_tokens=usage["total_tokens"],
        latency_ms=usage["latency_ms"],
        status="ok",
        query_preview=f"[{action}] {instruction or a.title}"[:280],
        response_preview=revised_md[:500],
    )
    await audit_service.record_audit(
        db,
        action="artifact.ai_edit",
        user=user,
        resource_type="artifact",
        resource_id=a.id,
        detail={"action": action, "added_lines": diff["added_lines"], "removed_lines": diff["removed_lines"]},
    )

    return {
        "artifact_id": a.id,
        "action": action,
        "original_markdown": source_md,
        "revised_markdown": revised_md,
        "revised_html": revised_html,
        "summary": summary,
        "model": active_model,
        "usage": usage,
        **diff,
    }

