import pytest

from src.grading.schemas import Criterion, CriterionScore, GradingResult, Rubric
from src.grading.validator import STATUS_OK, STATUS_REVIEW, check_rubric, validate_grade

CHUNKS = ["aaaa:0000", "aaaa:0001"]


def rubric(*points):
    return Rubric(
        criteria=[Criterion(id=f"C{i}", description=f"ý {i}", points=p, evidence=[]) for i, p in enumerate(points, 1)],
        notes="",
    )


def result(*scores, total=None, evidence=None):
    criteria = [
        CriterionScore(criterion_id=f"C{i}", score=s, comment="", evidence=evidence or []) for i, s in enumerate(scores, 1)
    ]
    return GradingResult(criteria=criteria, total_score=sum(scores) if total is None else total, feedback=" ok ")


def test_valid_grade_is_ok():
    g = validate_grade(result(1.5, 1, evidence=["aaaa:0001"]), rubric(2, 1), 3, CHUNKS)
    assert g.status == STATUS_OK and g.issues == []
    assert g.total_score == 2.5 and g.feedback == "ok"
    assert g.criteria[0].evidence == ["aaaa:0001"]


def test_score_above_criterion_limit_is_clipped():
    g = validate_grade(result(3, 1), rubric(2, 1), 3, CHUNKS)
    assert g.criteria[0].score == 2 and g.total_score == 3
    assert g.status == STATUS_REVIEW
    assert any("clipped" in i for i in g.issues)


def test_total_is_recomputed():
    g = validate_grade(result(1, 1, total=3), rubric(2, 1), 3, CHUNKS)
    assert g.total_score == 2 and g.status == STATUS_REVIEW


def test_hallucinated_evidence_needs_review():
    g = validate_grade(result(1, 1, evidence=["aaaa:0000", "ffff:9999"]), rubric(2, 1), 3, CHUNKS)
    assert g.status == STATUS_REVIEW
    assert g.criteria[0].evidence == ["aaaa:0000"]
    assert any("ffff:9999" in i for i in g.issues)


def test_missing_and_unknown_criteria():
    r = GradingResult(
        criteria=[CriterionScore(criterion_id="C9", score=1, comment="", evidence=[])], total_score=1, feedback=""
    )
    g = validate_grade(r, rubric(2, 1), 3, CHUNKS)
    assert [c.score for c in g.criteria] == [0, 0]
    assert g.total_score == 0 and g.status == STATUS_REVIEW
    assert len(g.issues) == 4  # unknown C9, C1 missing, C2 missing, total mismatch


def test_check_rubric_keeps_good_rubric():
    r = rubric(2, 1)
    r.criteria[0].evidence = ["aaaa:0000"]
    fixed, issues = check_rubric(r, 3, CHUNKS)
    assert issues == [] and fixed == r


def test_check_rubric_rescales_and_drops_fake_evidence():
    r = rubric(1, 1)
    r.criteria[1].evidence = ["aaaa:0001", "zzzz:0000"]
    fixed, issues = check_rubric(r, 3, CHUNKS)
    assert [c.points for c in fixed.criteria] == [1.5, 1.5]
    assert fixed.criteria[1].evidence == ["aaaa:0001"]
    assert len(issues) == 2


@pytest.mark.parametrize("r", [Rubric(criteria=[], notes=""), rubric(0, 0)])
def test_check_rubric_degenerate(r):
    fixed, issues = check_rubric(r, 4, CHUNKS)
    assert sum(c.points for c in fixed.criteria) == 4 and issues


def test_check_rubric_duplicate_ids():
    r = Rubric(
        criteria=[Criterion(id="C1", description="a", points=1, evidence=[]), Criterion(id="C1", description="b", points=1, evidence=[])],
        notes="",
    )
    fixed, issues = check_rubric(r, 2, CHUNKS)
    assert [c.id for c in fixed.criteria] == ["C1", "C2"] and issues
