"""Resume verifies the existing run before issuing new inference requests."""

import json
from pathlib import Path
import subprocess
import sys
import time

import pytest

from src.llm_correction import capture
from tests.test_capture_progress import ScriptedSession, error_response, pipeline_response, read_progress, run_capture
from tests.test_correction_notebooks import ocr_response


def test_explicit_resume_retries_failed_page_and_skips_verified_successes(tmp_path):
    run_capture(tmp_path, ScriptedSession([ocr_response("one"), error_response(502, "HUNYUAN_FAILED"), ocr_response("three")]))
    session = ScriptedSession([ocr_response("two")])
    report = run_capture(tmp_path, session, resume=True, retry_failed=True)
    assert report["status"] == "complete"
    assert [call[1]["files"]["image"][0] for call in session.calls] == ["two.jpg"]
    assert [row["attempts"] for row in read_progress(report)["images"]] == [1, 2, 1]


def test_resume_adopts_committed_orphan_response_without_repeating_inference(tmp_path):
    report = run_capture(tmp_path, ScriptedSession([ocr_response("one"), ocr_response("two"), ocr_response("three")]))
    progress = read_progress(report)
    progress["images"][2]["status"] = "running"
    progress["images"][2]["response_sha256"] = None
    Path(report["progress_path"]).write_text(json.dumps(progress))
    Path(report["manifest_path"]).unlink()
    session = ScriptedSession([])
    resumed = run_capture(tmp_path, session, resume=True)
    assert resumed["status"] == "complete" and not session.calls


@pytest.mark.parametrize("change", ["image", "order", "document", "response"])
def test_resume_rejects_changed_identity_or_committed_response_before_network(tmp_path, change):
    run_capture(tmp_path, ScriptedSession([ocr_response("one"), ocr_response("two"), ocr_response("three")]))
    images = {"one.png": b"one", "two.jpg": b"two", "three.png": b"three"}
    order = list(images)
    document_id = "exam-001"
    if change == "image":
        images["two.jpg"] = b"different"
    elif change == "order":
        order.reverse()
    elif change == "document":
        document_id = "another-exam"
    else:
        (tmp_path / "exam/ocr/page-0001.json").write_bytes(ocr_response("tampered").content)
    session = ScriptedSession([])
    with pytest.raises((ValueError, RuntimeError)):
        capture.capture_exam_run(images, order, document_id=document_id, base_url="https://example.test",
                                 api_key="key", output_dir=tmp_path / "exam", session=session, resume=True)
    assert not session.calls


def test_resume_rejects_unowned_directory_without_touching_it(tmp_path):
    target = tmp_path / "exam"
    target.mkdir()
    (target / "keep.txt").write_text("unrelated")
    session = ScriptedSession([])
    with pytest.raises((ValueError, RuntimeError, FileExistsError)):
        run_capture(tmp_path, session, resume=True)
    assert (target / "keep.txt").read_text() == "unrelated" and not session.calls


def test_resume_does_not_accept_success_row_whose_integrity_hash_was_removed(tmp_path):
    report = run_capture(tmp_path, ScriptedSession([ocr_response("one"), ocr_response("two"), ocr_response("three")]))
    progress = read_progress(report)
    progress["images"][0]["response_sha256"] = None
    Path(report["progress_path"]).write_text(json.dumps(progress))
    (tmp_path / "exam/ocr/page-0001.json").write_bytes(ocr_response("tampered").content)
    Path(report["manifest_path"]).unlink()
    session = ScriptedSession([])
    with pytest.raises((ValueError, RuntimeError)):
        run_capture(tmp_path, session, resume=True)
    assert not session.calls


def test_resume_may_continue_when_same_svtr_model_has_become_unavailable(tmp_path):
    run_capture(tmp_path, ScriptedSession([pipeline_response("one"), error_response(502, "HUNYUAN_FAILED"),
                                          pipeline_response("three")]))
    health = {"status": "ready", "activity": "idle", "config_sha256": "a" * 64,
              "models": {"hunyuan": {"model": "unchanged"},
                         "svtr": {"model_sha256": "b" * 64, "available": False}}}
    session = ScriptedSession([pipeline_response("two", available=False)], health=health)
    report = run_capture(tmp_path, session, resume=True, retry_failed=True)
    assert report["status"] == "complete"
    assert [call[1]["files"]["image"][0] for call in session.calls] == ["two.jpg"]


def test_real_capture_process_death_preserves_completed_page_and_marks_inflight_unknown(tmp_path):
    """Kill a real capture owner while its second HTTP boundary is in flight."""
    repo = Path(__file__).resolve().parents[1]
    marker = tmp_path / "second-request-entered"
    script = f'''
import sys, time
from pathlib import Path
sys.path.insert(0, {str(repo)!r})
from src.llm_correction.capture import capture_exam_run
from tests.test_correction_notebooks import ocr_response
class Session:
    count = 0
    def post(self, url, **kwargs):
        self.count += 1
        if self.count == 2:
            Path({str(marker)!r}).write_text("entered")
            time.sleep(60)
        return ocr_response("one")
capture_exam_run({{"one.png": b"one", "two.jpg": b"two", "three.png": b"three"}},
                 ["one.png", "two.jpg", "three.png"], document_id="exam-001",
                 base_url="https://example.test", api_key="key",
                 output_dir={str(tmp_path / 'exam')!r}, session=Session())
'''
    child = subprocess.Popen([sys.executable, "-I", "-c", script], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        deadline = time.monotonic() + 10
        while not marker.exists() and child.poll() is None and time.monotonic() < deadline:
            time.sleep(0.01)
        assert marker.exists(), "capture did not reach the second request"
    finally:
        child.kill()
        _, stderr = child.communicate(timeout=5)
    assert (tmp_path / "exam/ocr/page-0001.json").exists(), stderr.decode()
    session = ScriptedSession([ocr_response("three")])
    report = run_capture(tmp_path, session, resume=True, wait_timeout=0.01)
    assert [row["status"] for row in read_progress(report)["images"]] == ["succeeded", "unknown_outcome", "succeeded"]
    assert [call[1]["files"]["image"][0] for call in session.calls] == ["three.png"]
