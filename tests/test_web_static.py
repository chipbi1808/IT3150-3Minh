from fastapi.testclient import TestClient
from src.web_api.app import create_app


def test_single_origin_spa_fallback_never_masks_api_or_missing_assets(tmp_path):
    frontend = tmp_path / "frontend"
    frontend.mkdir()
    (frontend / "index.html").write_text("<h1>SPA</h1>")
    with TestClient(create_app(tmp_path / "data", frontend_dist=frontend)) as client:
        assert client.get("/documents/a-run").text == "<h1>SPA</h1>"
        assert client.get("/api/v1/no-such-endpoint").status_code == 404
        assert client.get("/assets/missing.js").status_code == 404
        assert client.get("/api/v1/health").json()["status"] == "ready"


def test_api_errors_are_structured_and_request_body_is_bounded(tmp_path, monkeypatch):
    import src.web_api.app as module

    monkeypatch.setattr(module, "MAX_BODY", 128)
    with TestClient(create_app(tmp_path)) as client:
        missing = client.get("/api/v1/missing")
        assert missing.status_code == 404
        assert missing.json()["error"]["code"] == "NOT_FOUND"
        oversized = client.post("/api/v1/submissions", content=b"x" * 129)
        assert oversized.status_code == 413
        assert oversized.json()["error"]["code"] == "BODY_TOO_LARGE"


def test_unexpected_errors_do_not_expose_internal_text(tmp_path, monkeypatch):
    app = create_app(tmp_path)

    def fail(*args, **kwargs):
        raise RuntimeError("private credential and exam text")

    with TestClient(app, raise_server_exceptions=False) as client:
        monkeypatch.setattr(app.state.store, "list", fail)
        response = client.get("/api/v1/exams/exam-demo/submissions")
        assert response.status_code == 500
        assert response.json()["error"]["code"] == "INTERNAL_ERROR"
        assert "private credential" not in response.text
        assert response.headers["cache-control"] == "no-store"
