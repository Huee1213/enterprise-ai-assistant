"""Multi-format document parser (PDF via pymupdf4llm, DOCX, XLSX, PPTX, CSV/TSV, HTML, MD, JSON/YAML, source text)."""

from __future__ import annotations

import csv
import html
import re
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

TEXT_EXTENSIONS = {
    ".txt",
    ".md",
    ".markdown",
    ".json",
    ".yaml",
    ".yml",
    ".xml",
    ".log",
    ".ini",
    ".conf",
    ".toml",
    ".sql",
    ".py",
    ".js",
    ".ts",
    ".tsx",
    ".jsx",
    ".vue",
    ".css",
    ".scss",
    ".java",
    ".go",
    ".rs",
    ".c",
    ".cpp",
    ".h",
    ".sh",
}
HTML_EXTENSIONS = {".html", ".htm"}
CSV_EXTENSIONS = {".csv", ".tsv"}
OFFICE_EXTENSIONS = {".pdf", ".docx", ".xlsx", ".pptx"}
SUPPORTED_EXTENSIONS = TEXT_EXTENSIONS | HTML_EXTENSIONS | CSV_EXTENSIONS | OFFICE_EXTENSIONS

_SLIDE_XML_RE = re.compile(r"^ppt/slides/slide(\d+)\.xml$")
_DRAWINGML_P = "{http://schemas.openxmlformats.org/drawingml/2006/main}p"
_DRAWINGML_T = "{http://schemas.openxmlformats.org/drawingml/2006/main}t"
_MAX_SLIDE_XML_BYTES = 20 * 1024 * 1024


def parse_file(file_path: str | Path) -> str:
    path = Path(file_path)
    ext = path.suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise ValueError(f"不支持的文件格式: {ext}")

    if ext in TEXT_EXTENSIONS:
        return path.read_text(encoding="utf-8", errors="replace")
    if ext == ".pdf":
        return _parse_pdf(path)
    if ext == ".docx":
        return _parse_docx(path)
    if ext == ".pptx":
        return _parse_pptx(path)
    if ext in CSV_EXTENSIONS:
        return _parse_csv(path, delimiter="\t" if ext == ".tsv" else ",")
    if ext == ".xlsx":
        return _parse_xlsx(path)
    if ext in HTML_EXTENSIONS:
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


def _parse_pptx(path: Path) -> str:
    parts: list[str] = []
    with zipfile.ZipFile(str(path), "r") as zf:
        slide_entries: list[tuple[int, zipfile.ZipInfo]] = []
        for info in zf.infolist():
            match = _SLIDE_XML_RE.match(info.filename)
            if match:
                slide_entries.append((int(match.group(1)), info))
        slide_entries.sort(key=lambda item: item[0])

        for slide_num, info in slide_entries:
            if info.file_size > _MAX_SLIDE_XML_BYTES:
                continue
            xml_bytes = zf.read(info)
            try:
                root = ET.fromstring(xml_bytes)
            except ET.ParseError:
                continue
            lines: list[str] = []
            for para in root.iter(_DRAWINGML_P):
                text = "".join(node.text or "" for node in para.iter(_DRAWINGML_T)).strip()
                if text:
                    lines.append(text)
            if lines:
                parts.append(f"## 幻灯片 {slide_num}\n" + "\n".join(lines))
    return "\n\n".join(parts)


def _parse_csv(path: Path, delimiter: str = ",") -> str:
    rows: list[str] = []
    with path.open("r", encoding="utf-8-sig", errors="replace") as f:
        for row in csv.reader(f, delimiter=delimiter):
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
