"""Exam/PDF increment: real Poppler + pipeline stages, deterministic providers."""

from io import BytesIO
import json

from fastapi.testclient import TestClient
from PIL import Image
import pytest

from src.web_api.app import create_app
from src.web_api import pdf_render
from tests.test_web_documents import services
from tests.test_web_ocr_jobs import settled
from tests.test_web_submissions import upload


def pdf_bytes(page_count=2):
    pages = [Image.new("RGB", (160, 240), (255, 255, 255) if index % 2 == 0 else (80, 80, 80)) for index in range(page_count)]
    output = BytesIO()
    pages[0].save(output, format="PDF", save_all=True, append_images=pages[1:])
    return output.getvalue()


def create_exam(client, key="exam", **fields):
    return client.post("/api/v1/exams", headers={"Idempotency-Key": key}, json={"title": "Kỳ thi Toán", "subject": "Giải tích", "maxScore": 10, "passingScore": 5, **fields})


def upload_pdf(client, exam_id, data=None, key="pdf", name="00123.pdf", **metadata):
    return client.post(f"/api/v1/exams/{exam_id}/pdf-submissions", headers={"Idempotency-Key": key}, data=metadata, files={"file": (name, pdf_bytes() if data is None else data, "application/pdf")})


def rubric(score=10):
    return {"questions": [{"number": 1, "prompt": "Tính tích phân", "maxScore": score, "criteria": [{"id": "c1", "description": "Lập luận đúng", "maxScore": score}]}]}


def material(client, exam_id, kind, data, key="material", name=None):
    return client.post(f"/api/v1/exams/{exam_id}/materials?kind={kind}", headers={"Idempotency-Key": key}, files={"file": (name or ("rubric.json" if kind == "rubric" else "reference.md"), data, "application/octet-stream")})


def test_exam_pdf_ocr_llm_review_and_restart(tmp_path, monkeypatch):
    capture, restore, provider = services(monkeypatch)
    raw_pdf = pdf_bytes()
    with TestClient(create_app(tmp_path, capture=capture, restore=restore)) as client:
        exam = create_exam(client).json()
        assert create_exam(client).json()["id"] == exam["id"]
        ref = material(client, exam["id"], "reference", "Tài liệu tích phân".encode()).json()
        assert ref["status"] == "stored"
        assert client.get(ref["downloadUrl"]).content == "Tài liệu tích phân".encode()
        rule = material(client, exam["id"], "rubric", json.dumps(rubric()).encode(), key="rubric").json()
        current_exam = client.get(f"/api/v1/exams/{exam['id']}").json()
        assert current_exam["questions"][0]["maxScore"] == 10
        assert current_exam["retrievalReady"] is False
        response = upload_pdf(client, exam["id"], raw_pdf)
        assert response.status_code == 201, response.text
        sub = response.json()
        assert sub["studentId"] == "00123"
        assert [page["pageNumber"] for page in sub["pages"]] == [1, 2]
        assert client.get(sub["originalPdf"]["downloadUrl"]).content == raw_pdf
        means = []
        for page in sub["pages"]:
            with Image.open(BytesIO(client.get(page["imageUrl"]).content)) as image:
                assert image.format == "JPEG" and max(image.size) == 2000
                means.append(image.getpixel((100, 100))[0])
        assert means[0] > means[1] + 100  # page order, not only page count
        assert upload_pdf(client, exam["id"], raw_pdf).json()["id"] == sub["id"]
        assert upload_pdf(client, exam["id"], raw_pdf, key="duplicate").status_code == 409
        assert client.get("/api/v1/exams/exam-demo/submissions").json()["data"] == []
        reply = client.post(f"/api/v1/submissions/{sub['id']}/ocr-runs", json={"revision": 1}, headers={"Idempotency-Key": "start"})
        assert reply.status_code == 202, reply.text
        run = settled(client, reply.json()["runId"])
        assert run["captureStatus"] == "complete"
        reply = client.post(f"/api/v1/ocr-runs/{run['id']}/restorations", json={"revision": run["revision"]}, headers={"Idempotency-Key": "restore"})
        assert reply.status_code == 202, reply.text
        run = settled(client, run["id"])
        assert run["restoration"]["status"] == "complete" and provider.calls == 1
        result = run["restoration"]["result"]["markdown"]
        source = tmp_path / run["restoration"]["path"]
        raw_source = source.read_bytes()
        review_url = f"/api/v1/ocr-runs/{run['id']}/document-review"
        body = {"revision": 0, "sourceHash": run["restoration"]["sha256"], "markdown": result + "\n\nĐã đối chiếu.", "approved": False}
        draft = client.put(review_url, json=body)
        assert draft.status_code == 200, draft.text
        body.update(revision=1, approved=True)
        approved = client.put(review_url, json=body)
        assert approved.status_code == 200, approved.text
        snapshot = approved.json()["snapshot"]
        assert snapshot["examRevisionId"] == current_exam["revision"]
        assert client.get(snapshot["downloadUrl"]).content == body["markdown"].encode()
        assert source.read_bytes() == raw_source
    with TestClient(create_app(tmp_path)) as client:
        assert client.get(f"/api/v1/exams/{exam['id']}").json()["questions"] == current_exam["questions"]
        assert len(client.get(f"/api/v1/exams/{exam['id']}/materials").json()["data"]) == 2
        assert client.get(f"/api/v1/documents/{snapshot['id']}").json()["markdown"] == body["markdown"]
        assert provider.calls == 1


@pytest.mark.parametrize("fields", [{"title": " "}, {"passingScore": 11}, {"maxScore": 0}, {"maxScore": -1}, {"subject": ""}])
def test_invalid_exam_rejected(tmp_path, fields):
    with TestClient(create_app(tmp_path)) as client:
        assert create_exam(client, **fields).status_code == 422
        assert len(client.get("/api/v1/exams").json()["data"]) == 1


@pytest.mark.parametrize("data", [b"[]", b"null", b"{", json.dumps(rubric(9)).encode(), json.dumps(rubric(float("inf"))).encode(), json.dumps(rubric(float("nan"))).encode()])
def test_invalid_rubric_does_not_mutate_exam(tmp_path, data):
    with TestClient(create_app(tmp_path)) as client:
        before = client.get("/api/v1/exams/exam-demo").json()
        response = material(client, "exam-demo", "rubric", data)
        assert response.status_code == 422, response.text
        assert client.get("/api/v1/exams/exam-demo").json() == before
        assert client.get("/api/v1/exams/exam-demo/materials").json()["data"] == []


def test_pdf_validation_duplicates_and_exam_isolation(tmp_path):
    raw = pdf_bytes(1)
    with TestClient(create_app(tmp_path)) as client:
        other = create_exam(client).json()["id"]
        assert upload_pdf(client, "missing", raw).status_code == 404
        assert upload_pdf(client, other, b"%PDF-invalid").status_code == 422
        assert upload_pdf(client, other, b"not pdf").status_code == 422
        assert upload_pdf(client, other, pdf_bytes(21)).status_code == 422
        assert client.get(f"/api/v1/exams/{other}/submissions").json()["data"] == []
        assert not list(tmp_path.glob("submissions/*"))
        assert upload_pdf(client, "exam-demo", raw, studentId="001").status_code == 201
        assert upload(client, key="image-duplicate").status_code == 409
        assert upload_pdf(client, other, raw, key="other", studentId="001").status_code == 201
        for identity in ("exam-demo", other):
            assert client.get(f"/api/v1/exams/{identity}/submissions").json()["pagination"]["totalItems"] == 1


def test_material_replay_has_same_public_dto(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        first = material(client, "exam-demo", "reference", b"Reference").json()
        second = material(client, "exam-demo", "reference", b"Reference").json()
        assert second == first
        assert "path" not in second
        assert material(client, "exam-demo", "reference", b"Changed").status_code == 422


def test_pdf_replay_does_not_need_renderer_again(tmp_path, monkeypatch):
    raw = pdf_bytes(1)
    with TestClient(create_app(tmp_path)) as client:
        first = upload_pdf(client, "exam-demo", raw)
        assert first.status_code == 201
        monkeypatch.setattr(pdf_render.shutil, "which", lambda _: None)
        second = upload_pdf(client, "exam-demo", raw)
        assert second.status_code == 201, second.text
        assert first.json()["id"] == second.json()["id"]
