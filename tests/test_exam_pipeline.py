"""Local image inventory and end-to-end exam orchestration."""

import io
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
    assert main(["--images", *map(str, paths), "--document-id", "exam",
                 "--output-dir", str(tmp_path / "run")]) == 2
    captured = capsys.readouterr()
    assert "local-${LITERAL}" not in captured.out + captured.err
    assert "deepseek-private" not in captured.out + captured.err
    assert len(calls) == 4
    assert json.loads(captured.out)["artifacts"]["markdown"].endswith("document.md")
