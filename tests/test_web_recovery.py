from fastapi.testclient import TestClient
from src.web_api.app import create_app
from tests.test_web_documents import services, run_ocr
from tests.test_web_ocr_jobs import settled


def test_restart_adopts_complete_capture_before_web_job_commit(tmp_path, monkeypatch):
    capture, restore, _ = services(monkeypatch)
    app = create_app(tmp_path, capture=capture, restore=restore)
    with TestClient(app) as client:
        _, run = run_ocr(client)
        with app.state.store.transaction() as db:
            saved = app.state.store.get(db, run["id"], "run")
            saved.update(captureStatus="pending", sourceFingerprint=None)
            saved["job"]["status"] = "running"
            sub = app.state.store.get(db, saved["submissionId"], "submission")
            sub["status"] = "OCR_PROCESSING"
            app.state.store.save(db, "submission", sub)
            app.state.store.save(db, "run", saved)
    with TestClient(create_app(tmp_path, restore=restore)) as client:
        recovered = client.get("/api/v1/ocr-runs/" + run["id"]).json()
        assert recovered["job"]["status"] == "complete"
        assert recovered["sourceFingerprint"]
        assert (
            client.get("/api/v1/submissions/" + recovered["submissionId"]).json()[
                "status"
            ]
            == "OCR_NEEDS_REVIEW"
        )
        assert (
            client.post(
                f"/api/v1/ocr-runs/{run['id']}/restorations",
                json={"revision": recovered["revision"]},
                headers={"Idempotency-Key": "restore"},
            ).status_code
            == 202
        )
        assert settled(client, run["id"])["restoration"]["status"] == "complete"


def test_restart_adopts_restoration_published_before_web_commit_without_new_provider_call(
    tmp_path, monkeypatch
):
    capture, restore, provider = services(monkeypatch)
    app = create_app(tmp_path, capture=capture, restore=restore)
    with TestClient(app) as client:
        _, run = run_ocr(client)
        client.post(
            f"/api/v1/ocr-runs/{run['id']}/restorations",
            json={"revision": run["revision"]},
            headers={"Idempotency-Key": "restore"},
        )
        assert settled(client, run["id"])["restoration"]["status"] == "complete"
        with app.state.store.transaction() as db:
            saved = app.state.store.get(db, run["id"], "run")
            saved["restoration"] = {"status": "running", "attempt": 1}
            saved["job"].update(type="restoration", status="running")
            app.state.store.save(db, "run", saved)
    with TestClient(create_app(tmp_path, restore=restore)) as client:
        recovered = client.get("/api/v1/ocr-runs/" + run["id"]).json()
        assert recovered["restoration"]["status"] == "complete"
        assert recovered["job"]["status"] == "complete"
        assert provider.calls == 1


def test_interrupted_provider_is_not_repeated_without_explicit_retry(
    tmp_path, monkeypatch
):
    capture, _, _ = services(monkeypatch)
    calls = []

    def unavailable(*args, **kwargs):
        calls.append(1)
        raise TimeoutError("unknown provider outcome")

    with TestClient(
        create_app(tmp_path, capture=capture, restore=unavailable)
    ) as client:
        _, run = run_ocr(client)
        endpoint = f"/api/v1/ocr-runs/{run['id']}/restorations"
        client.post(
            endpoint,
            json={"revision": run["revision"]},
            headers={"Idempotency-Key": "restore"},
        )
        failed = settled(client, run["id"])
        assert failed["restoration"]["status"] == "unknown_outcome"
        assert (
            client.post(
                endpoint,
                json={"revision": failed["revision"]},
                headers={"Idempotency-Key": "retry"},
            ).status_code
            == 409
        )
        assert len(calls) == 1
