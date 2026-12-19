"""Tests for cascading exam deletion endpoint."""

import json

from fastapi.testclient import TestClient

from src.web_api.app import create_app
from src.web_api.store import Store
from tests.test_web_submissions import png


def test_delete_exam_cascades_resources_and_files(tmp_path):
    app = create_app(tmp_path)
    with TestClient(app) as client:
        created = client.post(
            "/api/v1/exams",
            json={
                "title": "Kì thi cần xoá",
                "subject": "Giải tích",
                "maxScore": 10,
                "passingScore": 5,
            },
            headers={"Idempotency-Key": "create-del-exam"},
        )
        assert created.status_code == 201
        exam_id = created.json()["id"]

        material = client.post(
            f"/api/v1/exams/{exam_id}/materials?kind=reference",
            files={"file": ("notes.md", b"# Notes\n", "text/markdown")},
            headers={"Idempotency-Key": "mat-del-exam"},
        )
        assert material.status_code == 201

        submission = client.post(
            "/api/v1/submissions",
            data={
                "metadata": json.dumps({
                    "examId": exam_id,
                    "studentId": "20240001",
                    "studentName": "Nguyen Van A",
                })
            },
            files=[("images", ("page1.png", png(), "image/png"))],
            headers={"Idempotency-Key": "sub-del-exam"},
        )
        assert submission.status_code == 201
        sub_id = submission.json()["id"]

        assert (tmp_path / "exams" / exam_id).exists()
        assert (tmp_path / "submissions" / sub_id).exists()

        deleted = client.delete(f"/api/v1/exams/{exam_id}")
        assert deleted.status_code == 200
        assert deleted.json() == {"deleted": True, "examId": exam_id}

        assert client.get(f"/api/v1/exams/{exam_id}").status_code == 404
        assert client.get(f"/api/v1/submissions/{sub_id}").status_code == 404
        exam_ids = [item["id"] for item in client.get("/api/v1/exams").json()["data"]]
        assert exam_id not in exam_ids
        assert not (tmp_path / "exams" / exam_id).exists()
        assert not (tmp_path / "submissions" / sub_id).exists()


def test_delete_missing_exam_returns_404(tmp_path):
    app = create_app(tmp_path)
    with TestClient(app) as client:
        response = client.delete("/api/v1/exams/does-not-exist")
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "NOT_FOUND"


def test_delete_exam_with_running_job_returns_409(tmp_path):
    app = create_app(tmp_path)
    with TestClient(app) as client:
        created = client.post(
            "/api/v1/exams",
            json={
                "title": "Kì thi đang chạy",
                "subject": "Vật lý",
                "maxScore": 10,
                "passingScore": 5,
            },
            headers={"Idempotency-Key": "create-busy-exam"},
        )
        assert created.status_code == 201
        exam_id = created.json()["id"]

        store = Store(tmp_path)
        with store.transaction() as db:
            store.save(
                db,
                "knowledge-snapshot",
                {
                    "id": "snap-running-1",
                    "examId": exam_id,
                    "job": {"status": "running"},
                },
            )

        response = client.delete(f"/api/v1/exams/{exam_id}")
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "JOB_BUSY"
        assert client.get(f"/api/v1/exams/{exam_id}").status_code == 200
