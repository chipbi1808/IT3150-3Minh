"""A bad page must not discard successful OCR responses from the same exam."""

import hashlib
import json
from pathlib import Path

import pytest
import requests

from src.llm_correction import capture
from src.llm_correction.inputs import load_exam
from tests.test_correction_notebooks import ocr_response


class ScriptedSession:
    """Deterministic HTTP boundary; production capture still parses real documents."""

    def __init__(self, outcomes, *, health=None):
        self.outcomes = list(outcomes)
        self.calls = []
        self.health_calls = []
        self.health = health or {"status": "ready", "activity": "idle"}

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    def get(self, url, **kwargs):
        self.health_calls.append((url, kwargs))
        body = self.health.pop(0) if isinstance(self.health, list) else self.health
        response = requests.Response()
        response.status_code = 200 if body.get("status") == "ready" else 503
        response._content = json.dumps(body).encode()
        response._content_consumed = True
        return response


def error_response(status, code):
    response = ocr_response("unused", status=status)
    response._content = json.dumps({"error": {"code": code, "message": "test failure"}}).encode()
    return response


def pipeline_response(text, *, available=True, config_hash="a" * 64):
    response = ocr_response(text)
    document = json.loads(response.content)
    document["pipeline"] = {
        "timings": {}, "artifacts": {"ephemeral": True, "root": None},
        "config_sha256": config_hash,
        "models": {"hunyuan": {"model": "unchanged"},
                   "svtr": {"model_sha256": "b" * 64, "available": available}},
    }
    response._content = json.dumps(document).encode()
    return response


def run_capture(tmp_path, session, *, images=None, **kwargs):
    images = images or {"one.png": b"one", "two.jpg": b"two", "three.png": b"three"}
    return capture.capture_exam_run(
        images, list(images), document_id="exam-001", base_url="https://example.test",
        api_key="private-capture-key", output_dir=tmp_path / "exam", session=session, **kwargs)


def read_progress(report):
    return json.loads(Path(report["progress_path"]).read_text())


def test_second_page_failure_keeps_first_and_attempts_third(tmp_path):
    session = ScriptedSession([ocr_response("one"), error_response(502, "HUNYUAN_FAILED"), ocr_response("three")])
    report = run_capture(tmp_path, session)
    progress = read_progress(report)
    assert report["status"] == "partial"
    assert report["manifest_path"] is None
    assert [row["status"] for row in progress["images"]] == ["succeeded", "failed", "succeeded"]
    assert len(session.calls) == 3
    assert (tmp_path / "exam/ocr/page-0001.json").read_bytes() == ocr_response("one").content
    assert (tmp_path / "exam/ocr/page-0003.json").read_bytes() == ocr_response("three").content
    assert not (tmp_path / "exam/exam-input.json").exists()
    assert any(p.is_file() for p in (tmp_path / "exam/errors").rglob("*"))


def test_success_publishes_complete_manifest_and_response_hashes(tmp_path):
    session = ScriptedSession([ocr_response("one"), ocr_response("two"), ocr_response("three")])
    report = run_capture(tmp_path, session)
    progress = read_progress(report)
    assert report["status"] == "complete"
    assert len(load_exam(report["manifest_path"])["pages"]) == 3
    for index, row in enumerate(progress["images"], 1):
        assert row["index"] == index and row["status"] == "succeeded"
        assert row["attempts"] == 1
        raw = (tmp_path / "exam" / row["source_json"]).read_bytes()
        assert row["response_sha256"] == hashlib.sha256(raw).hexdigest()
    assert progress["images"][0]["image_sha256"] == hashlib.sha256(b"one").hexdigest()
    assert "private-capture-key" not in (tmp_path / "exam/exam-progress.json").read_text()


@pytest.mark.parametrize("body", [b'{"invalid":true}', b'\xff', b'{"x":1,"x":2}'])
def test_malformed_response_is_local_failure_and_preserves_diagnostics(tmp_path, body):
    malformed = ocr_response("unused")
    malformed._content = body
    report = run_capture(tmp_path, ScriptedSession([malformed, ocr_response("two"), ocr_response("three")]))
    assert [row["status"] for row in read_progress(report)["images"]] == ["failed", "succeeded", "succeeded"]
    assert report["manifest_path"] is None
    assert any(p.is_file() for p in (tmp_path / "exam/errors").rglob("*"))


def test_authentication_failure_blocks_remaining_pages_without_deleting_progress(tmp_path):
    session = ScriptedSession([ocr_response("one"), error_response(401, "UNAUTHORIZED")])
    report = run_capture(tmp_path, session)
    rows = read_progress(report)["images"]
    assert report["status"] == "blocked"
    assert rows[0]["status"] == "succeeded" and rows[1]["status"] == "blocked"
    assert rows[2]["attempts"] == 0
    assert len(session.calls) == 2
    assert (tmp_path / "exam/ocr/page-0001.json").exists()


def test_legacy_wrapper_raises_for_partial_but_keeps_committed_pages(tmp_path):
    session = ScriptedSession([ocr_response("one"), error_response(502, "HUNYUAN_FAILED")])
    with pytest.raises(RuntimeError):
        capture.capture_exam({"one.png": b"one", "two.jpg": b"two"}, ["one.png", "two.jpg"],
                             document_id="exam", base_url="https://example.test", api_key="key",
                             output_dir=tmp_path / "exam", session=session)
    assert (tmp_path / "exam/ocr/page-0001.json").is_file()
    assert (tmp_path / "exam/exam-progress.json").is_file()
    assert not (tmp_path / "exam/exam-input.json").exists()


def test_svtr_availability_change_is_degradation_not_a_model_config_change(tmp_path):
    session = ScriptedSession([pipeline_response("one", available=True),
                               pipeline_response("two", available=False),
                               pipeline_response("three", available=False)])
    report = run_capture(tmp_path, session)
    assert report["status"] == "complete"
    assert len(load_exam(report["manifest_path"])["pages"]) == 3


def test_error_response_is_bounded_preserved_and_active_key_redacted(tmp_path):
    response=error_response(502,'HUNYUAN_FAILED')
    response._content=b'{"raw_output":"$\\futureMacro{x}$ private-capture-key"}'
    report=run_capture(tmp_path,ScriptedSession([response,ocr_response('two'),ocr_response('three')]))
    errors=list((tmp_path/'exam/errors').rglob('*.txt'))
    assert errors and 'futureMacro' in errors[0].read_text()
    assert 'private-capture-key' not in errors[0].read_text()
    assert errors[0].stat().st_size <= 65536


def test_storage_failure_blocks_before_sending_another_inference(tmp_path,monkeypatch):
    session=ScriptedSession([ocr_response('one'),ocr_response('two'),ocr_response('three')])
    original=capture.write_bytes_exclusive
    def disk_full(path,data):
        if path.name=='page-0002.json': raise OSError('disk full')
        return original(path,data)
    monkeypatch.setattr(capture,'write_bytes_exclusive',disk_full)
    with pytest.raises(RuntimeError,match='STORAGE'):
        run_capture(tmp_path,session)
    assert len(session.calls)==2
    assert (tmp_path/'exam/ocr/page-0001.json').exists()
    progress=json.loads((tmp_path/'exam/exam-progress.json').read_text())
    assert progress['status']=='blocked'
    assert not (tmp_path/'exam/exam-input.json').exists()


def test_capture_report_identifies_each_image_and_local_failure(tmp_path):
    report=run_capture(tmp_path,ScriptedSession([ocr_response('one'),error_response(502,'HUNYUAN_FAILED'),ocr_response('three')]))
    assert [(row['index'],row['name'],row['status']) for row in report['images']]==[
        (1,'one.png','succeeded'),(2,'two.jpg','failed'),(3,'three.png','succeeded')]
    assert report['images'][1]['error_code']=='OCR_HTTP_502'
    assert all(set(row)=={'index','name','status','attempts','error_code'} for row in report['images'])
