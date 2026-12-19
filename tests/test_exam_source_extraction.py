"""Bounded extraction for TXT/MD/PDF/DOCX with scan, math, zip-bomb & external-ref guards (U20)."""
from io import BytesIO
import zipfile

import docx
import pymupdf
import pytest

from src.web_api.exam_source_extraction import extract_exam_source
from src.web_api.store import WebError


def _make_text_pdf(pages: list[str]) -> bytes:
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        page.insert_htmlbox((72, 72, 520, 720), f"<p>{text}</p>")
    return doc.tobytes()


def _make_scan_pdf() -> bytes:
    doc = pymupdf.open()
    doc.new_page()
    return doc.tobytes()


def _make_docx(paragraphs: list[str], *, table_rows: list[list[str]] | None = None) -> bytes:
    d = docx.Document()
    for p in paragraphs:
        d.add_paragraph(p)
    if table_rows:
        tbl = d.add_table(rows=len(table_rows), cols=len(table_rows[0]))
        for r_idx, row in enumerate(table_rows):
            for c_idx, val in enumerate(row):
                tbl.cell(r_idx, c_idx).text = val
    buf = BytesIO()
    d.save(buf)
    return buf.getvalue()


def test_extracts_utf8_text_pdf_pages_and_docx_tables():
    pdf_bytes = _make_text_pdf(["Cau 1 (5 diem): Giai x^2 = 4", "Cau 2 (5 diem): Tinh tich phan"])
    pdf_res = extract_exam_source("de.pdf", pdf_bytes)
    assert pdf_res["mediaType"] == "application/pdf"
    assert pdf_res["pageCount"] == 2
    assert "Cau 1" in pdf_res["text"] and "Cau 2" in pdf_res["text"]
    assert len(pdf_res["segments"]) == 2
    assert pdf_res["warnings"] == []

    docx_bytes = _make_docx(["Câu 1 (4 điểm): Tìm x."], table_rows=[["Ý", "Điểm"], ["a", "2"]])
    docx_res = extract_exam_source("de.docx", docx_bytes)
    assert "Câu 1" in docx_res["text"]
    assert "Điểm" in docx_res["text"]
    assert any(w["code"] == "EXTRACTION_TABLE_FLATTENED" for w in docx_res["warnings"])


def test_scan_pdf_corrupt_and_docx_external_ref_or_math_are_rejected_or_warned():
    scan_bytes = _make_scan_pdf()
    with pytest.raises(WebError) as exc:
        extract_exam_source("scan.pdf", scan_bytes)
    assert exc.value.code == "EXTRACTION_NO_TEXT_SCAN_SUSPECTED"

    with pytest.raises(WebError) as corrupt_exc:
        extract_exam_source("bad.pdf", b"%PDF-corrupt-bytes")
    assert corrupt_exc.value.code == "EXTRACTION_CORRUPT_FILE"

    # DOCX with external relationship must be rejected
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"></Types>')
        zf.writestr("word/_rels/document.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" Target="https://evil.example/track" TargetMode="External"/></Relationships>')
        zf.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Hello</w:t></w:r></w:p></w:body></w:document>')
    with pytest.raises(WebError) as ext_exc:
        extract_exam_source("ext.docx", buf.getvalue())
    assert ext_exc.value.code == "EXTRACTION_EXTERNAL_REF_BLOCKED"

    # DOCX with OMML math emits explicit formula-loss warning
    from lxml import etree
    d = docx.Document()
    p = d.add_paragraph("Câu 1: ")
    omath = etree.fromstring('<m:oMath xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"><m:r><m:t>x^2</m:t></m:r></m:oMath>')
    p._element.append(omath)
    math_buf = BytesIO()
    d.save(math_buf)
    math_res = extract_exam_source("math.docx", math_buf.getvalue())
    assert any(w["code"] == "EXTRACTION_FORMULA_OR_IMAGE_LOSS" for w in math_res["warnings"])


def test_extraction_enforces_character_and_page_limits_without_silent_truncation():
    huge_txt = ("A" * 200_005).encode("utf-8")
    with pytest.raises(WebError) as exc:
        extract_exam_source("huge.txt", huge_txt)
    assert exc.value.code == "EXTRACTION_CHAR_LIMIT_EXCEEDED"
