from __future__ import annotations

import hashlib
import math
import re
import sys
from pathlib import Path

import pytest
from llama_index.core.base.embeddings.base import BaseEmbedding

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.grading.config import GradingConfig  # noqa: E402
from src.grading.schemas import CriterionScore, GradingResult, Rubric  # noqa: E402
from src.rag.config import RagConfig  # noqa: E402

MOCK_DIR = ROOT / "data" / "mock"

MD_TEXT = """# Nhập môn học máy

Ghi chú mẫu.

## Học có giám sát

Học có giám sát dùng dữ liệu có nhãn. Mô hình học ánh xạ từ đặc trưng x sang nhãn y.
Ví dụ: phân loại email spam.

## Học không giám sát

Học không giám sát dùng dữ liệu không nhãn để phân cụm, ví dụ K-means.

# Đánh giá mô hình

## Overfitting

Overfitting là khi sai số train thấp nhưng sai số test cao. Giảm bằng regularization và early stopping.
"""


class HashEmbedding(BaseEmbedding):
    """Deterministic bag-of-words embedding so tests never load bge-m3."""

    model_name: str = "test-hash-embedding"
    dim: int = 512

    def _vec(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        for token in re.findall(r"\w+", text.lower()):
            vec[int(hashlib.md5(token.encode()).hexdigest(), 16) % self.dim] += 1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def _get_query_embedding(self, query: str) -> list[float]:
        return self._vec(query)

    def _get_text_embedding(self, text: str) -> list[float]:
        return self._vec(text)

    async def _aget_query_embedding(self, query: str) -> list[float]:
        return self._vec(query)


_CHUNK_ID = re.compile(r"\[([0-9a-f]{16}:\d{4})\]")
_CRITERION = re.compile(r"^- \[(\w+)\] \(([\d.]+) điểm\)", re.MULTILINE)


class FakeLLM:
    """Stands in for GoogleGenAI.structured_predict. Records every call; never touches the network.

    Default answers: a 2-criterion rubric citing the first context chunk, and a grade
    giving each criterion half its points. Pass `responder(output_cls, prompt_args)`
    to return something else.
    """

    def __init__(self, responder=None):
        self.responder = responder
        self.calls: list[tuple[str, dict, dict]] = []

    def structured_predict(self, output_cls, prompt, llm_kwargs=None, **prompt_args):
        self.calls.append((output_cls.__name__, prompt_args, llm_kwargs or {}))
        if self.responder:
            return self.responder(output_cls, prompt_args)
        return default_response(output_cls, prompt_args)

    def count(self, name: str) -> int:
        return sum(1 for n, _, _ in self.calls if n == name)


def default_response(output_cls, args):
    chunks = _CHUNK_ID.findall(args.get("context", ""))
    evidence = chunks[:1]
    if output_cls is Rubric:
        half = float(args["max_score"]) / 2
        return Rubric.model_validate(
            {
                "criteria": [
                    {"id": "C1", "description": "Nêu đúng định nghĩa", "points": half, "evidence": evidence},
                    {"id": "C2", "description": "Cho ví dụ đúng", "points": half, "evidence": []},
                ],
                "notes": "",
            }
        )
    if output_cls is GradingResult:
        found = _CRITERION.findall(args["rubric"])
        if not found:
            # No-rubric baseline: format_rubric(None) has no "[C1] (n điểm)" lines.
            half = float(args["max_score"]) / 2
            return GradingResult(
                criteria=[CriterionScore(criterion_id="C1", score=half, comment="Đạt một nửa.", evidence=evidence)],
                total_score=half,
                feedback="Bài làm đạt một phần.",
            )
        criteria = [
            CriterionScore(criterion_id=cid, score=float(pts) / 2, comment="Đạt một nửa.", evidence=evidence)
            for cid, pts in found
        ]
        return GradingResult(
            criteria=criteria, total_score=sum(c.score for c in criteria), feedback="Bài làm đạt một phần."
        )
    raise AssertionError(f"unexpected schema {output_cls}")


@pytest.fixture(autouse=True)
def no_real_gemini(monkeypatch):
    """Any attempt to reach Gemini from a test fails loudly instead of spending quota."""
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
