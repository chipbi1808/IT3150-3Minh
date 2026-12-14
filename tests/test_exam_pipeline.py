"""Local image inventory and end-to-end exam orchestration."""

import json
from pathlib import Path

from PIL import Image
import pytest

from src.contracts.io import read_json
from tests.test_capture_progress import ScriptedSession, error_response
from tests.test_correction_notebooks import ocr_response
from tests.test_llm_correction_pipeline import SpellingClient


def images_at(root, names=("first.png", "last.jpg")):
    root.mkdir(parents=True, exist_ok=True)
    paths = []
    for name in names:
        path = root / name
        Image.new("RGB", (24, 32), "white").save(path)
        paths.append(path)
    return paths


def test_capture_local_preserves_explicit_order_and_raw_response_bytes(tmp_path):
    from src.exam_pipeline.pipeline import capture_local
    images = images_at(tmp_path / "images")
    responses = [ocr_response("Trang cuối $x=2$."), ocr_response("Trang đầu.")]
    session = ScriptedSession(responses.copy())
    output = tmp_path / "run"
    report = capture_local(images[::-1], document_id="exam", output_dir=output,
                           ocr_url="https://example.test/ocr", api_key="test", session=session)
    assert report["status"] == "complete"
    assert [c[0] for c in session.calls] == ["https://example.test/ocr"] * 2
    assert [c[1]["files"]["image"][0] for c in session.calls] == ["last.jpg", "first.png"]
    assert [c[1]["files"]["image"][1] for c in session.calls] == [p.read_bytes() for p in images[::-1]]
    assert (output / "ocr/page-0001.json").read_bytes() == responses[0].content
    assert read_json(output / "exam-input.json")["pages"][1]["page_index"] == 2


@pytest.mark.parametrize("kind", ["empty", "missing", "duplicate", "basename", "invalid", "format", "large", "pixels"])
def test_invalid_local_images_never_create_run_or_send_requests(tmp_path, kind):
    from src.exam_pipeline.pipeline import capture_local
    paths = images_at(tmp_path / "images")
    if kind == "empty": paths = []
    elif kind == "missing": paths.append(tmp_path / "missing.png")
    elif kind == "duplicate": paths.append(paths[0])
    elif kind == "basename": paths += images_at(tmp_path / "other", ("first.png",))
    elif kind == "invalid": paths[1].write_bytes(b"not an image")
    elif kind == "format": Image.new("RGB", (8, 8)).save(paths[0], format="JPEG")
    elif kind == "large":
        with paths[1].open("wb") as f: f.truncate(15 * 1024 * 1024 + 1)
    elif kind == "pixels": Image.new("1", (5001, 4000)).save(paths[0])
    session = ScriptedSession([])
    with pytest.raises((ValueError, OSError)):
        capture_local(paths, document_id="exam", output_dir=tmp_path / "run",
                      ocr_url="https://example.test/ocr", api_key="test", session=session)
    assert not session.calls and not (tmp_path / "run").exists()


@pytest.mark.parametrize("url", ["http://remote.test/ocr", "https://user:key@example.test/ocr",
    "https://example.test/ocr?token=key", "https://example.test/other", "https://example.test/ocr#key"])
def test_invalid_endpoint_never_sends_credentials(tmp_path, url):
    from src.exam_pipeline.pipeline import capture_local
    session = ScriptedSession([])
    with pytest.raises(ValueError):
        capture_local(images_at(tmp_path / "images"), document_id="exam", output_dir=tmp_path / "run",
                      ocr_url=url, api_key="test", session=session)
    assert not session.calls


def test_partial_capture_keeps_success_and_has_no_complete_manifest(tmp_path):
    from src.exam_pipeline.pipeline import capture_local
    paths = images_at(tmp_path / "images")
    report = capture_local(paths, document_id="exam", output_dir=tmp_path / "run",
        ocr_url="http://127.0.0.1:8000/ocr", api_key="test",
        session=ScriptedSession([ocr_response("Trang một."), error_response(502, "HUNYUAN_FAILED")]))
    assert report["status"] == "partial"
    assert report["manifest_path"] is None
    assert (tmp_path / "run/ocr/page-0001.json").exists()


def run_at(tmp_path, *, session=None, client=None, **kwargs):
    from src.exam_pipeline.pipeline import run_exam
    paths = images_at(tmp_path / "images")
    kwargs.setdefault("correction_mode", "spans")  # These tests retain legacy guard/fallback coverage.
    return run_exam(paths, document_id="exam", output_dir=tmp_path / "run",
                    ocr_url="https://example.test/ocr", api_key="test", session=session,
                    client=client, **kwargs)


def test_run_exam_corrects_then_exports_one_markdown_and_review_summary(tmp_path):
    responses = [ocr_response("Câu 1. Tính diên tích $x=2$."), ocr_response("Tính diên tích $y=3$.")]
    client = SpellingClient()
    report = run_at(tmp_path, session=ScriptedSession(responses.copy()), client=client)
    run = tmp_path / "run"
    assert report["status"] == "review_required" and report["exit_code"] == 2
    assert (run / "document.md").read_text() == "Câu 1. Tính diện tích $x=2$.\n\nTính diện tích $y=3$."
    assert len(client.calls) == 2
    assert report["artifacts"]["markdown"] == str(run / "document.md")
    assert read_json(run / "run-summary.json") == report
    assert read_json(run / "corrected.json")["pages"][0]["lines"][0]["original"] == "Câu 1. Tính diên tích $x=2$."
    assert [p.read_bytes() for p in sorted((run / "ocr").glob("*.json"))] == [r.content for r in responses]


def test_run_exam_incomplete_ocr_never_calls_correction_or_exports(tmp_path):
    client = SpellingClient()
    report = run_at(tmp_path, session=ScriptedSession([ocr_response("Trang một."),
                  error_response(502, "HUNYUAN_FAILED")]), client=client)
    assert report["status"] == "partial" and report["exit_code"] == 1
    assert not client.calls
    assert not (tmp_path / "run/document.md").exists()
    assert not (tmp_path / "run/corrected.json").exists()
    assert read_json(tmp_path / "run/run-summary.json")["images"][1]["error_code"] == "OCR_HTTP_502"


def test_correction_api_failure_exports_original_with_warning(tmp_path):
    report = run_at(tmp_path, session=ScriptedSession([ocr_response("Tính diên tích $x=2$."),
                   ocr_response("Trang hai.")]), client=SpellingClient(fail_at=1))
    assert report["exit_code"] == 2
    assert "diên" in (tmp_path / "run/document.md").read_text()
    assert "HTTP_429" in report["warning_codes"]


def test_cli_uses_only_cwd_dotenv_without_leaking_keys(tmp_path, monkeypatch, capsys):
    import requests
    from src.exam_pipeline.__main__ import main
    from src.llm_correction.client import ENDPOINT
    paths = images_at(tmp_path / "images")
    (tmp_path / ".env").write_text("HUNYUAN_OCR_API_URL=https://example.test/ocr\n"
        "HUNYUAN_OCR_API_TOKEN=local-${LITERAL}\nDEEPSEEK_API_KEY=deepseek-private\nDEEPSEEK_MODEL=test-model\n")
    monkeypatch.chdir(tmp_path)
    for key in ("HUNYUAN_OCR_API_URL", "HUNYUAN_OCR_API_TOKEN", "DEEPSEEK_API_KEY", "DEEPSEEK_MODEL"):
        monkeypatch.delenv(key, raising=False)
    calls = []
    def post(self, url, **kwargs):
        calls.append(url)
        if url == ENDPOINT:
            assert kwargs["headers"]["Authorization"] == "Bearer deepseek-private"
            assert kwargs["json"]["model"] == "test-model"
            response = ocr_response("unused")
            response._content = json.dumps({"choices": [{"finish_reason": "stop", "message": {
                "role": "assistant", "content": '{"edits":[]}'}}]}).encode()
            return response
        assert url == "https://example.test/ocr"
        assert kwargs["headers"]["Authorization"] == "Bearer local-${LITERAL}"
        assert kwargs["timeout"] == (10, 600)
        return ocr_response("Trang đầu.")
    monkeypatch.setattr(requests.Session, "post", post)
    assert main(["--correction-mode", "spans", "--images", *map(str, paths), "--document-id", "exam",
                 "--output-dir", str(tmp_path / "run")]) == 2
    captured = capsys.readouterr()
    assert "local-${LITERAL}" not in captured.out + captured.err
    assert "deepseek-private" not in captured.out + captured.err
    assert len(calls) == 4
    assert json.loads(captured.out)["artifacts"]["markdown"].endswith("document.md")


def test_resume_complete_run_is_offline_and_does_not_repeat_correction(tmp_path, monkeypatch):
    from src.exam_pipeline.pipeline import run_exam
    paths = images_at(tmp_path / "images")
    first = run_at(tmp_path, session=ScriptedSession([ocr_response("Tính diên tích $x=2$."),
                   ocr_response("Trang hai.")]), client=SpellingClient())
    before = {p: p.read_bytes() for p in (tmp_path / "run").rglob("*") if p.is_file()}
    session = ScriptedSession([])
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    resumed = run_exam(paths, document_id="exam", output_dir=tmp_path / "run", ocr_url="",
                       api_key="", session=session, resume=True)
    assert resumed["status"] == first["status"] and not session.calls
    assert all(p.read_bytes() == b for p, b in before.items())


def test_partial_resume_only_sends_failed_image_then_corrects(tmp_path):
    paths = images_at(tmp_path / "images")
    run_at(tmp_path, session=ScriptedSession([ocr_response("Tính diên tích $x=2$."),
           error_response(502, "HUNYUAN_FAILED")]), client=SpellingClient())
    from src.exam_pipeline.pipeline import run_exam
    session = ScriptedSession([ocr_response("Trang hai.")])
    report = run_exam(paths, document_id="exam", output_dir=tmp_path / "run",
        ocr_url="https://example.test/ocr", api_key="test", session=session,
        client=SpellingClient(), resume=True, retry_failed=True)
    assert report["exit_code"] == 2
    assert [c[1]["files"]["image"][0] for c in session.calls] == ["last.jpg"]


class InterruptedClient:
    model = "test-model"
    def correct(self, records):
        raise KeyboardInterrupt


def test_interrupted_correction_requires_explicit_retry_but_preserves_ocr(tmp_path):
    from src.exam_pipeline.pipeline import run_exam
    paths = images_at(tmp_path / "images")
    with pytest.raises(KeyboardInterrupt):
        run_at(tmp_path, session=ScriptedSession([ocr_response("Tính diên tích."),
               ocr_response("Trang hai.")]), client=InterruptedClient())
    assert (tmp_path / "run/exam-input.json").exists()
    client, session = SpellingClient(), ScriptedSession([])
    with pytest.raises(RuntimeError, match="retry-correction"):
        run_exam(paths, document_id="exam", output_dir=tmp_path / "run", ocr_url="",
                 api_key="", session=session, client=client, resume=True)
    assert not client.calls and not session.calls
    report = run_exam(paths, document_id="exam", output_dir=tmp_path / "run", ocr_url="",
        api_key="", session=session, client=client, resume=True, retry_correction=True)
    assert report["exit_code"] == 2 and len(client.calls) == 2 and not session.calls


@pytest.mark.parametrize("change", ["image", "order", "source", "corrected", "markdown", "summary", "symlink"])
def test_resume_rejects_changed_artifacts_without_network_or_correction(tmp_path, change):
    from src.exam_pipeline.pipeline import run_exam
    paths = images_at(tmp_path / "images")
    run_at(tmp_path, session=ScriptedSession([ocr_response("Tính diên tích."),
           ocr_response("Trang hai.")]), client=SpellingClient())
    root = tmp_path / "run"
    if change == "image": paths[0].write_bytes(paths[1].read_bytes())
    elif change == "order": paths.reverse()
    elif change == "source": (root / "ocr/page-0001.json").write_bytes(ocr_response("Nội dung khác.").content)
    elif change == "corrected":
        doc = read_json(root / "corrected.json")
        doc["pages"][0]["lines"][0]["content"] = "Tính chiều tích."
        (root / "corrected.json").write_text(json.dumps(doc))
    elif change == "markdown": (root / "document.md").write_text("khác")
    elif change == "summary": (root / "run-summary.json").write_text('{"schema_version":1}')
    elif change == "symlink":
        (root / "document.md").rename(tmp_path / "outside.md")
        (root / "document.md").symlink_to(tmp_path / "outside.md")
    session, client = ScriptedSession([]), SpellingClient()
    with pytest.raises((ValueError, RuntimeError, OSError)):
        run_exam(paths, document_id="exam", output_dir=root, ocr_url="https://example.test/ocr",
                 api_key="test", session=session, client=client, resume=True)
    assert not session.calls and not client.calls


def test_published_correction_is_adopted_after_summary_write_interruption(tmp_path, monkeypatch):
    import src.exam_pipeline.pipeline as pipeline
    real = pipeline.run_correction
    def interrupt(*args, **kwargs):
        real(*args, **kwargs)
        raise KeyboardInterrupt
    monkeypatch.setattr(pipeline, "run_correction", interrupt)
    with pytest.raises(KeyboardInterrupt):
        run_at(tmp_path, session=ScriptedSession([ocr_response("Tính diên tích."),
               ocr_response("Trang hai.")]), client=SpellingClient())
    monkeypatch.setattr(pipeline, "run_correction", real)
    client = SpellingClient()
    report = pipeline.run_exam(images_at(tmp_path / "images"), document_id="exam", output_dir=tmp_path / "run",
        ocr_url="", api_key="", session=ScriptedSession([]), client=client, resume=True)
    assert report["exit_code"] == 2 and not client.calls
    assert "diện" in (tmp_path / "run/document.md").read_text()


def test_existing_directory_and_run_lock_protect_unrelated_files(tmp_path):
    from src.exam_pipeline.pipeline import run_exam
    from src.exam_pipeline.state import run_lock
    paths = images_at(tmp_path / "images")
    root = tmp_path / "run"
    with run_lock(root):
        with pytest.raises(RuntimeError, match="BUSY"):
            run_exam(paths, document_id="exam", output_dir=root, ocr_url="https://example.test/ocr",
                     api_key="test", session=ScriptedSession([]), client=SpellingClient())
    root.mkdir()
    (root / "keep.txt").write_text("keep")
    with pytest.raises(FileExistsError):
        run_exam(paths, document_id="exam", output_dir=root, ocr_url="https://example.test/ocr",
                 api_key="test", session=ScriptedSession([]), client=SpellingClient())
    assert list(root.iterdir()) == [root / "keep.txt"]


@pytest.mark.parametrize("status,code,expected_calls", [
    (401, "UNAUTHORIZED", 1), (429, "OCR_BUSY", 3),
    (503, "OCR_RECOVERING", 3), (504, "OCR_JOB_TIMEOUT", 2)])
def test_runner_preserves_existing_http_failure_policy(tmp_path, status, code, expected_calls):
    client = SpellingClient()
    session = ScriptedSession([error_response(status, code), ocr_response("Một."), ocr_response("Hai.")])
    report = run_at(tmp_path, session=session, client=client)
    assert len(session.calls) == expected_calls
    if status in (429, 503):
        assert report["exit_code"] == 2 and (tmp_path / "run/document.md").exists()
    else:
        assert report["exit_code"] == 1 and not client.calls
        assert not (tmp_path / "run/document.md").exists()


def test_runner_timeout_does_not_repeat_unknown_ocr(tmp_path):
    import requests
    session = ScriptedSession([requests.ReadTimeout("test"), ocr_response("Hai.")])
    client = SpellingClient()
    report = run_at(tmp_path, session=session, client=client)
    assert len(session.calls) == 2 and not client.calls
    assert report["images"][0]["status"] == "unknown_outcome"


def test_export_interruption_resumes_without_deepseek_or_ocr(tmp_path, monkeypatch):
    import src.exam_pipeline.pipeline as pipeline
    real = pipeline.export_document
    def fail(*args, **kwargs):
        raise OSError("disk full")
    monkeypatch.setattr(pipeline, "export_document", fail)
    with pytest.raises(OSError):
        run_at(tmp_path, session=ScriptedSession([ocr_response("Một."), ocr_response("Hai.")]), client=SpellingClient())
    root = tmp_path / "run"
    assert read_json(root / "run-summary.json")["status"] == "export_pending"
    before = (root / "corrected.json").read_bytes()
    monkeypatch.setattr(pipeline, "export_document", real)
    client = SpellingClient()
    report = pipeline.run_exam(images_at(tmp_path / "images"), document_id="exam", output_dir=root,
        ocr_url="", api_key="", client=client, resume=True)
    assert report["exit_code"] == 2 and not client.calls
    assert (root / "corrected.json").read_bytes() == before
    assert (root / "document.md").read_text() == "Một.\n\nHai."


def test_orphan_markdown_after_publish_is_adopted_without_overwrite(tmp_path, monkeypatch):
    import src.exam_pipeline.pipeline as pipeline
    real = pipeline.export_document
    def interrupt(*args, **kwargs):
        real(*args, **kwargs)
        raise KeyboardInterrupt
    monkeypatch.setattr(pipeline, "export_document", interrupt)
    with pytest.raises(KeyboardInterrupt):
        run_at(tmp_path, session=ScriptedSession([ocr_response("Một."), ocr_response("Hai.")]), client=SpellingClient())
    monkeypatch.setattr(pipeline, "export_document", lambda *a, **k: pytest.fail("must not overwrite"))
    report = pipeline.run_exam(images_at(tmp_path / "images"), document_id="exam", output_dir=tmp_path / "run",
        ocr_url="", api_key="", client=SpellingClient(), resume=True)
    assert report["exit_code"] == 2


def test_missing_deepseek_key_fails_before_ocr(tmp_path, monkeypatch):
    from src.exam_pipeline.pipeline import run_exam
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    session = ScriptedSession([])
    with pytest.raises(ValueError):
        run_exam(images_at(tmp_path / "images"), document_id="exam", output_dir=tmp_path / "run",
            ocr_url="https://example.test/ocr", api_key="test", session=session)
    assert not session.calls and not (tmp_path / "run").exists()


@pytest.mark.parametrize("flag", ["--retry-failed", "--retry-correction"])
def test_cli_retry_requires_resume_and_errors_do_not_expose_credentials(tmp_path, monkeypatch, capsys, flag):
    from src.exam_pipeline.__main__ import main
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "private-test-key")
    result = main(["--images", *map(str, images_at(tmp_path / "images")), "--document-id", "exam",
                   "--output-dir", str(tmp_path / "run"), flag])
    captured = capsys.readouterr()
    assert result == 1 and "private-test-key" not in captured.out + captured.err
    assert json.loads(captured.err)["error"]["code"] == "EXAM_PIPELINE_FAILED"


def test_cli_http_capture_partial_then_resume_end_to_end(tmp_path, monkeypatch, capsys):
    """Real localhost HTTP/multipart and real provider client with mocked provider transport only."""
    from email.parser import BytesParser
    from email.policy import default
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from threading import Thread
    import requests
    from src.exam_pipeline.__main__ import main
    from src.llm_correction.client import ENDPOINT
    paths = images_at(tmp_path / "images", ("1.png", "2.png", "3.png"))
    seen, provider_calls = [], []
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_json(200, b'{"status":"ready","activity":"idle"}')
        def do_POST(self):
            assert self.path == "/ocr" and self.headers["Authorization"] == "Bearer test-local"
            body = self.rfile.read(int(self.headers["Content-Length"]))
            message = BytesParser(policy=default).parsebytes(
                b"Content-Type: " + self.headers["Content-Type"].encode() + b"\r\n\r\n" + body)
            part = list(message.iter_parts())[0]
            name, content = part.get_filename(), part.get_payload(decode=True)
            assert part.get_param("name", header="content-disposition") == "image"
            assert content == next(p.read_bytes() for p in paths if p.name == name)
            seen.append(name)
            if seen == ["1.png", "2.png"]:
                self.send_json(502, error_response(502, "HUNYUAN_FAILED").content)
            else:
                self.send_json(200, ocr_response(f"Trang {name[0]}. Tính diên tích $x={name[0]}$.").content)
        def send_json(self, code, body):
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        def log_message(self, *args):
            pass
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
    thread.start()
    post = requests.Session.post
    def provider(self, url, **kwargs):
        if url != ENDPOINT:
            return post(self, url, **kwargs)
        records = json.loads(kwargs["json"]["messages"][1]["content"])["lines"]
        provider_calls.append(records)
        edits = [{"span_id": s["span_id"], "replacement": "diện"}
                 for r in records for s in r["spans"] if s["text"] == "diên"]
        response = ocr_response("unused")
        response._content = json.dumps({"choices": [{"finish_reason": "stop", "message": {
            "role": "assistant", "content": json.dumps({"edits": edits})}}]}).encode()
        return response
    monkeypatch.setattr(requests.Session, "post", provider)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HUNYUAN_OCR_API_URL", f"http://127.0.0.1:{server.server_port}/ocr")
    monkeypatch.setenv("HUNYUAN_OCR_API_TOKEN", "test-local")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-provider")
    args = ["--correction-mode", "spans", "--images", *map(str, paths), "--document-id", "exam", "--output-dir", str(tmp_path / "run")]
    try:
        assert main(args) == 1
        assert not provider_calls and seen == ["1.png", "2.png", "3.png"]
        assert main(args + ["--resume", "--retry-failed"]) == 2
        assert seen == ["1.png", "2.png", "3.png", "2.png"] and len(provider_calls) == 3
        assert (tmp_path / "run/document.md").read_text() == "\n\n".join(
            f"Trang {i}. Tính diện tích $x={i}$." for i in range(1, 4))
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_truncated_jpeg_is_rejected_before_capture(tmp_path):
    from src.exam_pipeline.pipeline import capture_local
    paths = images_at(tmp_path / "images")
    paths[1].write_bytes(paths[1].read_bytes()[:-10])
    session = ScriptedSession([])
    with pytest.raises((ValueError, OSError)):
        capture_local(paths, document_id="exam", output_dir=tmp_path / "run",
                      ocr_url="https://example.test/ocr", api_key="test", session=session)
    assert not session.calls


def test_corrupt_partial_summary_fails_before_new_ocr_requests(tmp_path):
    from src.exam_pipeline.pipeline import run_exam
    paths = images_at(tmp_path / "images")
    run_at(tmp_path, session=ScriptedSession([ocr_response("Một."), error_response(502, "HUNYUAN_FAILED")]),
           client=SpellingClient())
    (tmp_path / "run/run-summary.json").write_text('{"schema_version":1}')
    session, client = ScriptedSession([ocr_response("Hai.")]), SpellingClient()
    with pytest.raises(ValueError):
        run_exam(paths, document_id="exam", output_dir=tmp_path / "run", ocr_url="https://example.test/ocr",
            api_key="test", session=session, client=client, resume=True, retry_failed=True)
    assert not session.calls and not client.calls


@pytest.mark.parametrize("field", ["artifacts", "counts", "warning_codes"])
def test_resume_rejects_invalid_summary_structure(tmp_path, field):
    from src.exam_pipeline.pipeline import run_exam
    run_at(tmp_path, session=ScriptedSession([ocr_response("Một."), ocr_response("Hai.")]), client=SpellingClient())
    summary = tmp_path / "run/run-summary.json"
    document = read_json(summary)
    document[field] = "invalid"
    summary.write_text(json.dumps(document))
    with pytest.raises(ValueError):
        run_exam(images_at(tmp_path / "images"), document_id="exam", output_dir=tmp_path / "run",
                 ocr_url="", api_key="", resume=True)


def test_cli_reports_explicit_correction_retry_action(tmp_path, monkeypatch, capsys):
    from src.exam_pipeline.__main__ import main
    with pytest.raises(KeyboardInterrupt):
        run_at(tmp_path, session=ScriptedSession([ocr_response("Tính diên tích."), ocr_response("Trang hai.")]), client=InterruptedClient())
    monkeypatch.chdir(tmp_path)
    args = ["--images", *map(str, images_at(tmp_path / "images")), "--document-id", "exam",
            "--output-dir", str(tmp_path / "run"), "--resume"]
    assert main(args) == 1
    report = json.loads(capsys.readouterr().err)
    assert report["error"]["code"] == "CORRECTION_RETRY_REQUIRED"
    assert "--retry-correction" in report["error"]["message"]


def test_zero_exit_only_for_warning_free_artifacts(tmp_path):
    from src.document_construct import construct_document
    from tests.test_document_construct import line, page
    response = ocr_response("unused")
    document = construct_document([page([line("Đã duyệt.", status="reviewed", final_text="Đã duyệt.")])])
    response._content = json.dumps(document).encode()
    report = run_at(tmp_path, session=ScriptedSession([response, response]), client=SpellingClient())
    assert report["exit_code"] == 0 and report["status"] == "ok" and not report["warning_codes"]


def test_module_cli_help_in_fresh_interpreter_does_not_import_models(tmp_path):
    import subprocess
    import sys
    root = Path(__file__).resolve().parents[1]
    script = f'''
import sys
sys.path.insert(0, {str(root)!r})
class BlockModels:
    def find_spec(self, fullname, *args):
        if fullname.split('.')[0] in {{'torch', 'paddle', 'transformers', 'cv2'}}:
            raise RuntimeError('unexpected model import')
sys.meta_path.insert(0, BlockModels())
from src.exam_pipeline.__main__ import main
main(['--help'])
'''
    result = subprocess.run([sys.executable, "-I", "-c", script], cwd=tmp_path,
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert "--retry-correction" in result.stdout
