"""Split exam.md into question/answer pairs.

Expected format (see data/mock/exam_01.md):

    # Bài làm
    - exam_id: exam_01
    - collection: ml101
    ## Câu 1
    **Đề bài:** ...
    **Điểm tối đa:** 4
    **Bài làm:**
    ...answer until the next "## " heading...

Labels are matched without diacritics, so "De bai" / "Diem toi da" / "Bai lam"
from OCR output work too.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

_QUESTION_HEAD = re.compile(r"^##\s+(.+?)\s*$", re.MULTILINE)
_META_LINE = re.compile(r"^\s*[-*]\s*([A-Za-z_][\w-]*)\s*:\s*(.*?)\s*$")
_LABEL = re.compile(r"^\s*\*\*\s*([^*:]+?)\s*:?\s*\*\*\s*:?\s*(.*)$")
_NUMBER = re.compile(r"(\d+)")
_SCORE = re.compile(r"(\d+(?:[.,]\d+)?)")

_QUESTION_LABELS = {"de bai", "cau hoi", "de"}
_SCORE_LABELS = {"diem toi da", "diem", "thang diem"}
_ANSWER_LABELS = {"bai lam", "tra loi", "cau tra loi"}


class ExamFormatError(ValueError):
    pass


@dataclass
class QuestionAnswer:
    id: str
    number: int | None
    question: str
    max_score: float
    answer: str

    @property
    def question_hash(self) -> str:
        """Identity of the question (text + max score), not of the student's answer."""
        blob = f"{' '.join(self.question.split())}\n{self.max_score:g}"
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


@dataclass
class Exam:
    path: Path
    meta: dict[str, str] = field(default_factory=dict)
    questions: list[QuestionAnswer] = field(default_factory=list)

    @property
    def exam_id(self) -> str:
        return self.meta.get("exam_id") or self.path.stem

    @property
    def max_score(self) -> float:
        return sum(q.max_score for q in self.questions)


def parse_exam(path: str | Path) -> Exam:
    path = Path(path)
    return parse_exam_text(path.read_text(encoding="utf-8"), path)


def parse_exam_text(text: str, path: str | Path = "exam.md") -> Exam:
    text = text.replace("\r\n", "\n")
    heads = list(_QUESTION_HEAD.finditer(text))
    if not heads:
        raise ExamFormatError(f"{path}: no '## Câu N' sections found")

    exam = Exam(path=Path(path), meta=_parse_meta(text[: heads[0].start()]))
    for i, head in enumerate(heads):
        end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
        exam.questions.append(_parse_question(head.group(1), text[head.end() : end], i + 1, path))

    ids = [q.id for q in exam.questions]
    if len(set(ids)) != len(ids):
        raise ExamFormatError(f"{path}: duplicate question headings {ids}")
    return exam


def _parse_meta(block: str) -> dict[str, str]:
    meta = {}
    for line in block.splitlines():
        m = _META_LINE.match(line)
        if m:
            meta[m.group(1).lower()] = m.group(2)
    return meta


def _parse_question(title: str, body: str, position: int, path) -> QuestionAnswer:
    fields: dict[str, list[str]] = {}
    current: str | None = None
    for line in body.split("\n"):
        m = _LABEL.match(line)
        kind = _label_kind(m.group(1)) if m else None
        if kind:
            current = kind
            fields.setdefault(kind, [])
            if m.group(2).strip():
                fields[kind].append(m.group(2))
        elif current:
            fields[current].append(line)

    get = lambda k: "\n".join(fields.get(k, [])).strip()  # noqa: E731
    question, answer, score_text = get("question"), get("answer"), get("score")
    if not question:
        raise ExamFormatError(f"{path}: '{title}' has no 'Đề bài:' line")
    if "answer" not in fields:
        raise ExamFormatError(f"{path}: '{title}' has no 'Bài làm:' line; use an explicit empty field for confirmed no-answer")
    score = _SCORE.search(score_text)
    if not score:
        raise ExamFormatError(f"{path}: '{title}' has no 'Điểm tối đa:' value")
    number = _NUMBER.search(title)
    return QuestionAnswer(
        id=f"cau_{number.group(1)}" if number else f"cau_{position}",
        number=int(number.group(1)) if number else None,
        question=question,
        max_score=float(score.group(1).replace(",", ".")),
        answer=answer,
    )


def _label_kind(label: str) -> str | None:
    key = _fold(label)
    if key in _QUESTION_LABELS:
        return "question"
    if key in _SCORE_LABELS:
        return "score"
    if key in _ANSWER_LABELS:
        return "answer"
    return None


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    return " ".join(text.split())
