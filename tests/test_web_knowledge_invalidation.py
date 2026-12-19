import hashlib

from fastapi.testclient import TestClient

from src.web_api.app import create_app
from tests.test_web_knowledge_index import make_kb, reference, settled, start


def test_new_reference_invalidates_readiness_and_keeps_old_generation(tmp_path):
    kb = make_kb(tmp_path)
    with TestClient(create_app(tmp_path, knowledge_base_factory=lambda: make_kb(tmp_path))) as client:
        reference(client, b"# Existing source\n\nFirst pinned knowledge source.", key="ref-old")
        first_response = start(client, "build-old")
        first = settled(client, first_response.json()["snapshotId"])
        assert first["status"] == "ready"
        old_collection = "i" + hashlib.sha256(f"exam-demo:{first['id']}".encode()).hexdigest()[:59]
        assert kb._get(old_collection).count() > 0

        reference(client, b"# New source\n\nThis expands the official source set.", key="ref-new")
        changed_exam = client.get("/api/v1/exams/exam-demo").json()
        assert changed_exam["retrievalReady"] is False
        assert changed_exam["currentKnowledgeSnapshotId"] == first["id"]

        second_response = start(client, "build-expanded-source-set")
        second = settled(client, second_response.json()["snapshotId"])
        assert second["status"] == "ready"
        assert second["id"] != first["id"]
        assert client.get(
            f"/api/v1/exams/exam-demo/knowledge-snapshots/{first['id']}"
        ).json()["status"] == "ready"
        assert kb._get(old_collection).count() > 0
        assert (
            client.get("/api/v1/exams/exam-demo").json()["currentKnowledgeSnapshotId"]
            == second["id"]
        )


def test_retry_is_rejected_when_a_failed_snapshot_source_set_changed(tmp_path):
    kb = make_kb(tmp_path)
    with TestClient(create_app(tmp_path, knowledge_base_factory=lambda: kb)) as client:
        bad = reference(client, b"  \n", key="empty", name="empty.md").json()
        first = settled(client, start(client, "build-empty").json()["snapshotId"])
        assert first["status"] == "failed"

        reference(client, b"# New source\n\nA changed source set.", key="new")
        response = client.post(
            f"/api/v1/exams/exam-demo/knowledge-snapshots/{first['id']}/retries",
            headers={"Idempotency-Key": "retry-after-change"},
        )
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "SOURCE_SET_CHANGED"
        assert bad["id"] == first["manifest"]["sources"][0]["materialId"]
