"""Tests for rollout flags, disabled-creation vs history/queued continuity, and backup smoke (U30)."""
import json
import shutil
import time

from fastapi.testclient import TestClient

from src.web_api.app import create_app
from tests.test_web_documents import services
from tests.test_web_submissions import upload


def test_feature_flags_block_new_creations_while_serving_history_and_queued_jobs(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKFLOW_AUTOMATION_ENABLED", "1")
    monkeypatch.setenv("WORKFLOW_DRAFTS_ENABLED", "1")
    monkeypatch.setenv("WORKFLOW_BATCH_ENABLED", "1")
    monkeypatch.setenv("WORKFLOW_MAPPING_PROPOSAL_ENABLED", "1")
    monkeypatch.setenv("WORKFLOW_DOCUMENT_IMPORT_ENABLED", "1")
    capture, restore, _provider = services(monkeypatch)
    data_dir = tmp_path / "live"
    backup_dir = tmp_path / "backup"

    with TestClient(create_app(data_dir, capture=capture, restore=restore)) as client:
        cfg = client.get("/api/v1/workflow-config")
        assert cfg.status_code == 200
        assert cfg.json()["flags"]["WORKFLOW_AUTOMATION_ENABLED"] is True
        assert cfg.json()["limits"]["maxQueuedOrRunningWorkflows"] == 200

        ex = client.post(
            "/api/v1/exams",
            json={"title": "Rollout Exam", "subject": "Toán", "maxScore": 10, "passingScore": 5},
            headers={"Idempotency-Key": "ex-rollout"},
        ).json()
        # Create draft, source, submission + workflow while enabled
        assert client.put(
            f"/api/v1/exams/{ex['id']}/preparation-draft",
            json={"revision": 0, "data": {"examText": "Câu 1 (10 điểm): x", "questions": []}, "base": {}},
            headers={"Idempotency-Key": "draft-rollout"},
        ).status_code == 200
        assert client.post(
            f"/api/v1/exams/{ex['id']}/preparation-sources",
            data={"role": "exam"},
            files={"file": ("de.txt", "Câu 1 (10 điểm): x".encode("utf-8"), "text/plain")},
            headers={"Idempotency-Key": "src-rollout"},
        ).status_code == 201
        sub = upload(client).json()
        wf = client.post(
            f"/api/v1/submissions/{sub['id']}/processing-workflows",
            json={"revision": sub["revision"]},
            headers={"Idempotency-Key": "wf-rollout"},
        )
        assert wf.status_code == 202
        wf_id = wf.json()["workflowId"]
        for _ in range(200):
            if client.get(f"/api/v1/workflows/{wf_id}").json()["status"] == "needs_review":
                break
            time.sleep(0.02)

    shutil.copytree(data_dir, backup_dir)

    # Disable all optional rollout flags on restored copy:
    # Existing history reads & queued jobs remain served, while NEW mutations are rejected!
    monkeypatch.setenv("WORKFLOW_AUTOMATION_ENABLED", "0")
    monkeypatch.setenv("WORKFLOW_DRAFTS_ENABLED", "0")
    monkeypatch.setenv("WORKFLOW_BATCH_ENABLED", "0")
    monkeypatch.setenv("WORKFLOW_MAPPING_PROPOSAL_ENABLED", "0")
    monkeypatch.setenv("WORKFLOW_DOCUMENT_IMPORT_ENABLED", "0")

    with TestClient(create_app(backup_dir, capture=capture, restore=restore)) as restored:
        assert restored.get(f"/api/v1/workflows/{wf_id}").status_code == 200
        assert restored.get(f"/api/v1/exams/{ex['id']}/preparation-draft").status_code == 200
        assert restored.get(f"/api/v1/exams/{ex['id']}/preparation-sources").status_code == 200
        assert restored.get(f"/api/v1/exams/{ex['id']}/gradebook").status_code == 200

        # New workflow/draft/batch/proposal/import creation rejected with 503
        sub2 = upload(restored).json()
        assert restored.post(
            f"/api/v1/submissions/{sub2['id']}/processing-workflows",
            json={"revision": sub2["revision"]},
            headers={"Idempotency-Key": "wf-blocked"},
        ).status_code == 503
        assert restored.put(
            f"/api/v1/exams/{ex['id']}/preparation-draft",
            json={"revision": 1, "data": {"examText": "Mới", "questions": []}, "base": {}},
            headers={"Idempotency-Key": "draft-blocked"},
        ).status_code == 503
        assert restored.post(
            f"/api/v1/exams/{ex['id']}/processing-batches",
            json={"selectAllEligible": True},
            headers={"Idempotency-Key": "batch-blocked"},
        ).status_code == 503
        assert restored.post(
            f"/api/v1/submissions/{sub['id']}/mapping-proposals",
            json={"markdown": "Câu 1: x"},
            headers={"Idempotency-Key": "prop-blocked"},
        ).status_code == 503
        assert restored.post(
            f"/api/v1/exams/{ex['id']}/preparation-sources",
            data={"role": "exam"},
            files={"file": ("de2.txt", b"Test", "text/plain")},
            headers={"Idempotency-Key": "src-blocked"},
        ).status_code == 503
