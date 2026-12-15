import pytest

from src.rag.chunking import chunk_pages
from src.rag.parsers import ParsedPage


def test_heading_mode_one_chunk_per_section(md_file):
    pages = [ParsedPage(md_file.read_text(encoding="utf-8"))]
    nodes = chunk_pages(pages, "heading", chunk_size=256, chunk_overlap=32)
    sections = [n.metadata["section"] for n in nodes]
    assert sections == [
        "Nhập môn học máy",
        "Nhập môn học máy > Học có giám sát",
        "Nhập môn học máy > Học không giám sát",
        # "# Đánh giá mô hình" has no body of its own, so it is dropped.
        "Đánh giá mô hình > Overfitting",
    ]
    assert all("page" not in n.metadata for n in nodes)


def test_window_mode_ignores_structure(md_file):
    pages = [ParsedPage(md_file.read_text(encoding="utf-8"))]
    heading = chunk_pages(pages, "heading", chunk_size=256, chunk_overlap=32)
    window = chunk_pages(pages, "window", chunk_size=256, chunk_overlap=32)
    assert len(window) < len(heading)
    assert window[0].metadata["section"] == "Nhập môn học máy"


def test_window_mode_splits_long_text_with_overlap():
    sentences = [f"Câu số {i} nói về gradient descent và hàm mất mát." for i in range(200)]
    nodes = chunk_pages([ParsedPage(" ".join(sentences))], "window", chunk_size=64, chunk_overlap=16)
    assert len(nodes) > 5
    # Consecutive windows share text because of the overlap.
    assert nodes[1].text.split()[0] in nodes[0].text


def test_long_section_is_split_but_keeps_section():
    body = " ".join(f"Overfitting câu {i} về regularization." for i in range(150))
    text = f"# Đánh giá\n\n## Overfitting\n\n{body}\n\n## KNN\n\nKNN dùng K láng giềng."
    nodes = chunk_pages([ParsedPage(text)], "heading", chunk_size=64, chunk_overlap=8)
    over = [n for n in nodes if n.metadata["section"] == "Đánh giá > Overfitting"]
    assert len(over) > 2
    assert nodes[-1].metadata["section"] == "Đánh giá > KNN"


def test_section_carries_across_pages():
    pages = [
        ParsedPage("# Chương 1\n\n## Hồi quy\n\nPhần đầu của mục hồi quy.", page=1),
        ParsedPage("Phần tiếp theo của mục hồi quy ở trang sau.", page=2),
    ]
    for mode in ("heading", "window"):
        nodes = chunk_pages(pages, mode, chunk_size=256, chunk_overlap=32)
        assert nodes[-1].metadata == {"section": "Chương 1 > Hồi quy", "page": 2}


def test_headings_inside_code_fence_are_ignored():
    text = "# Code\n\n```python\n# not a heading\nx = 1\n```\n\nSau đoạn code."
    nodes = chunk_pages([ParsedPage(text)], "window", chunk_size=256, chunk_overlap=32)
    assert {n.metadata["section"] for n in nodes} == {"Code"}


def test_unknown_mode():
    with pytest.raises(ValueError):
        chunk_pages([ParsedPage("x")], "semantic", chunk_size=256, chunk_overlap=32)
