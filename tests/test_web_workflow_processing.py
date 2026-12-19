"""Single-submission automated processing workflow (U06): OCR -> restoration -> needs_review."""
import time
from fastapi.testclient import TestClient

from src.web_api.app import create_app
from tests.test_web_documents import services
from tests.test_web_submissions import upload


def _wait_workflow(client, poll_url, timeout_steps=300):
    for _ in range(timeout_steps):
        data = client.get(poll_url).json()
        if data["status"] not in ("queued", "running"):
            return data
        time.sleep(0.02)
    raise AssertionError(f"workflow timed out: {data}")


def test_processing_workflow_reuses_completed_artifacts_for_same_fingerprint(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKFLOW_AUTOMATION_ENABLED", "1")
    capture, restore, provider = services(monkeypatch)
    ocr_calls = {"count": 0}

    def counted_capture(*args, **kwargs):
        ocr_calls["count"] += 1
        return capture(*args, **kwargs)

    with TestClient(create_app(tmp_path, capture=counted_capture, restore=restore)) as client:
        sub = upload(client).json()
        first = client.post(
            f"/api/v1/submissions/{sub['id']}/processing-workflows",
            json={"revision": sub["revision"]},
            headers={"Idempotency-Key": "proc-1"},
        )
        assert first.status_code == 202
        wf1 = _wait_workflow(client, first.json()["pollUrl"])
        assert wf1["status"] == "needs_review"
        assert ocr_calls["count"] == 1
        assert provider.calls == 1

        # Enqueue a second workflow on the same unchanged submission revision after completion:
        # existing complete OCR + restoration artifacts with identical input fingerprint must be reused.
        latest_sub = client.get(f"/api/v1/submissions/{sub['id']}").json()
        second = client.post(
            f"/api/v1/submissions/{sub['id']}/processing-workflows",
            json={"revision": latest_sub["revision"]},
            headers={"Idempotency-Key": "proc-2"},
        )
        assert second.status_code == 202
        wf2 = _wait_workflow(client, second.json()["pollUrl"])
        assert wf2["status"] == "needs_review"
        assert wf2["runId"] == wf1["runId"]
        assert ocr_calls["count"] == 1
        assert provider.calls == 1


def test_processing_workflow_stops_on_partial_ocr_without_calling_llm(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKFLOW_AUTOMATION_ENABLED", "1")
    _capture, restore, provider = services(monkeypatch)

    def failing_capture(paths, **kwargs):
        raise RuntimeError("OCR_PAGE_FAILED")

    with TestClient(create_app(tmp_path, capture=failing_capture, restore=restore)) as client:
        sub = upload(client).json()
        resp = client.post(
            f"/api/v1/submissions/{sub['id']}/processing-workflows",
            json={"revision": sub["revision"]},
            headers={"Idempotency-Key": "proc-partial"},
        )
        assert resp.status_code == 202
        wf = _wait_workflow(client, resp.json()["pollUrl"])
        assert wf["status"] == "failed"
        assert provider.calls == 0
        latest_sub = client.get(f"/api/v1/submissions/{sub['id']}").json()
        assert latest_sub["status"] == "OCR_PARTIAL"
