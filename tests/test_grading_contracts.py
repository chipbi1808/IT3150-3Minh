import json

from fastapi.testclient import TestClient
import pytest

from src.web_api.app import create_app
from src.web_api.dto import RubricRevision
from src.web_api.exams import ensure_seed_exam
from src.web_api.store import Store


def official_rubric(*, prompt="Tính tích phân", include_ids=True):
    q1 = {
        "number": 1,
        "prompt": prompt,
        "answer": "Nguyên hàm và thay cận đúng.",
        "maxScore": 4,
        "criteria": [
            {"description": "Nêu nguyên hàm đúng", "maxScore": 1.25},
            {"description": "Thay cận và tính kết quả", "maxScore": 2.75},
        ],
    }
    q2 = {
        "number": 2,
        "prompt": "Xét tính liên tục",
        "answer": "Kiểm tra giới hạn hai phía.",
        "maxScore": 6,
        "criteria": [
            {"description": "Tính giới hạn trái", "maxScore": 0.5},
            {"description": "So sánh giới hạn với giá trị hàm", "maxScore": 5.5},
        ],
    }
    if include_ids:
        q1["id"] = "integral"
        q2["id"] = "continuity"
        q1["criteria"][0]["id"] = "I1"
        q1["criteria"][1]["id"] = "I2"
        q2["criteria"][0]["id"] = "L1"
        q2["criteria"][1]["id"] = "L2"
    return {"questions": [q1, q2]}


def upload_rubric(client, data, key="official-rubric"):
    return client.post(
        "/api/v1/exams/exam-demo/materials?kind=rubric",
        headers={"Idempotency-Key": key},
        files={"file": ("official.json", json.dumps(data, ensure_ascii=False).encode(), "application/json")},
    )


def test_upload_publishes_immutable_hashed_rubric_revision(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        uploaded = upload_rubric(client, official_rubric())
        assert uploaded.status_code == 201, uploaded.text
        material = uploaded.json()
        exam = client.get("/api/v1/exams/exam-demo").json()
        revision_id = exam["rubricRevision"]
        revision_response = client.get(f"/api/v1/exams/exam-demo/rubric-revisions/{revision_id}")
        assert revision_response.status_code == 200
        first = revision_response.json()
        assert RubricRevision.model_validate(first)
        assert first["examId"] == "exam-demo"
        assert first["revisionNumber"] == 1
        assert len(first["hash"]) == 64 and exam["rubricRevisionHash"] == first["hash"]
        assert first["sourceMaterialId"] == material["id"]
        assert first["questions"][0]["id"] == "integral"
        assert first["questions"][0]["criteria"][0]["id"] == "I1"
        assert first["questions"][0]["maxScore"] == "4"
        assert first["questions"][0]["criteria"][0]["maxScore"] == "1.25"
        assert first["questions"][0]["answer"] == "Nguyên hàm và thay cận đúng."
        assert first["decimalPolicy"] == {"maxFractionDigits": 4, "rounding": "reject", "sum": "exact"}
        assert "path" not in first and "apiKey" not in first
        assert "path" not in material and "apiKey" not in material
        assert exam["questions"][0]["maxScore"] == 4

        replacement = upload_rubric(client, official_rubric(prompt="Tính tích phân xác định"), key="replacement")
        assert replacement.status_code == 201, replacement.text
        current = client.get("/api/v1/exams/exam-demo").json()
        assert current["rubricRevision"] != revision_id
        assert current["rubricRevisionNumber"] == 2
        assert client.get(f"/api/v1/exams/exam-demo/rubric-revisions/{revision_id}").json() == first
        revisions = client.get("/api/v1/exams/exam-demo/rubric-revisions").json()["data"]
        assert [item["id"] for item in revisions] == [revision_id, current["rubricRevision"]]


def test_generated_question_and_criterion_ids_are_repeatable(tmp_path):
    data = official_rubric(include_ids=False)
    with TestClient(create_app(tmp_path)) as client:
        assert upload_rubric(client, data, "first").status_code == 201
        first_exam = client.get("/api/v1/exams/exam-demo").json()
        first = client.get(f"/api/v1/exams/exam-demo/rubric-revisions/{first_exam['rubricRevision']}").json()
        assert upload_rubric(client, data, "second").status_code == 201
        second_exam = client.get("/api/v1/exams/exam-demo").json()
        second = client.get(f"/api/v1/exams/exam-demo/rubric-revisions/{second_exam['rubricRevision']}").json()
        assert first["questions"][0]["id"] == second["questions"][0]["id"] == "q1"
        first_criterion_id = first["questions"][0]["criteria"][0]["id"]
        assert first_criterion_id == second["questions"][0]["criteria"][0]["id"]
        assert first_criterion_id.startswith("auto-")
        assert first["hash"] == second["hash"]
        assert first["id"] != second["id"]


def test_legacy_validated_rubric_is_snapshotted_without_changing_ocr_artifact(tmp_path):
    store = Store(tmp_path)
    ensure_seed_exam(store)
    artifact = store.path("submissions/legacy/document.md")
    artifact.parent.mkdir(parents=True)
    artifact.write_bytes("Bản OCR đã duyệt".encode())
    original_bytes = artifact.read_bytes()
    legacy_questions = [
        {
            "id": "legacy-q1",
            "number": 1,
            "prompt": "Tính tích phân",
            "maxScore": 10,
            "criteria": [{"id": "legacy-c1", "description": "Lập luận đúng", "maxScore": 10}],
        }
    ]
    with store.transaction() as db:
        exam = store.get(db, "exam-demo", "exam")
        exam.update(questions=legacy_questions, rubricRevision="legacy-rubric-v1", rubricRevisionNumber=1)
        store.save(db, "exam", exam)
        store.save(db, "document-snapshot", {"id": "legacy-snapshot", "path": "submissions/legacy/document.md"})

    ensure_seed_exam(store)
    with store.transaction() as db:
        exam = store.get(db, "exam-demo", "exam")
        revision = store.get(db, exam["rubricRevision"], "rubric-revision")
        snapshot = store.get(db, "legacy-snapshot", "document-snapshot")
    assert revision["revisionNumber"] == 1
    assert revision["questions"][0]["id"] == "legacy-q1"
    assert exam["questions"] == legacy_questions
    assert snapshot["path"] == "submissions/legacy/document.md"
    assert artifact.read_bytes() == original_bytes


def test_rubric_revision_is_exam_scoped_and_errors_use_public_envelope(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        assert upload_rubric(client, official_rubric()).status_code == 201
        revision_id = client.get("/api/v1/exams/exam-demo").json()["rubricRevision"]
        other = client.post(
            "/api/v1/exams",
            headers={"Idempotency-Key": "other-exam"},
            json={"title": "Khác", "subject": "Toán", "maxScore": 10, "passingScore": 5},
        ).json()
        response = client.get(f"/api/v1/exams/{other['id']}/rubric-revisions/{revision_id}")
        assert response.status_code == 404
        assert set(response.json()) == {"error"}
        assert set(response.json()["error"]) == {"code", "message", "requestId"}


@pytest.mark.parametrize("bad_value", ["0.00001", "-0.25", "NaN", "Infinity"])
def test_rubric_decimal_policy_rejects_invalid_scale_or_value(tmp_path, bad_value):
    data = official_rubric()
    raw = json.dumps(data, ensure_ascii=False).replace("1.25", bad_value, 1).encode()
    with TestClient(create_app(tmp_path)) as client:
        before = client.get("/api/v1/exams/exam-demo").json()
        response = client.post(
            "/api/v1/exams/exam-demo/materials?kind=rubric",
            headers={"Idempotency-Key": "official-rubric"},
            files={"file": ("official.json", raw, "application/json")},
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "INVALID_RUBRIC"
        assert client.get("/api/v1/exams/exam-demo").json() == before
        assert client.get("/api/v1/exams/exam-demo/rubric-revisions").json()["data"] == []
