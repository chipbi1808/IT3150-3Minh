"""Bounded, sandboxed document text extraction for exam/answer import (U20)."""

from io import BytesIO
from pathlib import Path
import time
import zipfile

import defusedxml.ElementTree as ET
import docx
import pymupdf

from .store import WebError, digest

MAX_PREP_SOURCE_BYTES = 30 * 1024 * 1024
MAX_PDF_SOURCE_PAGES = 100
MAX_EXTRACTED_CHARS = 200_000
MAX_EXTRACTION_SECONDS = 60.0
MAX_DOCX_UNZIPPED_BYTES = 50 * 1024 * 1024
MAX_DOCX_ENTRIES = 1000

SUPPORTED_EXTENSIONS = {".txt", ".md", ".pdf", ".docx"}


def _check_timeout(started: float):
    if time.monotonic() - started > MAX_EXTRACTION_SECONDS:
        raise WebError("EXTRACTION_TIMEOUT", 422)


def _extract_txt_or_md(raw: bytes, ext: str) -> dict:
    try:
        text = raw.decode("utf-8", errors="strict")
    except UnicodeDecodeError:
        raise WebError("INVALID_TEXT_ENCODING", 422) from None
    if not text.strip():
        raise WebError("EXTRACTION_EMPTY_DOCUMENT", 422)
    if len(text) > MAX_EXTRACTED_CHARS:
        raise WebError("EXTRACTION_CHAR_LIMIT_EXCEEDED", 422)
    return {
        "mediaType": "text/markdown" if ext == ".md" else "text/plain",
        "pageCount": 1,
        "text": text,
        "segments": [{"page": 1, "section": "Toàn văn", "charStart": 0, "charEnd": len(text), "text": text}],
        "warnings": [],
    }


def _extract_pdf(raw: bytes, started: float) -> dict:
    if not raw.startswith(b"%PDF-"):
        raise WebError("EXTRACTION_CORRUPT_FILE", 422)
    try:
        doc = pymupdf.open(stream=raw, filetype="pdf")
    except Exception:
        raise WebError("EXTRACTION_CORRUPT_FILE", 422) from None
    try:
        if doc.is_encrypted:
            raise WebError("EXTRACTION_PASSWORD_REQUIRED", 422)
        page_count = doc.page_count
        if page_count == 0:
            raise WebError("EXTRACTION_EMPTY_DOCUMENT", 422)
        if page_count > MAX_PDF_SOURCE_PAGES:
            raise WebError("EXTRACTION_PAGE_LIMIT_EXCEEDED", 422)

        parts = []
        segments = []
        warnings = []
        image_only_pages = []
        cursor = 0
        for index in range(page_count):
            _check_timeout(started)
            page = doc.load_page(index)
            page_text = (page.get_text("text") or "").strip()
            if not page_text and page.get_images(full=False):
                image_only_pages.append(index + 1)
            if page_text:
                if parts:
                    parts.append("\n")
                    cursor += 1
                start = cursor
                parts.append(page_text)
                cursor += len(page_text)
                segments.append(
                    {
                        "page": index + 1,
                        "section": f"Trang {index + 1}",
                        "charStart": start,
                        "charEnd": cursor,
                        "text": page_text,
                    }
                )
                if cursor > MAX_EXTRACTED_CHARS:
                    raise WebError("EXTRACTION_CHAR_LIMIT_EXCEEDED", 422)

        full_text = "".join(parts)
        if not full_text.strip():
            raise WebError("EXTRACTION_NO_TEXT_SCAN_SUSPECTED", 422)
        if image_only_pages:
            warnings.append(
                {
                    "code": "EXTRACTION_PARTIAL_IMAGE_PAGES",
                    "pages": image_only_pages,
                    "detail": f"Các trang {', '.join(map(str, image_only_pages))} chỉ chứa ảnh/scan và không có lớp text; hãy kiểm tra bổ sung nội dung.",
                }
            )
        return {
            "mediaType": "application/pdf",
            "pageCount": page_count,
            "text": full_text,
            "segments": segments,
            "warnings": warnings,
        }
    finally:
        doc.close()


def _extract_docx(raw: bytes, started: float) -> dict:
    try:
        zf = zipfile.ZipFile(BytesIO(raw), "r")
    except zipfile.BadZipFile:
        raise WebError("EXTRACTION_CORRUPT_FILE", 422) from None

    warnings = []
    with zf:
        infos = zf.infolist()
        if len(infos) > MAX_DOCX_ENTRIES:
            raise WebError("EXTRACTION_ZIP_LIMIT_EXCEEDED", 422)
        total_uncompressed = sum(max(0, info.file_size) for info in infos)
        if total_uncompressed > MAX_DOCX_UNZIPPED_BYTES:
            raise WebError("EXTRACTION_ZIP_LIMIT_EXCEEDED", 422)

        has_media = False
        has_math = False
        for info in infos:
            _check_timeout(started)
            name = info.filename.lower()
            if "vbaproject.bin" in name:
                raise WebError("EXTRACTION_MACRO_BLOCKED", 422)
            if name.startswith("word/media/"):
                has_media = True
            if name.endswith(".rels"):
                rel_bytes = zf.read(info)
                try:
                    root = ET.fromstring(rel_bytes)
                except ET.ParseError:
                    raise WebError("EXTRACTION_CORRUPT_FILE", 422) from None
                for elem in root.iter():
                    if elem.attrib.get("TargetMode", "").lower() == "external":
                        raise WebError("EXTRACTION_EXTERNAL_REF_BLOCKED", 422)
            if name == "word/document.xml":
                doc_bytes = zf.read(info)
                if b"<!DOCTYPE" in doc_bytes or b"<!ENTITY" in doc_bytes:
                    raise WebError("EXTRACTION_UNSAFE_XML", 422)
                try:
                    doc_root = ET.fromstring(doc_bytes)
                except ET.ParseError:
                    raise WebError("EXTRACTION_CORRUPT_FILE", 422) from None
                for elem in doc_root.iter():
                    if elem.tag.endswith("}oMath") or elem.tag.endswith("}oMathPara"):
                        has_math = True

    try:
        document = docx.Document(BytesIO(raw))
    except Exception:
        raise WebError("EXTRACTION_CORRUPT_FILE", 422) from None

    parts = []
    segments = []
    cursor = 0
    for idx, para in enumerate(document.paragraphs, 1):
        _check_timeout(started)
        line = para.text.strip()
        if not line:
            continue
        if parts:
            parts.append("\n")
            cursor += 1
        start = cursor
        parts.append(line)
        cursor += len(line)
        segments.append({"page": 1, "section": f"Đoạn {idx}", "charStart": start, "charEnd": cursor, "text": line})
        if cursor > MAX_EXTRACTED_CHARS:
            raise WebError("EXTRACTION_CHAR_LIMIT_EXCEEDED", 422)

    if document.tables:
        warnings.append(
            {
                "code": "EXTRACTION_TABLE_FLATTENED",
                "detail": f"Tài liệu có {len(document.tables)} bảng đã được chuyển thành văn bản phân tách bằng '|'; hãy kiểm tra lại cấu trúc.",
            }
        )
        for t_idx, table in enumerate(document.tables, 1):
            _check_timeout(started)
            for row in table.rows:
                cells = [cell.text.strip().replace("\n", " ") for cell in row.cells]
                line = " | ".join(cells).strip()
                if not line:
                    continue
                if parts:
                    parts.append("\n")
                    cursor += 1
                start = cursor
                parts.append(line)
                cursor += len(line)
                segments.append({"page": 1, "section": f"Bảng {t_idx}", "charStart": start, "charEnd": cursor, "text": line})
                if cursor > MAX_EXTRACTED_CHARS:
                    raise WebError("EXTRACTION_CHAR_LIMIT_EXCEEDED", 422)

    if has_math or has_media:
        warnings.append(
            {
                "code": "EXTRACTION_FORMULA_OR_IMAGE_LOSS",
                "detail": "Tài liệu Word chứa công thức toán (OMML) hoặc hình ảnh nhúng có thể không trích xuất đủ; hãy đối chiếu và bổ sung bằng LaTeX nếu cần.",
            }
        )

    full_text = "".join(parts)
    if not full_text.strip():
        raise WebError("EXTRACTION_EMPTY_DOCUMENT", 422)
    return {
        "mediaType": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "pageCount": 1,
        "text": full_text,
        "segments": segments,
        "warnings": warnings,
    }


def extract_exam_source(filename: str, raw: bytes) -> dict:
    started = time.monotonic()
    clean_name = "".join(c for c in Path(filename or "").name if ord(c) >= 32 and ord(c) != 127).strip()[:180]
    ext = Path(clean_name).suffix.lower()
    if not clean_name or ext not in SUPPORTED_EXTENSIONS:
        raise WebError("UNSUPPORTED_PREPARATION_FILE", 415)
    if not raw or len(raw) > MAX_PREP_SOURCE_BYTES:
        raise WebError("INVALID_MATERIAL", 413 if len(raw) > MAX_PREP_SOURCE_BYTES else 422)

    if ext in {".txt", ".md"}:
        result = _extract_txt_or_md(raw, ext)
    elif ext == ".pdf":
        result = _extract_pdf(raw, started)
    else:
        result = _extract_docx(raw, started)

    return {
        **result,
        "filename": clean_name,
        "size": len(raw),
        "sha256": digest(raw),
    }
