from __future__ import annotations

import hashlib
import math
import re
import sys
from pathlib import Path

from llama_index.core.base.embeddings.base import BaseEmbedding

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.grading.config import GradingConfig
from src.grading.schemas import CriterionScore, GradingResult, Rubric
from src.rag.config import RagConfig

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
_CRITERION = re.compile(r"^- \[([\w.-]+)\] \(([\d.]+) điểm\)", re.MULTILINE)


class FakeLLM:
    """Stands in for the structured provider client. Records calls; never touches the network.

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
        answer_quote = args.get("answer", "").strip()[:160]
        answer_quotes = [answer_quote] if answer_quote else []
        found = _CRITERION.findall(args["rubric"])
        if not found:
            # No-rubric baseline: format_rubric(None) has no "[C1] (n điểm)" lines.
            half = float(args["max_score"]) / 2
            return GradingResult(
                criteria=[CriterionScore(criterion_id="C1", score=half, comment="Đạt một nửa.", evidence=evidence, answer_quotes=answer_quotes)],
                total_score=half,
                feedback="Bài làm đạt một phần.",
            )
        criteria = [
            CriterionScore(criterion_id=cid, score=float(pts) / 2, comment="Đạt một nửa.", evidence=evidence, answer_quotes=answer_quotes)
            for cid, pts in found
        ]
        return GradingResult(
            criteria=criteria, total_score=sum(c.score for c in criteria), feedback="Bài làm đạt một phần."
        )
    raise AssertionError(f"unexpected schema {output_cls}")
