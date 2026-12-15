"""Score-limit, total-score and evidence checks.

The validator never trusts the model's arithmetic: scores are clipped to each
criterion's limit and the total is recomputed. Anything it had to fix, or any
evidence that is not a chunk actually shown to the model, marks the question
`needs_review` so a teacher looks at it.
"""

from __future__ import annotations

from collections.abc import Iterable

from pydantic import BaseModel, Field

from src.grading.schemas import Criterion, CriterionScore, GradingResult, Rubric

EPS = 1e-6
STATUS_OK = "ok"
STATUS_REVIEW = "needs_review"


class ValidatedGrade(BaseModel):
    criteria: list[CriterionScore]
    total_score: float
    max_score: float
    feedback: str
    status: str = STATUS_OK
    issues: list[str] = Field(default_factory=list)


def check_rubric(rubric: Rubric, max_score: float, chunk_ids: Iterable[str]) -> tuple[Rubric, list[str]]:
    """Return a cleaned rubric (unique ids, real evidence, points summing to max_score) and what was fixed."""
    issues: list[str] = []
    known = set(chunk_ids)
    criteria: list[Criterion] = []
    seen: set[str] = set()
    for i, c in enumerate(rubric.criteria, start=1):
        cid = c.id.strip() or f"C{i}"
        if cid in seen:
            cid = f"C{i}"
            issues.append(f"rubric: duplicate criterion id {c.id!r} renamed to {cid}")
        seen.add(cid)
        fake = [e for e in c.evidence if e not in known]
        if fake:
            issues.append(f"rubric {cid}: dropped unknown evidence {fake}")
        criteria.append(c.model_copy(update={"id": cid, "evidence": [e for e in c.evidence if e in known]}))

    if not criteria:
        issues.append("rubric: no criteria, using one criterion worth the full score")
        criteria = [Criterion(id="C1", description="Trả lời đúng và đủ ý câu hỏi", points=max_score, evidence=[])]

    total = sum(c.points for c in criteria)
    if abs(total - max_score) > EPS:
        if total <= EPS:
            share = max_score / len(criteria)
            criteria = [c.model_copy(update={"points": share}) for c in criteria]
        else:
            factor = max_score / total
            criteria = [c.model_copy(update={"points": round(c.points * factor, 4)}) for c in criteria]
        issues.append(f"rubric: points summed to {total:g}, rescaled to {max_score:g}")
    return Rubric(criteria=criteria, notes=rubric.notes), issues


def validate_grade(
    result: GradingResult,
    rubric: Rubric,
    max_score: float,
    chunk_ids: Iterable[str],
) -> ValidatedGrade:
    issues: list[str] = []
    known = set(chunk_ids)
    by_id = {s.criterion_id.strip(): s for s in result.criteria}

    unknown = [cid for cid in by_id if cid not in {c.id for c in rubric.criteria}]
    if unknown:
        issues.append(f"scores for criteria not in the rubric were ignored: {unknown}")

    scores: list[CriterionScore] = []
    for c in rubric.criteria:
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
        scores.append(
            CriterionScore(
                criterion_id=c.id,
                score=score,
                comment=s.comment,
                evidence=[e for e in s.evidence if e in known],
            )
        )

    total = round(sum(s.score for s in scores), 4)
    if abs(result.total_score - total) > 0.01:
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
