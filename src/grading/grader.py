"""Per-question grader: one structured DeepSeek call, then the validator."""

from __future__ import annotations

from collections.abc import Sequence

from src.grading.llm import StructuredLLM
from src.grading.prompts import GRADER_PROMPT, GRADER_SYSTEM, format_context, format_rubric, sanitize_answer
from src.grading.schemas import Criterion, CriterionScore, GradingResult, Rubric
from src.grading.validator import ValidatedGrade, validate_grade
from src.pipeline.exam_parser import QuestionAnswer

EMPTY_FEEDBACK = "Không có bài làm cho câu này."


class Grader:
    def __init__(self, llm: StructuredLLM) -> None:
        self.llm = llm

    def grade(self, qa: QuestionAnswer, rubric: Rubric | None, hits: Sequence[dict]) -> ValidatedGrade:
        """`rubric=None` grades against a single full-score criterion (used by the no-rubric baseline)."""
        effective = rubric or Rubric(
            criteria=[Criterion(id="C1", description="Trả lời đúng và đủ ý", points=qa.max_score, evidence=[])],
            notes="",
        )
        if not qa.answer.strip():
            return _blank(effective, qa.max_score)

        result = self.llm.predict(
            GradingResult,
            GRADER_PROMPT,
            system=GRADER_SYSTEM,
            question=qa.question,
            max_score=f"{qa.max_score:g}",
            rubric=format_rubric(rubric),
            context=format_context(hits),
            answer=sanitize_answer(qa.answer),
        )
        return validate_grade(result, effective, qa.max_score, [h["chunk_id"] for h in hits])


def _blank(rubric: Rubric, max_score: float) -> ValidatedGrade:
    """An empty answer scores 0 without spending an API call."""
    return ValidatedGrade(
        criteria=[CriterionScore(criterion_id=c.id, score=0.0, comment=EMPTY_FEEDBACK, evidence=[]) for c in rubric.criteria],
        total_score=0.0,
        max_score=max_score,
        feedback=EMPTY_FEEDBACK,
    )
