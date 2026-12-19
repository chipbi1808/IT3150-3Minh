from threading import Event
import time
from fastapi.testclient import TestClient
from src.web_api.app import create_app
from src.exam_pipeline.pipeline import capture_local
from tests.test_capture_progress import ScriptedSession, error_response
from tests.test_correction_notebooks import ocr_response
from tests.test_web_submissions import upload


def settled(client, identity):
    for _ in range(200):
        value = client.get("/api/v1/ocr-runs/" + identity).json()
        if value["job"]["status"] != "running":
            return value
        time.sleep(0.01)
    raise AssertionError("job did not finish")


def test_real_capture_partial_then_explicit_resume_skips_saved_success(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("HUNYUAN_OCR_API_URL", "https://example.test/ocr")
    monkeypatch.setenv("HUNYUAN_OCR_API_TOKEN", "private-test-key")
    session = ScriptedSession(
        [
            ocr_response("Trang một."),
            error_response(502, "HUNYUAN_FAILED"),
            ocr_response("Trang hai."),
        ]
    )

    def capture(paths, **kwargs):
        return capture_local(paths, **kwargs, session=session)

    with TestClient(create_app(tmp_path, capture=capture)) as client:
        saved = upload(client).json()
        started = client.post(
            f"/api/v1/submissions/{saved['id']}/ocr-runs",
            json={"revision": 1},
            headers={"Idempotency-Key": "ocr-1"},
        )
        assert started.status_code == 202, started.text
        run_id = started.json()["runId"]
        assert settled(client, run_id)["captureStatus"] == "partial"
        replay = client.post(
            f"/api/v1/submissions/{saved['id']}/ocr-runs",
            json={"revision": 1},
            headers={"Idempotency-Key": "ocr-1"},
        )
        assert replay.json()["runId"] == run_id and len(session.calls) == 2
        run = client.get("/api/v1/ocr-runs/" + run_id).json()
        assert (
            len(run["pages"]) == 1
            and run["pages"][0]["lines"][0]["hunyuan"] == "Trang một."
        )
        denied = client.post(
            f"/api/v1/ocr-runs/{run_id}/restorations",
            json={"revision": run["revision"]},
            headers={"Idempotency-Key": "restore-too-early"},
        )
        assert denied.status_code == 409
        resumed = client.post(
            f"/api/v1/ocr-runs/{run_id}/resumes",
            json={"revision": run["revision"], "retryFailed": True},
            headers={"Idempotency-Key": "resume-1"},
        )
        assert resumed.status_code == 202, resumed.text
        done = settled(client, run_id)
        assert done["captureStatus"] == "complete" and len(done["pages"]) == 2
        assert len(session.calls) == 3
        assert done["pages"][0]["lines"][0]["id"] != done["pages"][1]["lines"][0]["id"]
        assert "private-test-key" not in str(done)


def test_busy_claim_rejects_a_second_run_and_restart_requires_explicit_resume(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("HUNYUAN_OCR_API_URL", "https://example.test/ocr")
    monkeypatch.setenv("HUNYUAN_OCR_API_TOKEN", "test")
    entered, release = Event(), Event()

    def capture(paths, **kwargs):
        entered.set()
        assert release.wait(5)
        return capture_local(
            paths,
            **kwargs,
            session=ScriptedSession([ocr_response("One"), ocr_response("Two")]),
        )

    with TestClient(create_app(tmp_path, capture=capture)) as client:
        saved = upload(client).json()
        run = client.post(
            f"/api/v1/submissions/{saved['id']}/ocr-runs",
            json={"revision": 1},
            headers={"Idempotency-Key": "first"},
        ).json()
        assert entered.wait(2)
        try:
            assert (
                client.post(
                    f"/api/v1/submissions/{saved['id']}/ocr-runs",
                    json={"revision": 2},
                    headers={"Idempotency-Key": "second"},
                ).status_code
                == 409
            )
        finally:
            release.set()
        done = settled(client, run["runId"])
    with TestClient(create_app(tmp_path)) as client:
        assert (
            client.get("/api/v1/ocr-runs/" + run["runId"]).json()["captureStatus"]
            == "complete"
        )
        assert done["job"]["status"] == "complete"


def test_opt_in_ocr_continues_to_restoration_without_client_polling(tmp_path, monkeypatch):
    from tests.test_web_documents import services
    capture, restore, provider = services(monkeypatch)
    with TestClient(create_app(tmp_path, capture=capture, restore=restore)) as client:
        sub = upload(client).json()
        body = {'revision': sub['revision'], 'autoRestore': True}
        started = client.post(f"/api/v1/submissions/{sub['id']}/ocr-runs", json=body, headers={'Idempotency-Key': 'auto-one'})
        assert started.status_code == 202
        done = settled(client, started.json()['runId'])
        assert done['captureStatus'] == 'complete'
        assert done['restoration']['status'] == 'complete'
        assert provider.calls == 1
        replay = client.post(f"/api/v1/submissions/{sub['id']}/ocr-runs", json=body, headers={'Idempotency-Key': 'auto-one'})
        assert replay.json()['runId'] == done['id']
        assert provider.calls == 1


def test_automatic_restoration_waits_for_all_pages_and_runs_after_explicit_retry(tmp_path, monkeypatch):
    from src.llm_correction.full_document import run_full_correction
    from tests.test_web_documents import Provider
    monkeypatch.setenv('HUNYUAN_OCR_API_URL', 'https://example.test/ocr')
    monkeypatch.setenv('HUNYUAN_OCR_API_TOKEN', 'test')
    session = ScriptedSession([ocr_response('Một'), error_response(502, 'HUNYUAN_FAILED'), ocr_response('Hai')])
    provider = Provider()
    def capture(paths, **kwargs):
        return capture_local(paths, **kwargs, session=session)
    def restore(manifest, target, **kwargs):
        return run_full_correction(manifest, target, **kwargs, client=provider)
    with TestClient(create_app(tmp_path, capture=capture, restore=restore)) as client:
        sub = upload(client).json()
        started = client.post(f"/api/v1/submissions/{sub['id']}/ocr-runs", json={'revision': sub['revision'], 'autoRestore': True}, headers={'Idempotency-Key': 'auto-partial'}).json()
        partial = settled(client, started['runId'])
        assert partial['captureStatus'] == 'partial'
        assert partial['restoration']['status'] == 'not_started'
        assert provider.calls == 0
        resumed = client.post(f"/api/v1/ocr-runs/{started['runId']}/resumes", json={'revision': partial['revision'], 'retryFailed': True}, headers={'Idempotency-Key': 'retry-partial'})
        assert resumed.status_code == 202
        done = settled(client, started['runId'])
        assert done['restoration']['status'] == 'complete'
        assert provider.calls == 1
        assert len(session.calls) == 3
