"""Server-side retrieval + grading workflow execution (U14)."""
import json
import time
from fastapi.testclient import TestClient

from rag_tests.support import FakeLLM, default_response
from src.grading.adapter import GradingAdapter
from src.grading.config import GradingConfig
from src.grading.grader import Grader
from src.grading.llm import StructuredLLM
from src.llm_correction.client import CorrectionError
from src.web_api.app import create_app
from tests.test_web_documents import run_ocr, services
from tests.test_web_knowledge_index import make_kb


def test_server_grading_workflow_runs_rag_retrieval_then_grading(tmp_path, monkeypatch):
    capture, restore, _provider = services(monkeypatch)
    kb = make_kb(tmp_path)
    cfg = GradingConfig(api_key=None, model="fake-grader", max_retries=0, llm_cache_dir=tmp_path / "llm-cache")
    adapter = GradingAdapter(Grader(StructuredLLM(cfg, llm=FakeLLM(default_response))))
    with TestClient(
        create_app(
            tmp_path,
            capture=capture,
            restore=restore,
            knowledge_base_factory=lambda: kb,
            grading_adapter_factory=lambda: adapter,
        )
    ) as client:
        # Prepare rubric + reference + knowledge snapshot
        rubric = {
            "questions": [
                {"id": "q1", "number": 1, "prompt": "Giải phương trình x", "maxScore": 5, "criteria": [{"id": "c1", "description": "Đúng", "maxScore": 5}]},
                {"id": "q2", "number": 2, "prompt": "Tính y", "maxScore": 5, "criteria": [{"id": "c2", "description": "Đúng", "maxScore": 5}]},
            ]
        }
        assert client.post(
            "/api/v1/exams/exam-demo/materials?kind=rubric",
            headers={"Idempotency-Key": "rubric-rag"},
            files={"file": ("rubric.json", json.dumps(rubric).encode("utf-8"), "application/json")},
        ).status_code == 201
        assert client.post(
            "/api/v1/exams/exam-demo/materials?kind=reference",
            headers={"Idempotency-Key": "ref-rag"},
            files={"file": ("ref.md", "Giải phương trình x=2 và tính y=3.".encode("utf-8"), "text/markdown")},
        ).status_code == 201
        ks = client.post("/api/v1/exams/exam-demo/knowledge-snapshots", json={}, headers={"Idempotency-Key": "ks-1"})
        assert ks.status_code == 202
        for _ in range(100):
            if client.get(ks.json()["pollUrl"]).json()["status"] == "ready":
                break
            time.sleep(0.02)

        sub, run = run_ocr(client)
        assert client.post(f"/api/v1/ocr-runs/{run['id']}/restorations", json={"revision": run["revision"]}, headers={"Idempotency-Key": "res-rag"}).status_code == 202
        for _ in range(100):
            r = client.get(f"/api/v1/ocr-runs/{run['id']}").json()
            if r["restoration"]["status"] == "complete":
                break
            time.sleep(0.02)
        sub = client.get(f"/api/v1/submissions/{sub['id']}").json()
        text = "Câu 1: x = 2\nCâu 2: y = 3"
        # A superseded autosave must not invalidate the newly published text.
        for revision, draft_text in enumerate(("Bản nháp cũ", text)):
            saved = client.put(
                f"/api/v1/submissions/{sub['id']}/review-text-draft",
                json={"revision": revision, "data": {"markdown": draft_text}, "base": {}},
                headers={"Idempotency-Key": f"history-draft-{revision}"},
            )
            assert saved.status_code == 200
        cmd = client.post(
            f"/api/v1/submissions/{sub['id']}/review-and-grade",
            json={
                "submissionRevision": sub["revision"],
                "runId": run["id"],
                "reviewRevision": 0,
                "sourceHash": r["restoration"]["sha256"],
                "markdown": text,
                "rubricRevisionId": client.get("/api/v1/exams/exam-demo").json()["rubricRevision"],
                "questions": [
                    {"questionId": "q1", "spans": [{"start": 0, "end": 13}], "noAnswer": False, "overlapConfirmed": False},
                    {"questionId": "q2", "spans": [{"start": 14, "end": len(text)}], "noAnswer": False, "overlapConfirmed": False},
                ],
                "startGrading": True,
            },
            headers={"Idempotency-Key": "rg-1"},
        )
        assert cmd.status_code == 202
        gw_id = cmd.json()["gradingWorkflow"]["id"]
        for _ in range(300):
            gw = client.get(f"/api/v1/grading-workflows/{gw_id}").json()
            if gw["status"] in ("complete", "approved_grading_failed", "approved_grading_unknown", "stale"):
                break
            time.sleep(0.02)
        assert gw["status"] == "complete", gw
        assert len(gw["retrievalIds"]) == 2
        assert gw["gradingRunId"]
        gr = client.get(f"/api/v1/submissions/{sub['id']}/grading-runs/{gw['gradingRunId']}").json()
        assert gr["status"] == "complete"


def test_rubric_only_grading_workflow_never_initializes_kb_and_keeps_snapshot_on_provider_error(tmp_path, monkeypatch):
    capture, restore, _provider = services(monkeypatch)

    def forbidden_kb():
        raise AssertionError("rubric_only must never initialize KnowledgeBase")

    def failing_llm(output_cls, args):
        raise CorrectionError("NETWORK_ERROR")

    cfg = GradingConfig(api_key=None, model="fake-grader", max_retries=0, llm_cache_dir=tmp_path / "llm-cache")
    adapter = GradingAdapter(Grader(StructuredLLM(cfg, llm=FakeLLM(failing_llm))))
    with TestClient(
        create_app(
            tmp_path,
            capture=capture,
            restore=restore,
            knowledge_base_factory=forbidden_kb,
            grading_adapter_factory=lambda: adapter,
        )
    ) as client:
        rubric = {
            "questions": [
                {"id": "q1", "number": 1, "prompt": "Câu 1", "maxScore": 10, "criteria": [{"id": "c1", "description": "Đúng", "maxScore": 10}]}
            ]
        }
        assert client.post(
            "/api/v1/exams/exam-demo/materials?kind=rubric",
            headers={"Idempotency-Key": "rubric-ro"},
            files={"file": ("rubric.json", json.dumps(rubric).encode("utf-8"), "application/json")},
        ).status_code == 201
        exam = client.get("/api/v1/exams/exam-demo").json()
        assert client.put(
            "/api/v1/exams/exam-demo/grading-mode",
            json={"revisionNumber": exam["revisionNumber"], "gradingMode": "rubric_only"},
        ).status_code == 200
        sub, run = run_ocr(client)
        assert client.post(f"/api/v1/ocr-runs/{run['id']}/restorations", json={"revision": run["revision"]}, headers={"Idempotency-Key": "res-ro"}).status_code == 202
        for _ in range(100):
            r = client.get(f"/api/v1/ocr-runs/{run['id']}").json()
            if r["restoration"]["status"] == "complete":
                break
            time.sleep(0.02)
        sub = client.get(f"/api/v1/submissions/{sub['id']}").json()
        cmd = client.post(
            f"/api/v1/submissions/{sub['id']}/review-and-grade",
            json={
                "submissionRevision": sub["revision"],
                "runId": run["id"],
                "reviewRevision": 0,
                "sourceHash": r["restoration"]["sha256"],
                "markdown": "Câu 1: x = 2",
                "rubricRevisionId": client.get("/api/v1/exams/exam-demo").json()["rubricRevision"],
                "questions": [{"questionId": "q1", "spans": [{"start": 0, "end": 12}], "noAnswer": False, "overlapConfirmed": False}],
                "startGrading": True,
            },
            headers={"Idempotency-Key": "rg-ro"},
        )
        assert cmd.status_code == 202
        gw_id = cmd.json()["gradingWorkflow"]["id"]
        for _ in range(300):
            gw = client.get(f"/api/v1/grading-workflows/{gw_id}").json()
            if gw["status"] in ("complete", "approved_grading_failed", "approved_grading_unknown", "stale"):
                break
            time.sleep(0.02)
        assert gw["status"] in ("approved_grading_failed", "approved_grading_unknown")
        # Committed snapshot and AnswerSet must remain intact!
        latest_sub = client.get(f"/api/v1/submissions/{sub['id']}").json()
        assert latest_sub["status"] == "OCR_APPROVED"
        assert latest_sub["currentDocumentSnapshotId"] == cmd.json()["snapshot"]["id"]
        assert latest_sub["currentAnswerSetRevisionId"] == cmd.json()["answerSetRevision"]["id"]
