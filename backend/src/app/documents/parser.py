"""Multi-format document parser (PDF via pymupdf4llm, DOCX, XLSX, CSV, HTML, MD, TXT)."""

from __future__ import annotations

import csv
import html
import re
from pathlib import Path

SUPPORTED_EXTENSIONS = {".txt", ".md", ".pdf", ".docx", ".csv", ".xlsx", ".html"}


def parse_file(file_path: str | Path) -> str:
    path = Path(file_path)
    ext = path.suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"不支持的文件格式: {ext}")

    if ext in {".txt", ".md"}:
        return path.read_text(encoding="utf-8", errors="replace")
    if ext == ".pdf":
        return _parse_pdf(path)
    if ext == ".docx":
        return _parse_docx(path)
    if ext == ".csv":
        return _parse_csv(path)
    if ext == ".xlsx":
        return _parse_xlsx(path)
    if ext == ".html":
        return _parse_html(path)
    return ""


def _parse_pdf(path: Path) -> str:
    try:
        import pymupdf4llm

        md_text = pymupdf4llm.to_markdown(str(path))
        if md_text and md_text.strip():
            return md_text
    except Exception:
        pass

    import pymupdf

    with pymupdf.open(str(path)) as doc:
        pages = [page.get_text("text") for page in doc]
    return "\n\n".join(p for p in pages if p.strip())


def _parse_docx(path: Path) -> str:
    from docx import Document as DocxDocument

    doc = DocxDocument(str(path))
    parts: list[str] = []

    for p in doc.paragraphs:
        t = p.text.strip()
        if t:
            parts.append(t)

    for table in doc.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                parts.append(" | ".join(cells))

    for section in doc.sections:
        for hdr in (section.header, section.first_page_header):
            if hdr:
                for p in hdr.paragraphs:
                    if p.text.strip():
                        parts.append(p.text.strip())
        for ftr in (section.footer, section.first_page_footer):
            if ftr:
                for p in ftr.paragraphs:
                    if p.text.strip():
                        parts.append(p.text.strip())

    return "\n\n".join(parts)


def _parse_csv(path: Path) -> str:
    rows: list[str] = []
    with path.open("r", encoding="utf-8-sig", errors="replace") as f:
        for row in csv.reader(f):
            if any(cell.strip() for cell in row):
                rows.append(" | ".join(cell.strip() for cell in row))
    return "\n".join(rows)


def _parse_xlsx(path: Path) -> str:
    import openpyxl

    wb = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
    parts: list[str] = []
    try:
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            parts.append(f"## 工作表: {sheet_name}")
            for row in ws.iter_rows(values_only=True):
                cells = [str(c).strip() for c in row if c is not None and str(c).strip()]
                if cells:
                    parts.append(" | ".join(cells))
    finally:
        wb.close()
    return "\n".join(parts)


def _parse_html(path: Path) -> str:
    raw = path.read_text(encoding="utf-8", errors="replace")
    cleaned = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", raw)
    cleaned = re.sub(r"(?s)<[^>]+>", "\n", cleaned)
    cleaned = html.unescape(cleaned)
    lines = [line.strip() for line in cleaned.splitlines() if line.strip()]
    return "\n".join(lines)
