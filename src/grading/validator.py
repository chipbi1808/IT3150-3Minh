"""Strict rubric, score-limit, total-score and evidence checks.

The validator recomputes totals and flags any correction, duplicate ID, rubric
defect or unsupported evidence for teacher review. It never repairs a rubric.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable
from decimal import Decimal, InvalidOperation

from pydantic import BaseModel, Field, FiniteFloat

from src.grading.schemas import CriterionScore, GradingResult, Rubric

EPS = 1e-6
STATUS_OK = "ok"
STATUS_REVIEW = "needs_review"


class ValidatedGrade(BaseModel):
    criteria: list[CriterionScore]
    total_score: FiniteFloat
    max_score: FiniteFloat
    feedback: str
    status: str = STATUS_OK
    issues: list[str] = Field(default_factory=list)


def check_rubric(rubric: Rubric, max_score: float, chunk_ids: Iterable[str]) -> tuple[Rubric, list[str]]:
    """Check rubric semantics without rewriting IDs, evidence or point allocations."""
    issues: list[str] = []
    known = set(chunk_ids)
    if not math.isfinite(max_score) or max_score <= 0:
        issues.append(f"rubric: max score must be finite and positive, got {max_score!r}")
    if not rubric.criteria:
        issues.append("rubric: no criteria")
    ids = [criterion.id for criterion in rubric.criteria]
    for cid, count in Counter(ids).items():
        if count > 1:
            issues.append(f"rubric: duplicate criterion id {cid!r}")
    for criterion in rubric.criteria:
        cid = criterion.id
        if not cid.strip():
            issues.append("rubric: criterion id is blank")
        elif cid != cid.strip():
            issues.append(f"rubric {cid!r}: criterion id has surrounding whitespace")
        if not criterion.description.strip():
            issues.append(f"rubric {cid!r}: criterion description is blank")
        if not math.isfinite(criterion.points) or criterion.points < 0:
            issues.append(f"rubric {cid!r}: points must be finite and non-negative")
        elif math.isfinite(max_score) and criterion.points > max_score + EPS:
            issues.append(f"rubric {cid!r}: points exceed max score {max_score:g}")
        unknown = [e for e in criterion.evidence if e not in known]
        if unknown:
            issues.append(f"rubric {cid!r}: evidence IDs not retrieved: {unknown}")
    if math.isfinite(max_score):
        total = sum(c.points for c in rubric.criteria)
        if abs(total - max_score) > EPS:
            issues.append(f"rubric: points sum to {total:g}, expected {max_score:g}")
    return rubric, issues


def validate_grade(
    result: GradingResult,
    rubric: Rubric,
    max_score: float,
    chunk_ids: Iterable[str],
    *,
    rubric_issues: Iterable[str] = (),
    require_evidence: bool = True,
    answer_text: str | None = None,
) -> ValidatedGrade:
    if not math.isfinite(max_score) or max_score < 0:
        raise ValueError("max_score must be finite and non-negative")
    known = set(chunk_ids)
    _, rubric_validation_issues = check_rubric(rubric, max_score, known)
    issues = list(dict.fromkeys([*rubric_issues, *rubric_validation_issues]))
    response_ids = [score.criterion_id for score in result.criteria]
    counts = Counter(response_ids)
    duplicates = [cid for cid, count in counts.items() if count > 1]
    if duplicates:
        issues.append(f"duplicate model criterion IDs were rejected: {duplicates}")
    by_id = {score.criterion_id: score for score in result.criteria if counts[score.criterion_id] == 1}

    rubric_counts = Counter(criterion.id for criterion in rubric.criteria)
    duplicate_rubric_ids = {cid for cid, count in rubric_counts.items() if count > 1}
    rubric_ids = set(rubric_counts)
    unknown = [cid for cid in by_id if cid not in rubric_ids]
    if unknown:
        issues.append(f"scores for criteria not in the rubric were ignored: {unknown}")

    scores: list[CriterionScore] = []
    for c in rubric.criteria:
        if c.id in duplicate_rubric_ids:
            issues.append(f"{c.id}: duplicate rubric ID; score withheld")
            scores.append(CriterionScore(criterion_id=c.id, score=0.0, comment="Barem có mã bị trùng, cần kiểm tra.", evidence=[]))
            continue
        if c.id in duplicates:
            issues.append(f"{c.id}: duplicate response ID; score withheld")
            scores.append(CriterionScore(criterion_id=c.id, score=0.0, comment="Mã tiêu chí bị trùng, cần chấm lại.", evidence=[]))
            continue
        s = by_id.get(c.id)
        if s is None:
            issues.append(f"{c.id}: not graded by the model, scored 0")
            scores.append(CriterionScore(criterion_id=c.id, score=0.0, comment="Chưa được chấm.", evidence=[]))
            continue
        score = s.score
        if score < 0 or score > c.points + EPS:
            issues.append(f"{c.id}: score {score:g} is outside [0, {c.points:g}]; result requires review")
        fake = [e for e in s.evidence if e not in known]
        if fake:
            issues.append(f"{c.id}: evidence {fake} is not a retrieved chunk")
        evidence = [e for e in s.evidence if e in known]
        if require_evidence and not evidence:
            issues.append(f"{c.id}: no retrieved evidence supports this score")
        answer_quotes = []
        for quote in s.answer_quotes:
            if not quote.strip():
                issues.append(f"{c.id}: blank answer quote was rejected")
            elif answer_text is not None and quote not in answer_text:
                issues.append(f"{c.id}: answer quote is not an exact substring of the pinned answer")
            else:
                answer_quotes.append(quote)
        if answer_text is not None and answer_text.strip() and not answer_quotes:
            issues.append(f"{c.id}: no exact answer quote supports this score")
        scores.append(
            CriterionScore(
                criterion_id=c.id,
                score=score,
                comment=s.comment,
                evidence=evidence,
                answer_quotes=answer_quotes,
            )
        )

    decimal_scores = [_decimal_value(s.score) for s in scores]
    if any(value is None for value in decimal_scores):
        issues.append("criterion score exceeds the four-decimal precision policy")
    elif any(_fraction_digits(value) > 4 for value in decimal_scores if value is not None):
        issues.append("criterion score exceeds the four-decimal precision policy")
    total_decimal = sum((value for value in decimal_scores if value is not None), Decimal(0))
    model_total = _decimal_value(result.total_score)
    if model_total is None:
        issues.append("model total exceeds the four-decimal precision policy")
    elif _fraction_digits(model_total) > 4:
        issues.append("model total exceeds the four-decimal precision policy")
    elif model_total != total_decimal:
        issues.append(f"model total {model_total} != exact criterion sum {total_decimal}; using {total_decimal}")
    total = float(total_decimal)
    if total > max_score + EPS:
        issues.append(f"total {total:g} exceeds max score {max_score:g}; result requires review")

    return ValidatedGrade(
        criteria=scores,
        total_score=total,
        max_score=max_score,
        feedback=result.feedback.strip(),
        status=STATUS_REVIEW if issues else STATUS_OK,
        issues=issues,
    )


def _decimal_value(value: float) -> Decimal | None:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    if not result.is_finite():
        return None
    return result


def _fraction_digits(value: Decimal) -> int:
    return max(0, -value.normalize().as_tuple().exponent)
