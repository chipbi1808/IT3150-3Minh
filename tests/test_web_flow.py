"""Real localhost HTTP -> web jobs -> existing stages, with deterministic providers."""

from contextlib import contextmanager
import json
from threading import Thread
from time import monotonic, sleep

import requests
import uvicorn
from src.web_api.app import create_app
from src.exam_pipeline.pipeline import capture_local
from src.llm_correction.full_document import run_full_correction
from tests.test_capture_progress import ScriptedSession, error_response
from tests.test_correction_notebooks import ocr_response
from tests.test_web_submissions import png
from tests.test_web_documents import Provider


@contextmanager
def serving(app):
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=0, log_level="error")
    )
    thread = Thread(target=server.run, daemon=True)
    thread.start()
    try:
        deadline = monotonic() + 5
        while not server.started:
            assert thread.is_alive() and monotonic() < deadline
            sleep(0.01)
        port = server.servers[0].sockets[0].getsockname()[1]
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(10)
        assert not thread.is_alive()


def settled(url, identity):
    deadline = monotonic() + 5
    while monotonic() < deadline:
        value = requests.get(url + "/api/v1/ocr-runs/" + identity, timeout=2).json()
        if value["job"]["status"] != "running":
            return value
        sleep(0.01)
    raise AssertionError("job did not finish")


def test_http_partial_resume_restore_review_download_and_restart(tmp_path, monkeypatch):
    monkeypatch.setenv("HUNYUAN_OCR_API_URL", "https://example.test/ocr")
    monkeypatch.setenv("HUNYUAN_OCR_API_TOKEN", "test")
    session = ScriptedSession(
        [
            ocr_response("Trang một."),
            error_response(502, "MODEL_ERROR"),
            ocr_response("Trang hai."),
        ]
    )
    provider = Provider()

    def capture(paths, **kwargs):
        return capture_local(paths, **kwargs, session=session)

    def restore(manifest, target, **kwargs):
        return run_full_correction(manifest, target, **kwargs, client=provider)

    with serving(create_app(tmp_path, capture=capture, restore=restore)) as url:
        saved = requests.post(
            url + "/api/v1/submissions",
            headers={"Idempotency-Key": "upload"},
            data={
                "metadata": json.dumps(
                    {"examId": "exam-demo", "studentId": "demo", "studentName": "Demo"}
                )
            },
            files=[
                ("images", ("same.png", png(), "image/png")),
                ("images", ("same.png", png(), "image/png")),
            ],
            timeout=3,
        ).json()
        started = requests.post(
            f"{url}/api/v1/submissions/{saved['id']}/ocr-runs",
            headers={"Idempotency-Key": "ocr"},
            json={"revision": 1},
            timeout=3,
        ).json()
        run = settled(url, started["runId"])
        assert run["captureStatus"] == "partial" and len(session.calls) == 2
        requests.post(
            f"{url}/api/v1/ocr-runs/{run['id']}/resumes",
            headers={"Idempotency-Key": "resume"},
            json={"revision": run["revision"], "retryFailed": True},
            timeout=3,
        ).raise_for_status()
        run = settled(url, run["id"])
        assert run["captureStatus"] == "complete" and len(session.calls) == 3
        requests.post(
            f"{url}/api/v1/ocr-runs/{run['id']}/restorations",
            headers={"Idempotency-Key": "restore"},
            json={"revision": run["revision"]},
            timeout=3,
        ).raise_for_status()
        run = settled(url, run["id"])
        assert provider.calls == 1 and run["restoration"]["status"] == "complete"
        approved = requests.put(
            f"{url}/api/v1/ocr-runs/{run['id']}/document-review",
            json={
                "revision": 0,
                "sourceHash": run["restoration"]["sha256"],
                "markdown": "Bản đã duyệt $x=2$.",
                "approved": True,
            },
            timeout=3,
        ).json()
        snapshot = approved["snapshot"]
        assert (
            requests.get(url + snapshot["downloadUrl"], timeout=3).content
            == "Bản đã duyệt $x=2$.".encode()
        )
    with serving(create_app(tmp_path)) as url:
        assert (
            requests.get(url + "/api/v1/documents/" + snapshot["id"], timeout=3).json()[
                "contentHash"
            ]
            == snapshot["contentHash"]
        )
        assert provider.calls == 1
