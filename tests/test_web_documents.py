from fastapi.testclient import TestClient
from src.web_api.app import create_app
from src.exam_pipeline.pipeline import capture_local
from src.llm_correction.full_document import run_full_correction
from tests.test_capture_progress import ScriptedSession
from tests.test_correction_notebooks import ocr_response
from tests.test_web_submissions import upload
from tests.test_web_ocr_jobs import settled


class Provider:
    model = "test-provider"

    def __init__(self):
        self.calls = 0

    def complete_json(self, messages):
        self.calls += 1
        return {"markdown": "Bài đã khôi phục $x=2$.", "review": []}


def services(monkeypatch):
    monkeypatch.setenv("HUNYUAN_OCR_API_URL", "https://example.test/ocr")
    monkeypatch.setenv("HUNYUAN_OCR_API_TOKEN", "test")
    session = ScriptedSession([ocr_response("Trang một."), ocr_response("Trang hai.")])
    provider = Provider()

    def capture(paths, **kwargs):
        return capture_local(paths, **kwargs, session=session)

    def restore(manifest, target, **kwargs):
        return run_full_correction(manifest, target, **kwargs, client=provider)

    return capture, restore, provider


def run_ocr(client):
    saved = upload(client).json()
    reply = client.post(
        f"/api/v1/submissions/{saved['id']}/ocr-runs",
        json={"revision": 1},
        headers={"Idempotency-Key": "ocr"},
    ).json()
    return saved, settled(client, reply["runId"])


def test_restore_approve_publish_map_download_and_old_snapshot_survive_restart(
    tmp_path, monkeypatch
):
    capture, restore, provider = services(monkeypatch)
    with TestClient(create_app(tmp_path, capture=capture, restore=restore)) as client:
        saved, run = run_ocr(client)
        endpoint = f"/api/v1/ocr-runs/{run['id']}/restorations"
        body = {"revision": run["revision"]}
        assert (
            client.post(
                endpoint, json=body, headers={"Idempotency-Key": "restore"}
            ).status_code
            == 202
        )
        done = settled(client, run["id"])
        assert done["restoration"]["status"] == "complete"
        assert done["restoration"]["result"]["status"] == "review_required"
        assert provider.calls == 1
        assert (
            client.post(
                endpoint, json=body, headers={"Idempotency-Key": "restore"}
            ).status_code
            == 202
        )
        assert provider.calls == 1
        review_url = f"/api/v1/ocr-runs/{run['id']}/document-review"
        source_hash = done["restoration"]["sha256"]
        review = {
            "revision": 0,
            "sourceHash": source_hash,
            "markdown": "Người duyệt sửa $x=2$.",
            "approved": True,
        }
        approved = client.put(review_url, json=review)
        assert approved.status_code == 200, approved.text
        snapshot = approved.json()["snapshot"]
        assert client.put(review_url, json=review).status_code == 409
        document = client.get("/api/v1/documents/" + snapshot["id"]).json()
        assert document["markdown"] == review["markdown"]
        download = client.get(snapshot["downloadUrl"])
        assert download.content == review["markdown"].encode()
        assert "attachment" in download.headers["content-disposition"]
        sub = client.get("/api/v1/submissions/" + saved["id"]).json()
        map_url = f"/api/v1/submissions/{saved['id']}/answer-map"
        mapping = {
            "revision": sub["revision"],
            "documentSnapshotId": snapshot["id"],
            "contentHash": snapshot["contentHash"],
            "questionId": "q2",
            "selectorKind": "whole_document",
        }
        assert (
            client.put(
                map_url, json={**mapping, "questionId": "other-exam"}
            ).status_code
            == 422
        )
        assert (
            client.put(map_url, json={**mapping, "contentHash": "0" * 64}).status_code
            == 409
        )
        mapped = client.put(map_url, json=mapping)
        assert mapped.status_code == 200, mapped.text
        assert mapped.json()["answerMap"]["questionId"] == "q2"
        assert client.put(map_url, json=mapping).status_code == 409
        mapping_saved = mapped.json()["answerMap"]
        history_url = "/api/v1/documents/" + snapshot["id"]
        assert client.get(history_url).json()["answerMaps"] == [mapping_saved]
        second = {**review, "revision": 1, "markdown": "Bản mới."}
        published = client.put(review_url, json=second).json()["snapshot"]
        assert published["id"] != snapshot["id"]
        assert (
            client.get("/api/v1/submissions/" + saved["id"]).json()["answerMap"] is None
        )
        assert client.get(history_url).json()["answerMaps"] == [mapping_saved]
        assert (
            client.get("/api/v1/documents/" + published["id"]).json()["answerMaps"]
            == []
        )
        assert (
            client.get(snapshot["downloadUrl"]).content == review["markdown"].encode()
        )
    with TestClient(create_app(tmp_path)) as client:
        assert client.get(history_url).json()["answerMaps"] == [mapping_saved]
        assert (
            client.get("/api/v1/documents/" + snapshot["id"]).json()["contentHash"]
            == snapshot["contentHash"]
        )
        assert (
            client.get("/api/v1/ocr-runs/" + run["id"]).json()["review"]["revision"]
            == 2
        )


def test_changed_raw_source_blocks_restoration_and_no_false_export(
    tmp_path, monkeypatch
):
    capture, restore, provider = services(monkeypatch)
    with TestClient(create_app(tmp_path, capture=capture, restore=restore)) as client:
        _, run = run_ocr(client)
        raw = tmp_path / "runs" / run["id"] / "capture/ocr/page-0001.json"
        raw.write_bytes(raw.read_bytes() + b" ")
        response = client.post(
            f"/api/v1/ocr-runs/{run['id']}/restorations",
            json={"revision": run["revision"]},
            headers={"Idempotency-Key": "bad-source"},
        )
        assert response.status_code == 409, response.text
        assert provider.calls == 0
        assert (
            client.get(
                f"/api/v1/ocr-runs/{run['id']}/exports/1/document.md"
            ).status_code
            == 404
        )
