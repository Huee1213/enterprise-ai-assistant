"""Multi-strategy chunking (Markdown, recursive, paragraph, Q&A) and jieba bilingual tokenization."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any

import jieba
from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter

jieba.setLogLevel(logging.WARNING)

_SPLIT_TOKEN_RE = re.compile(r"[\w\u4e00-\u9fff]+")
SUPPORTED_CHUNK_STRATEGIES = ("smart_markdown", "recursive", "paragraph", "qa_pair")

_QA_BLOCK_RE = re.compile(
    r"(?ms)(?:^|\n)[ \t]*(?:(?:#{1,3}[ \t]+)?(?:Q\d*|Question\d*|问)\s*[:：]\s*.+?)"
    r"(?=(?:\n[ \t]*(?:#{1,3}[ \t]+)?(?:Q\d*|Question\d*|问)\s*[:：])|\Z)"
)
_QA_HAS_ANSWER_RE = re.compile(r"(?m)^[ \t]*(?:A\d*|Answer\d*|答)\s*[:：]")
_QA_HEADER_RE = re.compile(
    r"(?ms)(?:^|\n)(#{1,3}[ \t]*(?:Q\d*|问)[^\n]*\n.*?)(?=(?:\n#{1,3}[ \t]*(?:Q\d*|问))|\Z)"
)
_DEFAULT_SEPARATORS = ["\n\n", "\n", "。", "！", "？", ".", " ", ""]


@dataclass
class TextChunk:
    index: int
    content: str
    search_tokens: str
    token_count: int
    metadata: dict[str, Any] = field(default_factory=dict)


def tokenize_for_search(text: str) -> str:
    """Segment Chinese & English text into space-delimited lowercase tokens for Postgres simple tsvector."""
    if not text:
        return ""
    tokens: list[str] = []
    for seg in jieba.cut_for_search(text.lower()):
        seg = seg.strip()
        if seg and _SPLIT_TOKEN_RE.search(seg):
            tokens.append(seg)
    return " ".join(tokens)


def estimate_tokens(text: str) -> int:
    try:
        import tiktoken

        enc = tiktoken.get_encoding("cl100k_base")
        return len(enc.encode(text))
    except Exception:
        return max(1, len(text) // 3)


def _decode_separator(raw: str | None) -> str:
    if not raw:
        return ""
    # Convert escaped sequences typed in UI inputs (\n, \t) safely
    decoded = raw.replace("\\r\\n", "\n").replace("\\n", "\n").replace("\\t", "\t")
    decoded = decoded.replace("\x00", "")
    return decoded[:64]


def _build_recursive_splitter(
    chunk_size: int, chunk_overlap: int, custom_separator: str = ""
) -> RecursiveCharacterTextSplitter:
    seps = list(_DEFAULT_SEPARATORS)
    decoded = _decode_separator(custom_separator)
    if decoded:
        if decoded in seps:
            seps.remove(decoded)
        seps.insert(0, decoded)
    return RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=seps,
    )


def _split_paragraphs(
    content: str,
    *,
    chunk_size: int,
    chunk_overlap: int,
    custom_separator: str,
    base_metadata: dict[str, Any],
) -> list[tuple[str, dict[str, Any]]]:
    decoded = _decode_separator(custom_separator)
    if decoded:
        raw_paras = [p.strip() for p in content.split(decoded) if p.strip()]
    else:
        raw_paras = [p.strip() for p in re.split(r"\n\s*\n+", content) if p.strip()]

    if not raw_paras:
        return []

    fallback_splitter = _build_recursive_splitter(chunk_size, chunk_overlap, custom_separator)
    pieces: list[tuple[str, dict[str, Any]]] = []
    buffer: list[str] = []
    buffer_len = 0

    def _flush() -> None:
        nonlocal buffer, buffer_len
        if not buffer:
            return
        merged = "\n\n".join(buffer).strip()
        if merged:
            pieces.append((merged, {**base_metadata, "chunk_type": "paragraph"}))
        if chunk_overlap > 0 and merged:
            tail = merged[-chunk_overlap:].strip()
            buffer = [tail] if tail else []
            buffer_len = len(tail)
        else:
            buffer = []
            buffer_len = 0

    for para in raw_paras:
        if len(para) > chunk_size:
            _flush()
            # Drop overlap seed before splitting an oversized paragraph cleanly
            buffer = []
            buffer_len = 0
            for sc in fallback_splitter.split_text(para):
                if sc.strip():
                    pieces.append((sc.strip(), {**base_metadata, "chunk_type": "paragraph"}))
            continue

        join_cost = 2 if buffer else 0
        if buffer and buffer_len + join_cost + len(para) > chunk_size:
            _flush()
            # Avoid duplicating the entire overlap if adding para exceeds chunk_size
            if buffer and buffer_len + 2 + len(para) > chunk_size:
                buffer = []
                buffer_len = 0
        buffer.append(para)
        buffer_len += (2 if len(buffer) > 1 else 0) + len(para)

    if buffer:
        merged = "\n\n".join(buffer).strip()
        if merged and (not pieces or merged != pieces[-1][0]):
            pieces.append((merged, {**base_metadata, "chunk_type": "paragraph"}))
    return pieces


def _split_qa_pairs(
    content: str,
    *,
    chunk_size: int,
    chunk_overlap: int,
    custom_separator: str,
    base_metadata: dict[str, Any],
) -> list[tuple[str, dict[str, Any]]]:
    qa_blocks: list[str] = []
    for match in _QA_BLOCK_RE.finditer(content):
        block = match.group(0).strip()
        if block and _QA_HAS_ANSWER_RE.search(block):
            qa_blocks.append(block)

    if not qa_blocks:
        for match in _QA_HEADER_RE.finditer(content):
            block = match.group(1).strip()
            if block:
                qa_blocks.append(block)

    if not qa_blocks:
        splitter = _build_recursive_splitter(chunk_size, chunk_overlap, custom_separator)
        return [(sc.strip(), dict(base_metadata)) for sc in splitter.split_text(content) if sc.strip()]

    splitter = _build_recursive_splitter(chunk_size, chunk_overlap, custom_separator)
    pieces: list[tuple[str, dict[str, Any]]] = []
    for block in qa_blocks:
        if len(block) <= max(chunk_size, int(chunk_size * 1.5)):
            pieces.append((block, {**base_metadata, "chunk_type": "qa"}))
        else:
            for sc in splitter.split_text(block):
                if sc.strip():
                    pieces.append((sc.strip(), {**base_metadata, "chunk_type": "qa"}))
    return pieces


def chunk_text(
    content: str,
    *,
    chunk_size: int = 1000,
    chunk_overlap: int = 200,
    is_markdown: bool = False,
    base_metadata: dict[str, Any] | None = None,
    strategy: str = "smart_markdown",
    custom_separator: str = "",
) -> list[TextChunk]:
    if not content or not content.strip():
        return []

    chunk_size = max(100, int(chunk_size))
    chunk_overlap = max(0, min(int(chunk_overlap), chunk_size // 2))
    eff_strategy = (strategy or "smart_markdown").strip().lower()
    if eff_strategy not in SUPPORTED_CHUNK_STRATEGIES:
        eff_strategy = "smart_markdown"
    meta_base = dict(base_metadata or {})

    pieces: list[tuple[str, dict[str, Any]]] = []
    if eff_strategy == "paragraph":
        pieces = _split_paragraphs(
            content,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            custom_separator=custom_separator,
            base_metadata=meta_base,
        )
    elif eff_strategy == "qa_pair":
        pieces = _split_qa_pairs(
            content,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            custom_separator=custom_separator,
            base_metadata=meta_base,
        )
    elif eff_strategy == "recursive":
        splitter = _build_recursive_splitter(chunk_size, chunk_overlap, custom_separator)
        for sc in splitter.split_text(content):
            if sc.strip():
                pieces.append((sc.strip(), dict(meta_base)))
    else:
        # smart_markdown
        splitter = _build_recursive_splitter(chunk_size, chunk_overlap, custom_separator)
        if is_markdown and re.search(r"^#{1,3}\s+", content, re.MULTILINE):
            md_splitter = MarkdownHeaderTextSplitter(
                headers_to_split_on=[("#", "h1"), ("##", "h2"), ("###", "h3")],
                strip_headers=False,
            )
            for doc in md_splitter.split_text(content):
                sub_chunks = splitter.split_text(doc.page_content)
                for sc in sub_chunks:
                    if sc.strip():
                        pieces.append((sc.strip(), {**meta_base, **(doc.metadata or {})}))
        else:
            for sc in splitter.split_text(content):
                if sc.strip():
                    pieces.append((sc.strip(), dict(meta_base)))

    out: list[TextChunk] = []
    for idx, (text, meta) in enumerate(pieces):
        out.append(
            TextChunk(
                index=idx,
                content=text,
                search_tokens=tokenize_for_search(text),
                token_count=estimate_tokens(text),
                metadata={**meta, "chunk_index": idx},
            )
        )
    return out


def preview_chunks(
    content: str,
    *,
    strategy: str = "smart_markdown",
    chunk_size: int = 1000,
    chunk_overlap: int = 200,
    custom_separator: str = "",
    is_markdown: bool = True,
    max_preview_chunks: int = 50,
) -> dict[str, Any]:
    eff_strategy = (strategy or "smart_markdown").strip().lower()
    if eff_strategy not in SUPPORTED_CHUNK_STRATEGIES:
        eff_strategy = "smart_markdown"
    size_val = max(100, min(8000, int(chunk_size)))
    overlap_val = max(0, min(int(chunk_overlap), size_val // 2))

    chunks = chunk_text(
        content,
        chunk_size=size_val,
        chunk_overlap=overlap_val,
        is_markdown=is_markdown,
        strategy=eff_strategy,
        custom_separator=custom_separator,
    )
    token_counts = [c.token_count for c in chunks]
    total_tokens = sum(token_counts)
    preview_items = [
        {
            "index": c.index,
            "content": c.content,
            "token_count": c.token_count,
            "char_count": len(c.content),
            "metadata": c.metadata,
        }
        for c in chunks[:max_preview_chunks]
    ]
    return {
        "strategy": eff_strategy,
        "chunk_size": size_val,
        "chunk_overlap": overlap_val,
        "total_chunks": len(chunks),
        "total_tokens": total_tokens,
        "avg_tokens": round(total_tokens / len(chunks), 1) if chunks else 0.0,
        "min_tokens": min(token_counts) if token_counts else 0,
        "max_tokens": max(token_counts) if token_counts else 0,
        "truncated": len(chunks) > max_preview_chunks,
        "chunks": preview_items,
    }
