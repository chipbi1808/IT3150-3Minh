"""Batch processing admission, per-item outcomes, isolation and controls (U08)."""
import json
import time

from fastapi.testclient import TestClient

from src.web_api.app import create_app
from src.web_api.store import Store
from tests.test_web_documents import services
from tests.test_web_submissions import png


def _make_exam(client, key):
    resp = client.post(
        "/api/v1/exams",
        json={"title": key, "subject": "Toán", "maxScore": 10, "passingScore": 5},
        headers={"Idempotency-Key": key},
    )
    assert resp.status_code == 201
    return resp.json()["id"]


def _make_sub(client, exam_id, sid):
    resp = client.post(
        "/api/v1/submissions",
        headers={"Idempotency-Key": f"sub-{exam_id}-{sid}"},
        data={"metadata": json.dumps({"examId": exam_id, "studentId": sid, "studentName": f"SV {sid}"})},
        files=[("images", ("p1.png", png(), "image/png"))],
    )
    assert resp.status_code == 201
    return resp.json()


def test_batch_processes_ten_submissions_even_when_one_fails_and_rejects_other_exam(tmp_path, monkeypatch):
    from src.exam_pipeline.pipeline import capture_local
    from tests.test_capture_progress import ScriptedSession
    from tests.test_correction_notebooks import ocr_response

    monkeypatch.setenv("WORKFLOW_AUTOMATION_ENABLED", "1")
    _capture, restore, _provider = services(monkeypatch)
    fail_sub_id = {"value": None}

    def partial_capture(paths, document_id=None, **kwargs):
        if document_id == fail_sub_id["value"]:
            raise RuntimeError("SIMULATED_OCR_FAILURE")
        session = ScriptedSession([ocr_response(f"Trang {i}.") for i, _ in enumerate(paths, 1)])
        return capture_local(paths, document_id=document_id, **kwargs, session=session)

    with TestClient(create_app(tmp_path, capture=partial_capture, restore=restore)) as client:
        exam1 = _make_exam(client, "batch-exam-1")
        exam2 = _make_exam(client, "batch-exam-2")
        subs = [_make_sub(client, exam1, f"00{i}") for i in range(10)]
        foreign = _make_sub(client, exam2, "999")
        fail_sub_id["value"] = subs[3]["id"]

        payload = {"submissionIds": [s["id"] for s in subs] + [foreign["id"]]}
        resp = client.post(
            f"/api/v1/exams/{exam1}/processing-batches",
            json=payload,
            headers={"Idempotency-Key": "batch-1"},
        )
        assert resp.status_code == 202
        batch_id = resp.json()["batch"]["id"]

        # Idempotent replay returns exact same batch
        replay = client.post(
            f"/api/v1/exams/{exam1}/processing-batches",
            json=payload,
            headers={"Idempotency-Key": "batch-1"},
        )
        assert replay.status_code == 202
        assert replay.json()["batch"]["id"] == batch_id

        # Foreign submission is rejected at item level, others admitted
        foreign_item = next(i for i in resp.json()["batch"]["items"] if i["submissionId"] == foreign["id"])
        assert foreign_item["outcome"] == "rejected"
        assert foreign_item["reasonCode"] == "NOT_IN_EXAM"

        for _ in range(400):
            batch = client.get(f"/api/v1/processing-batches/{batch_id}").json()
            if batch["summary"]["queued"] == 0 and batch["summary"]["running"] == 0:
                break
            time.sleep(0.02)

        assert batch["summary"]["needsReview"] == 9
        assert batch["summary"]["failed"] == 1
        assert batch["summary"]["rejected"] == 1


def test_batch_pause_resume_cancel_and_queue_limit(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKFLOW_AUTOMATION_ENABLED", "1")
    monkeypatch.setenv("WORKFLOW_DISPATCH_PAUSED", "1")
    with TestClient(create_app(tmp_path)) as client:
        exam_id = _make_exam(client, "batch-ctrl")
        subs = [_make_sub(client, exam_id, f"S{i}") for i in range(3)]
        created = client.post(
            f"/api/v1/exams/{exam_id}/processing-batches",
            json={"submissionIds": [s["id"] for s in subs]},
            headers={"Idempotency-Key": "ctrl-batch"},
        ).json()["batch"]

        paused = client.post(f"/api/v1/processing-batches/{created['id']}/pause").json()
        assert paused["summary"]["paused"] == 3
        resumed = client.post(f"/api/v1/processing-batches/{created['id']}/resume").json()
        assert resumed["summary"]["queued"] == 3
        cancelled = client.post(f"/api/v1/processing-batches/{created['id']}/cancel").json()
        assert cancelled["summary"]["cancelled"] == 3

        # Fill queue to 200 and verify atomic rejection when queue is full
        store = Store(tmp_path)
        with store.transaction() as db:
            for idx in range(200):
                store.save(db, "processing-workflow", {"id": f"fill-{idx}", "status": "queued", "submissionId": f"x-{idx}"})

        full_resp = client.post(
            f"/api/v1/exams/{exam_id}/processing-batches",
            json={"submissionIds": [subs[0]["id"]]},
            headers={"Idempotency-Key": "full-batch"},
        )
        assert full_resp.status_code == 409
        assert full_resp.json()["error"]["code"] == "WORKFLOW_QUEUE_FULL"

        # Exam deletion cleans up batches
        assert client.delete(f"/api/v1/exams/{exam_id}").status_code == 200
        with store.transaction() as db:
            assert not store.list(db, "processing-batch")
