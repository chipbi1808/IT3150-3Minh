from __future__ import annotations

from pathlib import Path

import pytest

from rag_tests.support import FakeLLM, GradingConfig, HashEmbedding, RagConfig


@pytest.fixture(autouse=True)
def no_real_gemini(monkeypatch):
    """Any attempt to reach Gemini from a RAG test fails before network/quota use."""
    from google.genai import models

    def blocked(*args, **kwargs):
        raise AssertionError("test tried to call the real Gemini API")

    monkeypatch.setattr(models.Models, "generate_content", blocked)
    monkeypatch.setattr(models.Models, "get", blocked)
    for name in ("GOOGLE_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def grading_config(tmp_path: Path) -> GradingConfig:
    return GradingConfig(
        model="fake-gemini",
        api_key=None,
        temperature=0.0,
        max_retries=2,
        min_interval=0.0,
        max_calls=50,
        offline=False,
        llm_cache_dir=tmp_path / "cache" / "llm",
        rubric_cache_dir=tmp_path / "cache" / "rubrics",
    )


@pytest.fixture
def fake_llm() -> FakeLLM:
    return FakeLLM()


@pytest.fixture
def llm(grading_config, fake_llm):
    from src.grading.llm import StructuredLLM

    return StructuredLLM(grading_config, llm=fake_llm)


@pytest.fixture
def config(tmp_path: Path) -> RagConfig:
    return RagConfig(
        embedding_model="test-hash-embedding",
        chroma_path=tmp_path / "chroma",
        knowledge_dir=tmp_path / "knowledge",
        chunking="heading",
        chunk_size=256,
        chunk_overlap=32,
        top_k=3,
    )


@pytest.fixture
def kb(config):
    from src.rag.knowledge_base import KnowledgeBase

    return KnowledgeBase(config=config, embed_model=HashEmbedding())


@pytest.fixture
def md_file(tmp_path: Path) -> Path:
    from rag_tests.support import MD_TEXT

    path = tmp_path / "notes.md"
    path.write_text(MD_TEXT, encoding="utf-8")
    return path


@pytest.fixture
def docx_file(tmp_path: Path) -> Path:
    docx = pytest.importorskip("docx")
    doc = docx.Document()
    doc.add_heading("Hồi quy tuyến tính", level=1)
    doc.add_paragraph("Hồi quy tuyến tính dự đoán giá trị liên tục. Hàm mất mát thường dùng là MSE.")
    doc.add_heading("Gradient descent", level=2)
    doc.add_paragraph("Tham số được cập nhật ngược hướng đạo hàm của hàm mất mát.")
    path = tmp_path / "regression.docx"
    doc.save(path)
    return path


@pytest.fixture
def pptx_file(tmp_path: Path) -> Path:
    pptx = pytest.importorskip("pptx")
    prs = pptx.Presentation()
    layout = prs.slide_layouts[1]
    for title, body in [
        ("KNN", "KNN phân loại theo nhãn đa số của K láng giềng gần nhất."),
        ("PCA", "PCA giảm chiều dữ liệu bằng các thành phần chính."),
    ]:
        slide = prs.slides.add_slide(layout)
        slide.shapes.title.text = title
        slide.placeholders[1].text = body
    path = tmp_path / "slides.pptx"
    prs.save(path)
    return path


@pytest.fixture
def pdf_file(tmp_path: Path) -> Path:
    pymupdf = pytest.importorskip("pymupdf")
    doc = pymupdf.open()
    for heading, body in [
        ("Decision Trees", "A decision tree splits data by feature thresholds to reduce impurity."),
        ("Random Forests", "A random forest averages many trees trained on bootstrap samples."),
    ]:
        page = doc.new_page(width=595, height=842)
        page.insert_text((60, 80), heading, fontsize=22, fontname="hebo")
        page.insert_textbox(pymupdf.Rect(60, 110, 535, 400), (body + " ") * 3, fontsize=11, fontname="helv")
    path = tmp_path / "trees.pdf"
    doc.save(path)
    doc.close()
    return path
