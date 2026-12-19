from contextlib import contextmanager

from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.web_api import submission_queries
from src.web_api.grading_freshness import result_fingerprint


class _FakeStore:
    def __init__(self, data: dict[str, list[dict]]):
        self.data = data

    @contextmanager
    def transaction(self):
        yield self.data

    def list(self, db, kind: str):
        return list(db.get(kind, []))


def _make_client(monkeypatch, *, sub: dict, run: dict, fins: list[dict], run_stale: bool = False):
    data = {
        "submission": [sub],
        "grading-run": [run],
        "grade-finalization": fins,
        "processing-workflow": [],
        "grading-workflow": [],
        "processing-batch": [],
    }
    store = _FakeStore(data)
    monkeypatch.setattr(submission_queries, "read_exam", lambda _s, _db, exam_id: {"id": exam_id})
    monkeypatch.setattr(submission_queries, "_run_is_stale", lambda _s, _db, _gr: run_stale)

    app = FastAPI()
    app.include_router(submission_queries.submission_queries_router(store))
    return TestClient(app)


def _base_run():
    return {
        "id": "run-1",
        "examId": "exam-1",
        "submissionId": "sub-1",
        "status": "complete",
        "questions": [{"questionId": "q1", "status": "complete", "result": {"totalScore": "2.35"}}],
    }


def test_graded_not_finalized_counts_as_ready_to_finalize(monkeypatch):
    sub = {"id": "sub-1", "examId": "exam-1", "studentId": "SV1", "studentName": "A", "status": "OCR_APPROVED", "active": True}
    client = _make_client(monkeypatch, sub=sub, run=_base_run(), fins=[])

    summary = client.get("/api/v1/exams/exam-1/workflow-summary").json()
    assert summary["readyToFinalize"] == 1
    assert summary["finalized"] == 0

    assert client.get("/api/v1/exams/exam-1/submissions?workflowFilter=needs_finalization").json()["pagination"]["totalItems"] == 1
    assert client.get("/api/v1/exams/exam-1/submissions?workflowFilter=finalized").json()["pagination"]["totalItems"] == 0


def test_finalized_without_is_current_flag_counts_as_finalized(monkeypatch):
    run = _base_run()
    sub = {
        "id": "sub-1",
        "examId": "exam-1",
        "studentId": "SV1",
        "studentName": "A",
        "status": "OCR_APPROVED",
        "active": True,
        "currentFinalizationId": "fin-1",
    }
    # Intentionally omit isCurrent in DB record (matching real persisted schema).
    fin = {
        "id": "fin-1",
        "examId": "exam-1",
        "submissionId": "sub-1",
        "gradingRunId": "run-1",
        "runOutputFingerprint": result_fingerprint(run),
    }
    client = _make_client(monkeypatch, sub=sub, run=run, fins=[fin], run_stale=False)

    summary = client.get("/api/v1/exams/exam-1/workflow-summary").json()
    assert summary["readyToFinalize"] == 0
    assert summary["finalized"] == 1

    assert client.get("/api/v1/exams/exam-1/submissions?workflowFilter=finalized").json()["pagination"]["totalItems"] == 1
    assert client.get("/api/v1/exams/exam-1/submissions?workflowFilter=needs_finalization").json()["pagination"]["totalItems"] == 0


def test_stale_or_mismatched_finalization_not_counted_as_finalized(monkeypatch):
    run = _base_run()
    sub = {
        "id": "sub-1",
        "examId": "exam-1",
        "studentId": "SV1",
        "studentName": "A",
        "status": "OCR_APPROVED",
        "active": True,
        "currentFinalizationId": "fin-1",
    }
    fin_stale_run = {
        "id": "fin-1",
        "examId": "exam-1",
        "submissionId": "sub-1",
        "gradingRunId": "run-1",
        "runOutputFingerprint": result_fingerprint(run),
    }
    client_stale = _make_client(monkeypatch, sub=sub, run=run, fins=[fin_stale_run], run_stale=True)
    assert client_stale.get("/api/v1/exams/exam-1/workflow-summary").json()["finalized"] == 0
    assert client_stale.get("/api/v1/exams/exam-1/submissions?workflowFilter=finalized").json()["pagination"]["totalItems"] == 0

    fin_bad_fp = {**fin_stale_run, "runOutputFingerprint": "different-fingerprint"}
    client_fp = _make_client(monkeypatch, sub=sub, run=run, fins=[fin_bad_fp], run_stale=False)
    assert client_fp.get("/api/v1/exams/exam-1/workflow-summary").json()["finalized"] == 0
    assert client_fp.get("/api/v1/exams/exam-1/submissions?workflowFilter=finalized").json()["pagination"]["totalItems"] == 0
