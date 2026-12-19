"""Atomic review-and-grade command: validation, staging rollback and replay (U13)."""
import json
from fastapi.testclient import TestClient

from src.web_api.app import create_app
from tests.test_web_documents import run_ocr, services


def _restore_and_setup_rubric(client, with_rag=False):
    rubric = {
        "questions": [
            {"id": "q1", "number": 1, "prompt": "Câu 1", "maxScore": 5, "criteria": [{"id": "c1", "description": "Đúng", "maxScore": 5}]},
            {"id": "q2", "number": 2, "prompt": "Câu 2", "maxScore": 5, "criteria": [{"id": "c2", "description": "Đúng", "maxScore": 5}]},
        ]
    }
    res = client.post(
        "/api/v1/exams/exam-demo/materials?kind=rubric",
        headers={"Idempotency-Key": "rubric-cmd"},
        files={"file": ("rubric.json", json.dumps(rubric).encode("utf-8"), "application/json")},
    )
    assert res.status_code == 201
    rubric_id = res.json()["rubricRevisionId"]
    if not with_rag:
        exam = client.get("/api/v1/exams/exam-demo").json()
        assert client.put(
            "/api/v1/exams/exam-demo/grading-mode",
            json={"revisionNumber": exam["revisionNumber"], "gradingMode": "rubric_only"},
        ).status_code == 200
    sub, run = run_ocr(client)
    restored = client.post(
        f"/api/v1/ocr-runs/{run['id']}/restorations",
        json={"revision": run["revision"]},
        headers={"Idempotency-Key": "restore-cmd"},
    )
    assert restored.status_code == 202
    import time
    for _ in range(100):
        r = client.get(f"/api/v1/ocr-runs/{run['id']}").json()
        if r["restoration"]["status"] == "complete":
            break
        time.sleep(0.02)
    return client.get(f"/api/v1/submissions/{sub['id']}").json(), r, rubric_id


def test_review_command_publishes_atomically_and_replays_idempotently(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKFLOW_DISPATCH_PAUSED", "1")
    capture, restore, _provider = services(monkeypatch)
    with TestClient(create_app(tmp_path, capture=capture, restore=restore)) as client:
        sub, run, rubric_id = _restore_and_setup_rubric(client, with_rag=False)
        text = "Câu 1: x = 2\nCâu 2: y = 3"
        payload = {
            "submissionRevision": sub["revision"],
            "runId": run["id"],
            "reviewRevision": 0,
            "sourceHash": run["restoration"]["sha256"],
            "markdown": text,
            "rubricRevisionId": rubric_id,
            "questions": [
                {"questionId": "q1", "spans": [{"start": 0, "end": 13}], "noAnswer": False, "overlapConfirmed": False},
                {"questionId": "q2", "spans": [{"start": 14, "end": len(text)}], "noAnswer": False, "overlapConfirmed": False},
            ],
            "startGrading": True,
        }
        resp = client.post(
            f"/api/v1/submissions/{sub['id']}/review-and-grade",
            json=payload,
            headers={"Idempotency-Key": "cmd-1"},
        )
        assert resp.status_code == 202
        body = resp.json()
        assert body["snapshot"]["id"]
        assert body["answerSetRevision"]["id"]
        assert body["gradingWorkflow"]["status"] == "queued"

        # Replay returns exact same snapshot, AnswerSet, and workflow
        replay = client.post(
            f"/api/v1/submissions/{sub['id']}/review-and-grade",
            json=payload,
            headers={"Idempotency-Key": "cmd-1"},
        )
        assert replay.json()["snapshot"]["id"] == body["snapshot"]["id"]
        assert replay.json()["answerSetRevision"]["id"] == body["answerSetRevision"]["id"]
        assert replay.json()["gradingWorkflow"]["id"] == body["gradingWorkflow"]["id"]


def test_review_command_rolls_back_completely_on_validation_or_rag_not_ready(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKFLOW_DISPATCH_PAUSED", "1")
    capture, restore, _provider = services(monkeypatch)
    with TestClient(create_app(tmp_path, capture=capture, restore=restore)) as client:
        # Leave exam in RAG mode without indexing knowledge base -> must reject BEFORE publishing snapshot!
        sub, run, rubric_id = _restore_and_setup_rubric(client, with_rag=True)
        # Save a text draft first and verify error preserves draft
        client.put(
            f"/api/v1/submissions/{sub['id']}/review-text-draft",
            json={"revision": 0, "data": {"markdown": "Câu 1: x = 2\nCâu 2: y = 3"}, "base": {}},
            headers={"Idempotency-Key": "keep-draft"},
        )
        payload = {
            "submissionRevision": sub["revision"],
            "runId": run["id"],
            "reviewRevision": 0,
            "sourceHash": run["restoration"]["sha256"],
            "markdown": "Câu 1: x = 2\nCâu 2: y = 3",
            "rubricRevisionId": rubric_id,
            "questions": [
                {"questionId": "q1", "spans": [{"start": 0, "end": 13}], "noAnswer": False, "overlapConfirmed": False},
                {"questionId": "q2", "spans": [{"start": 14, "end": 27}], "noAnswer": False, "overlapConfirmed": False},
            ],
            "startGrading": True,
        }
        failed = client.post(
            f"/api/v1/submissions/{sub['id']}/review-and-grade",
            json=payload,
            headers={"Idempotency-Key": "cmd-fail-rag"},
        )
        assert failed.status_code == 409
        assert failed.json()["error"]["code"] == "KNOWLEDGE_SNAPSHOT_NOT_READY"

        # Verify zero half-commits: submission still unapproved, no published files, draft preserved!
        sub_after = client.get(f"/api/v1/submissions/{sub['id']}").json()
        assert sub_after["currentDocumentSnapshotId"] is None
        assert sub_after["currentAnswerSetRevisionId"] is None
        assert not (tmp_path / "runs" / run["id"] / "published").exists() or not list((tmp_path / "runs" / run["id"] / "published").iterdir())
        assert client.get(f"/api/v1/submissions/{sub['id']}/review-text-draft").json()["revision"] == 1
