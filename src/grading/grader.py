"""Per-question grader: one structured DeepSeek call, then the validator."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from src.grading.llm import StructuredLLM
from src.grading.prompts import GRADER_PROMPT, GRADER_SYSTEM, RUBRIC_ONLY_SYSTEM, format_context, format_rubric, sanitize_answer
from src.grading.schemas import Criterion, CriterionScore, GradingResult, Rubric
from src.grading.validator import ValidatedGrade, validate_grade
from src.pipeline.exam_parser import QuestionAnswer

EMPTY_FEEDBACK = "Không có bài làm cho câu này."


@dataclass(frozen=True)
class GradeExecution:
    grade: ValidatedGrade
    raw_response: dict | None


class Grader:
    def __init__(self, llm: StructuredLLM) -> None:
        self.llm = llm

    def grade(self, qa: QuestionAnswer, rubric: Rubric | None, hits: Sequence[dict]) -> ValidatedGrade:
        return self.grade_with_response(qa, rubric, hits).grade

    def grade_with_response(
        self,
        qa: QuestionAnswer,
        rubric: Rubric | None,
        hits: Sequence[dict],
        *,
        retry_unknown: bool = False,
        require_evidence: bool = True,
    ) -> GradeExecution:
        """`rubric=None` grades against a single full-score criterion (used by the no-rubric baseline)."""
        effective = rubric or Rubric(
            criteria=[Criterion(id="C1", description="Trả lời đúng và đủ ý", points=qa.max_score, evidence=[])],
            notes="",
        )
        if not qa.answer.strip():
            return GradeExecution(_blank(effective, qa.max_score), None)

        result = self.llm.predict(
            GradingResult,
            GRADER_PROMPT,
            system=GRADER_SYSTEM if require_evidence else RUBRIC_ONLY_SYSTEM,
            question=qa.question,
            max_score=f"{qa.max_score:g}",
            rubric=format_rubric(rubric),
            context=format_context(hits),
            answer=sanitize_answer(qa.answer),
            retry_unknown=retry_unknown,
        )
        grade = validate_grade(
            result,
            effective,
            qa.max_score,
            [h["chunk_id"] for h in hits],
            answer_text=qa.answer,
            require_evidence=require_evidence,
        )
        return GradeExecution(grade, result.model_dump(mode="json"))


def _blank(rubric: Rubric, max_score: float) -> ValidatedGrade:
    """An empty answer scores 0 without spending an API call."""
    return ValidatedGrade(
        criteria=[CriterionScore(criterion_id=c.id, score=0.0, comment=EMPTY_FEEDBACK, evidence=[]) for c in rubric.criteria],
        total_score=0.0,
        max_score=max_score,
        feedback=EMPTY_FEEDBACK,
    )
