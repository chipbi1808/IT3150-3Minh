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
