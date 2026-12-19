"""Preparation source upload, isolation from RAG/submissions, and idempotency (U21)."""
from fastapi.testclient import TestClient

from src.web_api.app import create_app
from tests.test_exam_source_extraction import _make_scan_pdf, _make_text_pdf


def test_upload_preparation_sources_is_idempotent_isolated_from_rag_and_rejects_scan(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        exam = client.post(
            "/api/v1/exams",
            json={"title": "Nhập đề tài liệu", "subject": "Toán", "maxScore": 10, "passingScore": 5},
            headers={"Idempotency-Key": "prep-src-exam"},
        ).json()
        pdf_bytes = _make_text_pdf(["Câu 1 (10 điểm): Giải phương trình x + 2 = 5."])
        resp = client.post(
            f"/api/v1/exams/{exam['id']}/preparation-sources",
            data={"role": "exam"},
            files={"file": ("de.pdf", pdf_bytes, "application/pdf")},
            headers={"Idempotency-Key": "src-upload-1"},
        )
        assert resp.status_code == 201
        src = resp.json()
        assert src["role"] == "exam"
        assert "Giải phương trình" in src["text"]

        # Retry with same Idempotency-Key returns same resource without duplicating
        replay = client.post(
            f"/api/v1/exams/{exam['id']}/preparation-sources",
            data={"role": "exam"},
            files={"file": ("de.pdf", pdf_bytes, "application/pdf")},
            headers={"Idempotency-Key": "src-upload-1"},
        )
        assert replay.status_code == 201
        assert replay.json()["id"] == src["id"]
        assert len(client.get(f"/api/v1/exams/{exam['id']}/preparation-sources").json()["data"]) == 1

        # Must NOT pollute RAG reference materials or student submissions
        assert client.get(f"/api/v1/exams/{exam['id']}/materials").json()["data"] == []
        assert client.get(f"/api/v1/exams/{exam['id']}/submissions").json()["pagination"]["totalItems"] == 0

        # Scan PDF returns clear error code
        scan_resp = client.post(
            f"/api/v1/exams/{exam['id']}/preparation-sources",
            data={"role": "exam"},
            files={"file": ("scan.pdf", _make_scan_pdf(), "application/pdf")},
            headers={"Idempotency-Key": "src-scan"},
        )
        assert scan_resp.status_code == 422
        assert scan_resp.json()["error"]["code"] == "EXTRACTION_NO_TEXT_SCAN_SUSPECTED"
