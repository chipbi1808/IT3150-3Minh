from io import BytesIO
import json
from PIL import Image
from fastapi.testclient import TestClient

from src.web_api.app import create_app


def png():
    output = BytesIO()
    Image.new("RGB", (80, 120), "white").save(output, format="PNG")
    return output.getvalue()


def upload(client, key="upload-1", name="Nguyễn An"):
    return client.post(
        "/api/v1/submissions",
        headers={"Idempotency-Key": key},
        data={
            "metadata": json.dumps(
                {"examId": "exam-demo", "studentId": "001", "studentName": name}
            )
        },
        files=[
            ("images", ("../same.png", png(), "image/png")),
            ("images", ("same.png", png(), "image/png")),
        ],
    )


def test_upload_is_durable_ordered_idempotent_and_serves_original_bytes(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        response = upload(client)
        assert response.status_code == 201, response.text
        saved = response.json()
        assert len(saved["pages"]) == 2
        assert saved["pages"][0]["id"] != saved["pages"][1]["id"]
        assert [p["pageNumber"] for p in saved["pages"]] == [1, 2]
        assert client.get(saved["pages"][0]["imageUrl"]).content == png()
        assert upload(client).json()["id"] == saved["id"]
        assert upload(client, name="Changed").status_code == 422
        assert client.get("/api/v1/submissions/missing").status_code == 404
    with TestClient(create_app(tmp_path)) as client:
        assert (
            client.get("/api/v1/submissions/" + saved["id"]).json()["studentName"]
            == "Nguyễn An"
        )
        assert (
            client.get("/api/v1/exams/exam-demo/submissions").json()["pagination"][
                "totalItems"
            ]
            == 1
        )
        assert len(client.get("/api/v1/exams/exam-demo").json()["questions"]) == 2


def test_upload_rejects_invalid_images_and_cross_origin_mutation(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        response = client.post(
            "/api/v1/submissions",
            headers={"Idempotency-Key": "bad"},
            data={
                "metadata": '{"examId":"exam-demo","studentId":"1","studentName":"A"}'
            },
            files={"images": ("test.png", b"<script>bad</script>", "image/png")},
        )
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "INVALID_IMAGE"
        assert upload(client, key="valid").status_code == 201
        response = client.post(
            "/api/v1/submissions",
            headers={"Origin": "https://evil.example", "Idempotency-Key": "csrf"},
        )
        assert response.status_code == 403
        assert client.get("/api/v1/health").headers["cache-control"] == "no-store"


def test_late_truncated_jpeg_is_rejected_before_any_original_is_saved(tmp_path):
    output = BytesIO()
    Image.new("RGB", (80, 120), "white").save(output, format="JPEG")
    truncated = output.getvalue()[:-5]
    with TestClient(create_app(tmp_path)) as client:
        response = client.post(
            "/api/v1/submissions",
            headers={"Idempotency-Key": "truncated"},
            data={
                "metadata": '{"examId":"exam-demo","studentId":"1","studentName":"A"}'
            },
            files=[
                ("images", ("good.png", png(), "image/png")),
                ("images", ("bad.jpg", truncated, "image/jpeg")),
            ],
        )
        assert response.status_code == 400, response.text
        assert list(tmp_path.glob("submissions/*/originals/*")) == []
