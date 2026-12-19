"""Only requests confirmed not accepted may be retried automatically."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
import time

import requests

from tests.test_capture_progress import ScriptedSession, error_response, read_progress, run_capture
from tests.test_correction_notebooks import ocr_response


def test_timeout_is_unknown_and_never_automatically_resends_image(tmp_path):
    session = ScriptedSession([requests.ReadTimeout("lost response"), ocr_response("two"), ocr_response("three")])
    report = run_capture(tmp_path, session, wait_timeout=0.01)
    assert [row["status"] for row in read_progress(report)["images"]] == ["unknown_outcome", "succeeded", "succeeded"]
    assert [call[1]["files"]["image"][0] for call in session.calls] == ["one.png", "two.jpg", "three.png"]
    assert session.health_calls and report["manifest_path"] is None


def test_unknown_outcome_blocks_next_image_if_service_never_becomes_idle(tmp_path):
    session = ScriptedSession([requests.ReadTimeout("still executing")], health={"status": "ready", "activity": "busy"})
    report = run_capture(tmp_path, session, wait_timeout=0.01)
    assert report["status"] == "blocked"
    assert read_progress(report)["images"][0]["status"] == "unknown_outcome"
    assert len(session.calls) == 1


def test_busy_rejection_may_retry_after_health_confirms_idle(tmp_path):
    session = ScriptedSession([error_response(429, "OCR_BUSY"), ocr_response("one"), ocr_response("two"), ocr_response("three")])
    report = run_capture(tmp_path, session, wait_timeout=0.1)
    assert report["status"] == "complete"
    assert read_progress(report)["images"][0]["attempts"] == 2
    assert session.health_calls


def test_generic_503_does_not_infer_that_inference_was_never_accepted(tmp_path):
    session = ScriptedSession([error_response(503, "UPSTREAM_UNAVAILABLE"), ocr_response("two"), ocr_response("three")])
    report = run_capture(tmp_path, session, wait_timeout=0.01)
    assert [call[1]["files"]["image"][0] for call in session.calls] == ["one.png", "two.jpg", "three.png"]
    assert read_progress(report)["images"][0]["status"] in ("failed", "unknown_outcome")


def test_recovering_rejection_has_one_total_wait_budget(tmp_path):
    session = ScriptedSession([error_response(503, "OCR_RECOVERING")] * 100,
                              health={"status": "not_ready", "activity": "recovering"})
    report = run_capture(tmp_path, session, wait_timeout=0.01)
    assert report["status"] == "blocked"
    assert len(session.calls) == 1
    assert all(row["attempts"] == 0 for row in read_progress(report)["images"][1:])


def test_health_slow_stream_cannot_extend_the_total_idle_wait_budget():
    """Socket read timeout alone resets when each new byte arrives in time."""
    from src.llm_correction.capture_transport import wait_idle

    class SlowHealth(BaseHTTPRequestHandler):
        def do_GET(self):
            body = b'{"status":"ready","activity":"idle"}'
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                for byte in body:
                    self.wfile.write(bytes([byte]))
                    self.wfile.flush()
                    time.sleep(0.01)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), SlowHealth)
    thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
    thread.start()
    session = requests.Session()
    session.trust_env = False
    try:
        start = time.monotonic()
        result = wait_idle(session, f"http://127.0.0.1:{server.server_port}", "key", start + 0.05)
        elapsed = time.monotonic() - start
        assert result is False
        assert elapsed < 0.2
    finally:
        session.close()
        server.shutdown()
        server.server_close()
        thread.join(timeout=1)
