"""Strict rubric, score-limit, total-score and evidence checks.

The validator recomputes totals and flags any correction, duplicate ID, rubric
defect or unsupported evidence for teacher review. It never repairs a rubric.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable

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
            clipped = min(max(score, 0.0), c.points)
            issues.append(f"{c.id}: score {score:g} outside [0, {c.points:g}], clipped to {clipped:g}")
            score = clipped
        fake = [e for e in s.evidence if e not in known]
        if fake:
            issues.append(f"{c.id}: evidence {fake} is not a retrieved chunk")
        evidence = [e for e in s.evidence if e in known]
        if require_evidence and not evidence:
            issues.append(f"{c.id}: no retrieved evidence supports this score")
        scores.append(
            CriterionScore(
                criterion_id=c.id,
                score=score,
                comment=s.comment,
                evidence=evidence,
            )
        )

    total = round(sum(s.score for s in scores), 4)
    if abs(result.total_score - total) > EPS:
        issues.append(f"model total {result.total_score:g} != sum of criteria {total:g}; using {total:g}")
    if total > max_score + EPS:
        issues.append(f"total {total:g} exceeds max score {max_score:g}, clipped")
        total = max_score

    return ValidatedGrade(
        criteria=scores,
        total_score=total,
        max_score=max_score,
        feedback=result.feedback.strip(),
        status=STATUS_REVIEW if issues else STATUS_OK,
        issues=issues,
    )
