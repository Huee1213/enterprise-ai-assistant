"""Ephemeral chat attachment parsing and prompt-context service (Valkey-backed, never writes to KB)."""

from __future__ import annotations

import asyncio
import base64
import json
import tempfile
import uuid
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.core.exceptions import BadRequestError
from app.core.redis import redis_manager
from app.documents.chunker import tokenize_for_search
from app.documents.parser import SUPPORTED_EXTENSIONS, parse_file

ATTACHMENT_KEY_PREFIX = "chat:attachment:"
CONV_ATTACHMENTS_KEY_PREFIX = "chat:conv_attachments:"
ATTACHMENT_TTL_SECONDS = 86400  # 24 hours
MAX_SINGLE_DOC_CHARS = 40_000
MAX_TOTAL_PROMPT_CHARS = 80_000
MAX_IMAGE_BYTES = 8 * 1024 * 1024  # 8 MB
MAX_TURN_IMAGES = 6
MAX_CONV_ATTACHMENTS = 15

IMAGE_MIME_MAP: dict[str, str] = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".gif": "image/gif",
}
IMAGE_EXTENSIONS = set(IMAGE_MIME_MAP.keys())
CHAT_ATTACHMENT_EXTENSIONS = SUPPORTED_EXTENSIONS | IMAGE_EXTENSIONS


def _sanitize_relative_path(raw: str, fallback_name: str) -> tuple[str, str]:
    normalized = (raw or "").replace("\\", "/").strip()
    segments = [seg for seg in normalized.split("/") if seg and seg not in {".", ".."}]
    if not segments:
        fallback_clean = (fallback_name or "document.txt").replace("\\", "/").strip()
        segments = [seg for seg in fallback_clean.split("/") if seg and seg not in {".", ".."}]
    if not segments:
        segments = ["document.txt"]
    return segments[-1], "/".join(segments)


async def parse_and_store_attachment(
    user_id: str,
    *,
    filename: str,
    relative_path: str = "",
    content: bytes,
) -> dict[str, Any]:
    """Parse an uploaded file temporarily and store extracted content in Valkey for this user."""
    safe_name, clean_rel_path = _sanitize_relative_path(relative_path, filename)
    ext = Path(safe_name).suffix.lower()
    if ext not in CHAT_ATTACHMENT_EXTENSIONS:
        raise BadRequestError(f"不支持的文件类型: {ext or '无扩展名'}")

    att_id = str(uuid.uuid4())
    content_type = ext.lstrip(".")
    file_size = len(content)

    if ext in IMAGE_EXTENSIONS:
        if file_size > MAX_IMAGE_BYTES:
            raise BadRequestError("图片大小超过 8MB 上限")
        mime = IMAGE_MIME_MAP[ext]
        data_url = f"data:{mime};base64,{base64.b64encode(content).decode('ascii')}"
        record: dict[str, Any] = {
            "id": att_id,
            "user_id": user_id,
            "filename": safe_name,
            "relative_path": clean_rel_path,
            "kind": "image",
            "content_type": content_type,
            "file_size": file_size,
            "char_count": 0,
            "preview": "图片附件",
            "truncated": False,
            "text": "",
            "data_url": data_url,
        }
        public_item: dict[str, Any] = {
            "id": att_id,
            "filename": safe_name,
            "relative_path": clean_rel_path,
            "kind": "image",
            "content_type": content_type,
            "file_size": file_size,
            "char_count": 0,
            "preview": "图片附件",
            "truncated": False,
            "status": "ready",
            "error": "",
        }
    else:
        max_bytes = settings.max_upload_size_mb * 1024 * 1024
        if file_size > max_bytes:
            raise BadRequestError(f"文件大小超过上限 {settings.max_upload_size_mb}MB")

        tmp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tmp:
                tmp.write(content)
                tmp_path = Path(tmp.name)
            raw_text = await asyncio.to_thread(parse_file, tmp_path)
        finally:
            if tmp_path is not None:
                tmp_path.unlink(missing_ok=True)

        parsed_text = (raw_text or "").strip()
        truncated = False
        if len(parsed_text) > MAX_SINGLE_DOC_CHARS:
            parsed_text = parsed_text[:MAX_SINGLE_DOC_CHARS]
            truncated = True
        preview = " ".join(parsed_text.split())[:160]
        record = {
            "id": att_id,
            "user_id": user_id,
            "filename": safe_name,
            "relative_path": clean_rel_path,
            "kind": "document",
            "content_type": content_type,
            "file_size": file_size,
            "char_count": len(parsed_text),
            "preview": preview,
            "truncated": truncated,
            "text": parsed_text,
            "data_url": "",
        }
        public_item = {
            "id": att_id,
            "filename": safe_name,
            "relative_path": clean_rel_path,
            "kind": "document",
            "content_type": content_type,
            "file_size": file_size,
            "char_count": len(parsed_text),
            "preview": preview,
            "truncated": truncated,
            "status": "ready",
            "error": "",
        }

    r = redis_manager.get_client()
    await r.setex(
        f"{ATTACHMENT_KEY_PREFIX}{user_id}:{att_id}",
        ATTACHMENT_TTL_SECONDS,
        json.dumps(record, ensure_ascii=False),
    )
    return public_item


async def delete_attachment(user_id: str, attachment_id: str) -> bool:
    r = redis_manager.get_client()
    deleted = await r.delete(f"{ATTACHMENT_KEY_PREFIX}{user_id}:{attachment_id}")
    return bool(deleted)


async def load_attachments(user_id: str, attachment_ids: list[str]) -> list[dict[str, Any]]:
    if not attachment_ids:
        return []
    r = redis_manager.get_client()
    seen: set[str] = set()
    items: list[dict[str, Any]] = []
    for raw_id in attachment_ids:
        att_id = str(raw_id or "").strip()
        if not att_id or att_id in seen:
            continue
        seen.add(att_id)
        raw = await r.get(f"{ATTACHMENT_KEY_PREFIX}{user_id}:{att_id}")
        if not raw:
            continue
        try:
            data = json.loads(raw)
        except Exception:
            continue
        if isinstance(data, dict) and data.get("user_id") == user_id:
            items.append(data)
    return items


async def remember_conversation_attachments(
    user_id: str, conversation_id: str, attachment_ids: list[str]
) -> None:
    if not attachment_ids:
        return
    r = redis_manager.get_client()
    key = f"{CONV_ATTACHMENTS_KEY_PREFIX}{user_id}:{conversation_id}"
    existing: list[str] = []
    raw = await r.get(key)
    if raw:
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                existing = [str(x) for x in parsed if x]
        except Exception:
            existing = []
    merged: list[str] = []
    for att_id in [*existing, *attachment_ids]:
        clean = str(att_id or "").strip()
        if clean and clean not in merged:
            merged.append(clean)
    merged = merged[-MAX_CONV_ATTACHMENTS:]
    await r.setex(key, ATTACHMENT_TTL_SECONDS, json.dumps(merged, ensure_ascii=False))


async def load_conversation_attachments(user_id: str, conversation_id: str) -> list[dict[str, Any]]:
    r = redis_manager.get_client()
    key = f"{CONV_ATTACHMENTS_KEY_PREFIX}{user_id}:{conversation_id}"
    raw = await r.get(key)
    if not raw:
        return []
    try:
        ids = json.loads(raw)
    except Exception:
        return []
    if not isinstance(ids, list):
        return []
    return await load_attachments(user_id, [str(x) for x in ids if x])


def to_message_attachment_meta(attachments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Compact attachment metadata safe for persisting on Message.sources (no raw text/base64)."""
    return [
        {
            "id": str(a.get("id") or ""),
            "filename": str(a.get("filename") or ""),
            "relative_path": str(a.get("relative_path") or a.get("filename") or ""),
            "kind": str(a.get("kind") or "document"),
            "content_type": str(a.get("content_type") or ""),
            "file_size": int(a.get("file_size") or 0),
            "char_count": int(a.get("char_count") or 0),
            "truncated": bool(a.get("truncated")),
        }
        for a in attachments
    ]


def build_attachment_prompt_payload(
    attachments: list[dict[str, Any]],
) -> tuple[str, list[dict[str, str]], list[dict[str, Any]]]:
    """Return (context_text, image_blocks, inspectable_sources) for LLM turns."""
    if not attachments:
        return "", [], []

    docs = [a for a in attachments if a.get("kind") == "document"]
    images = [a for a in attachments if a.get("kind") == "image"]

    doc_texts: dict[str, tuple[str, bool]] = {}
    if docs:
        per_doc_floor = max(2000, MAX_TOTAL_PROMPT_CHARS // len(docs))
        remaining = MAX_TOTAL_PROMPT_CHARS
        # Short docs first so longer docs can reuse leftover character budget
        sorted_docs = sorted(docs, key=lambda d: len(str(d.get("text") or "")))
        for idx, d in enumerate(sorted_docs):
            att_id = str(d.get("id") or idx)
            full_text = str(d.get("text") or "")
            docs_left = len(sorted_docs) - idx
            budget = max(per_doc_floor, remaining // docs_left) if docs_left > 0 else remaining
            budget = min(budget, remaining)
            trimmed = bool(d.get("truncated"))
            if len(full_text) > budget:
                body = full_text[:budget]
                trimmed = True
            else:
                body = full_text
            remaining = max(0, remaining - len(body))
            doc_texts[att_id] = (body, trimmed)

    inventory = [str(a.get("relative_path") or a.get("filename") or "") for a in attachments]
    sections: list[str] = [f"共附带 {len(attachments)} 个文件：{', '.join(inventory)}"]

    for idx, d in enumerate(docs, start=1):
        rel = str(d.get("relative_path") or d.get("filename") or f"附件{idx}")
        att_id = str(d.get("id") or "")
        body, trimmed = doc_texts.get(att_id, (str(d.get("text") or ""), bool(d.get("truncated"))))
        suffix = "\n\n[注：文件内容较长，已截断]" if trimmed else ""
        sections.append(f"### 附件 {idx}：{rel}\n{body or '（未提取到可阅读文本）'}{suffix}")

    if images:
        img_names = [str(img.get("relative_path") or img.get("filename") or "") for img in images]
        sections.append(
            f"### 图片附件（共 {len(images)} 张）\n"
            + "\n".join(f"- {name}" for name in img_names)
        )

    image_blocks: list[dict[str, str]] = [
        {
            "filename": str(img.get("relative_path") or img.get("filename") or "image"),
            "url": str(img.get("data_url") or ""),
        }
        for img in images[:MAX_TURN_IMAGES]
        if img.get("data_url")
    ]

    attachment_sources: list[dict[str, Any]] = []
    for idx, a in enumerate(attachments, start=1):
        rel = str(a.get("relative_path") or a.get("filename") or f"附件{idx}")
        if a.get("kind") == "image":
            ctype = str(a.get("content_type") or "").upper()
            size = int(a.get("file_size") or 0)
            content_preview = f"图片附件（{ctype}，{size} 字节）"
        else:
            content_preview = str(a.get("text") or "")[:1200] or "（未提取到可阅读文本）"
        attachment_sources.append(
            {
                "index": idx,
                "source_type": "attachment",
                "source": rel,
                "kb_name": "对话附件",
                "chunk_index": 0,
                "score": 1.0,
                "content": content_preview,
            }
        )

    return "\n\n".join(sections), image_blocks, attachment_sources


def build_offline_attachment_reply(query: str, attachments: list[dict[str, Any]]) -> str:
    """Build a structured local readout when no live LLM API key is configured."""
    query_tokens = {
        tok.lower() for tok in tokenize_for_search(query) if len(tok.strip()) >= 2
    }
    lines: list[str] = [
        f"已成功解析 **{len(attachments)}** 个对话附件（未存入知识库）：",
        "",
    ]
    for idx, a in enumerate(attachments, start=1):
        rel = str(a.get("relative_path") or a.get("filename") or f"附件{idx}")
        if a.get("kind") == "image":
            ctype = str(a.get("content_type") or "").upper()
            size_kb = max(1, round(int(a.get("file_size") or 0) / 1024))
            lines.append(f"### {idx}. {rel}（图片 · {ctype} · {size_kb} KB）")
            lines.append("已接收图片附件，配置支持视觉理解的模型后即可直接解读画面内容。")
            lines.append("")
            continue

        text = str(a.get("text") or "")
        char_count = int(a.get("char_count") or len(text))
        trunc_note = "，已截断" if a.get("truncated") else ""
        lines.append(f"### {idx}. {rel}（{char_count} 字{trunc_note}）")

        doc_lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        if not doc_lines:
            lines.append("未从该文件中提取到可阅读文本。")
            lines.append("")
            continue

        matched: list[str] = []
        if query_tokens:
            for ln in doc_lines:
                lower = ln.lower()
                if any(tok in lower for tok in query_tokens):
                    matched.append(ln[:220])
                if len(matched) >= 4:
                    break

        excerpt_lines = matched if matched else [ln[:220] for ln in doc_lines[:5]]
        label = "与提问相关的原文片段：" if matched else "内容摘录："
        lines.append(label)
        for ex in excerpt_lines:
            lines.append(f"- {ex}")
        lines.append("")

    lines.append(
        "> 当前未配置外部大模型 API 密钥，以上为本地解析后的结构化预览；"
        "前往「系统设置」配置模型密钥后即可由 AI 深度解读、总结并回答细节问题。"
    )
    return "\n".join(lines)
