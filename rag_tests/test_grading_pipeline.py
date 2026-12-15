import dataclasses
import json

import pytest
from src import cli
from src.grading.llm import StructuredLLM
from src.llm_correction.client import CorrectionError
from src.grading.schemas import Criterion, CriterionScore, GradingResult, Rubric
from src.pipeline.grading_pipeline import grade_exam
from rag_tests.support import MOCK_DIR, default_response

EXAM = MOCK_DIR / "exam_01.md"


@pytest.fixture
def collection(kb, md_file):
    kb.create_collection("ml101")
    kb.add_documents("ml101", [md_file])
    return "ml101"


def test_end_to_end_and_second_run_is_free(kb, llm, fake_llm, collection, tmp_path, grading_config):
    report = grade_exam(EXAM, out_dir=tmp_path / "out", kb=kb, llm=llm)

    out = tmp_path / "out" / "exam_01"
    data = json.loads((out / "grading.json").read_text(encoding="utf-8"))
    assert data["collection"] == "ml101"  # from the exam's metadata
    assert data["student_name"] == "Nguyễn Văn An"
    assert data["status"] == "ok"
    assert data["max_score"] == 10 and data["total_score"] == 5  # fake gives half of every criterion
    assert [q["total_score"] for q in data["questions"]] == [2, 1.5, 1.5]
    assert data["llm_usage"] == {"api_calls": 6, "cache_hits": 0}  # 3 rubrics + 3 grades

    q1 = data["questions"][0]
    assert q1["rubric"]["source"] == "generated"
    retrieved = {h["chunk_id"] for h in q1["retrieved"]}
    assert q1["criteria"][0]["evidence"] and set(q1["criteria"][0]["evidence"]) <= retrieved

    feedback = (out / "feedback.md").read_text(encoding="utf-8")
    assert "Tổng điểm: **5 / 10**" in feedback
    assert "## Câu 1: 2 / 4" in feedback and "notes.md" in feedback

    # The student answer reached the grader inside the delimiter.
    grade_args = next(args for name, args, _ in fake_llm.calls if name == "GradingResult")
    assert "K-means" in grade_args["answer"]

    # Re-running: rubrics come from the rubric cache, grades from the LLM cache.
    again = StructuredLLM(grading_config, llm=fake_llm)
    report2 = grade_exam(EXAM, out_dir=tmp_path / "out", kb=kb, llm=again)
    assert report2["llm_usage"] == {"api_calls": 0, "cache_hits": 3}
    assert len(fake_llm.calls) == 6
    assert report2["total_score"] == report["total_score"]

    # Fully offline also works now.
    offline = StructuredLLM(dataclasses.replace(grading_config, offline=True), llm=fake_llm)
    assert grade_exam(EXAM, out_dir=tmp_path / "out", kb=kb, llm=offline)["status"] == "ok"


def test_bad_model_output_marks_needs_review(kb, llm, fake_llm, collection, tmp_path):
    def greedy(output_cls, args):
        if output_cls is GradingResult:
            return GradingResult(
                criteria=[CriterionScore(criterion_id="C1", score=99, comment="", evidence=["deadbeefdeadbeef:0000"])],
                total_score=99,
                feedback="",
            )
        return default_response(output_cls, args)

    fake_llm.responder = greedy
    report = grade_exam(EXAM, out_dir=tmp_path, kb=kb, llm=llm)
    assert report["status"] == "needs_review"
    q1 = report["questions"][0]
    assert q1["total_score"] == 2  # C1 clipped to its 2 points, C2 missing -> 0
    assert q1["criteria"][0]["evidence"] == []
    assert "chờ giảng viên xem lại" in (tmp_path / "exam_01" / "feedback.md").read_text(encoding="utf-8")


def test_generated_rubric_issues_reach_question_and_exam_status(kb, llm, fake_llm, collection, tmp_path):
    def bad_rubric(output_cls, args):
        if output_cls is Rubric:
            return Rubric(
                criteria=[
                    Criterion(id="C1", description="ý một", points=1, evidence=[]),
                    Criterion(id="C2", description="ý hai", points=1, evidence=[]),
                ],
                notes="",
            )
        return default_response(output_cls, args)

    fake_llm.responder = bad_rubric
    report = grade_exam(EXAM, out_dir=tmp_path, kb=kb, llm=llm)

    assert report["status"] == "needs_review"
    assert all(question["status"] == "needs_review" for question in report["questions"])
    assert "expected 4" in " ".join(report["questions"][0]["issues"])


def test_api_failure_stops_further_calls(kb, llm, fake_llm, collection, tmp_path, monkeypatch):
    from src.grading import llm as llm_mod
    from tenacity import wait_none

    monkeypatch.setattr(llm_mod, "wait_random_exponential", lambda **_: wait_none())

    def quota(output_cls, args):
        raise CorrectionError("HTTP_429")

    fake_llm.responder = quota
    report = grade_exam(EXAM, out_dir=tmp_path, kb=kb, llm=llm)
    assert report["status"] == "error" and report["total_score"] is None
    assert [q["status"] for q in report["questions"]] == ["error"] * 3
    assert "skipped" in report["questions"][2]["issues"][0]
    assert len(fake_llm.calls) == llm.config.max_retries + 1  # only question 1 tried
    assert (tmp_path / "exam_01" / "grading.json").exists()


def test_offline_cache_miss_is_reported_per_question(kb, fake_llm, collection, tmp_path, grading_config):
    offline = StructuredLLM(dataclasses.replace(grading_config, offline=True), llm=fake_llm)
    report = grade_exam(EXAM, out_dir=tmp_path, kb=kb, llm=offline)
    assert [q["status"] for q in report["questions"]] == ["error"] * 3
    assert "CacheMissError" in report["questions"][0]["issues"][0]
    assert fake_llm.calls == []


def test_empty_answer_costs_no_grading_call(kb, llm, fake_llm, collection, tmp_path):
    exam = tmp_path / "blank.md"
    exam.write_text("- collection: ml101\n## Câu 1\n**Đề bài:** Overfitting là gì?\n**Điểm tối đa:** 2\n**Bài làm:**\n")
    report = grade_exam(exam, out_dir=tmp_path, kb=kb, llm=llm)
    assert report["total_score"] == 0
    assert fake_llm.count("GradingResult") == 0 and fake_llm.count("Rubric") == 1


def test_missing_collection_raises(kb, llm, tmp_path):
    with pytest.raises(LookupError):
        grade_exam(EXAM, out_dir=tmp_path, kb=kb, llm=llm)


def test_cli_grade(kb, llm, fake_llm, collection, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "_kb", lambda: kb)
    monkeypatch.setattr(cli, "_llm", lambda offline, max_calls: llm)
    code = cli.main(["grade", "--exam", str(EXAM), "--out", str(tmp_path)])
    out = capsys.readouterr().out
    assert code == 0
    assert "total        5 / 10  ok" in out
    assert "6 API calls, 0 cache hits" in out
    assert (tmp_path / "exam_01" / "feedback.md").exists()


def test_cli_offline_flag_builds_offline_llm():
    llm = cli._llm(offline=True, max_calls=3)
    assert llm.config.offline and llm.config.max_calls == 3
