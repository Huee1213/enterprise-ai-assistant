"""Markdown header-aware chunking and jieba bilingual full-text tokenization."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any

import jieba
from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter

jieba.setLogLevel(logging.WARNING)

_SPLIT_TOKEN_RE = re.compile(r"[\w\u4e00-\u9fff]+")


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


def chunk_text(
    content: str,
    *,
    chunk_size: int = 1000,
    chunk_overlap: int = 200,
    is_markdown: bool = False,
    base_metadata: dict[str, Any] | None = None,
) -> list[TextChunk]:
    if not content or not content.strip():
        return []

    chunk_size = max(100, int(chunk_size))
    chunk_overlap = max(0, min(int(chunk_overlap), chunk_size // 2))

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=["\n\n", "\n", "。", "！", "？", ".", " ", ""],
    )

    pieces: list[tuple[str, dict[str, Any]]] = []
    if is_markdown and re.search(r"^#{1,3}\s+", content, re.MULTILINE):
        md_splitter = MarkdownHeaderTextSplitter(
            headers_to_split_on=[("#", "h1"), ("##", "h2"), ("###", "h3")],
            strip_headers=False,
        )
        for doc in md_splitter.split_text(content):
            sub_chunks = splitter.split_text(doc.page_content)
            for sc in sub_chunks:
                if sc.strip():
                    pieces.append((sc.strip(), {**(base_metadata or {}), **(doc.metadata or {})}))
    else:
        for sc in splitter.split_text(content):
            if sc.strip():
                pieces.append((sc.strip(), dict(base_metadata or {})))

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
