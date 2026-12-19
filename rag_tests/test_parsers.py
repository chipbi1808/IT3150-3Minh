import pytest

from src.rag.parsers import (
    EmptyDocumentError,
    UnsupportedFileError,
    is_supported,
    parse_document,
    parse_to_markdown,
)


def test_markdown_is_read_verbatim(md_file):
    pages = parse_document(md_file)
    assert len(pages) == 1
    assert pages[0].page is None
    assert pages[0].text.startswith("# Nhập môn học máy")


def test_docx_keeps_headings(docx_file):
    markdown = parse_to_markdown(docx_file)
    assert "# Hồi quy tuyến tính" in markdown
    assert "## Gradient descent" in markdown
    assert "MSE" in markdown


def test_pptx_splits_by_slide(pptx_file):
    pages = parse_document(pptx_file)
    assert [p.page for p in pages] == [1, 2]
    assert "KNN" in pages[0].text
    assert "PCA" in pages[1].text
    assert "Slide number" not in pages[0].text


def test_pdf_has_page_numbers_and_headings(pdf_file):
    pages = parse_document(pdf_file)
    assert [p.page for p in pages] == [1, 2]
    assert pages[0].text.lstrip().startswith("#")
    assert "Random Forests" in pages[1].text


def test_unsupported_extension(tmp_path):
    path = tmp_path / "image.png"
    path.write_bytes(b"\x89PNG")
    assert not is_supported(path)
    with pytest.raises(UnsupportedFileError):
        parse_document(path)


def test_empty_file(tmp_path):
    path = tmp_path / "empty.md"
    path.write_text("   \n", encoding="utf-8")
    with pytest.raises(EmptyDocumentError):
        parse_document(path)


def test_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        parse_document(tmp_path / "nope.pdf")
