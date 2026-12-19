"""Convert uploaded files to Markdown, picking a parser by file extension.

PDF goes through pymupdf4llm (keeps headings, one chunk per page).
DOCX / PPTX / XLSX / HTML go through markitdown. MD / TXT are read as-is.
Scanned PDFs without a text layer are out of scope: OCR is disabled.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

PDF_EXTS = {".pdf"}
MARKITDOWN_EXTS = {".docx", ".pptx", ".xlsx", ".html", ".htm"}
TEXT_EXTS = {".md", ".markdown", ".txt"}
SUPPORTED_EXTS = PDF_EXTS | MARKITDOWN_EXTS | TEXT_EXTS

_SLIDE_MARKER = re.compile(r"^<!-- Slide number: (\d+) -->\s*$", re.MULTILINE)


class UnsupportedFileError(ValueError):
    pass


class EmptyDocumentError(ValueError):
    pass


@dataclass(frozen=True)
class ParsedPage:
    """Markdown for one page (PDF), one slide (PPTX) or the whole file (others)."""

    text: str
    page: int | None = None


def is_supported(path: str | Path) -> bool:
    return Path(path).suffix.lower() in SUPPORTED_EXTS


def parse_document(path: str | Path) -> list[ParsedPage]:
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"File not found: {path}")
    ext = path.suffix.lower()
    if ext in PDF_EXTS:
        pages = _parse_pdf(path)
    elif ext == ".pptx":
        pages = _split_slides(_markitdown(path))
    elif ext in MARKITDOWN_EXTS:
        pages = [ParsedPage(_markitdown(path))]
    elif ext in TEXT_EXTS:
        pages = [ParsedPage(path.read_text(encoding="utf-8"))]
    else:
        raise UnsupportedFileError(
            f"Unsupported file type {ext!r} for {path.name}. "
            f"Supported: {', '.join(sorted(SUPPORTED_EXTS))}"
        )

    pages = [ParsedPage(p.text.strip(), p.page) for p in pages if p.text.strip()]
    if not pages:
        raise EmptyDocumentError(f"No text extracted from {path.name} (scanned PDF?)")
    return pages


def parse_to_markdown(path: str | Path) -> str:
    return "\n\n".join(page.text for page in parse_document(path))


def _parse_pdf(path: Path) -> list[ParsedPage]:
    import pymupdf4llm

    chunks = pymupdf4llm.to_markdown(str(path), page_chunks=True, use_ocr=False, show_progress=False)
    return [
        ParsedPage(chunk["text"], int(chunk["metadata"].get("page_number", i + 1)))
        for i, chunk in enumerate(chunks)
    ]


def _markitdown(path: Path) -> str:
    from markitdown import MarkItDown

    return MarkItDown(enable_plugins=False).convert(str(path)).text_content or ""


def _split_slides(markdown: str) -> list[ParsedPage]:
    parts = _SLIDE_MARKER.split(markdown)
    # parts = [preamble, num1, body1, num2, body2, ...]
    pages = [ParsedPage(parts[0])] if parts[0].strip() else []
    pages += [ParsedPage(parts[i + 1], int(parts[i])) for i in range(1, len(parts) - 1, 2)]
    return pages
