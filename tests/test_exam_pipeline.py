"""Local image inventory and end-to-end exam orchestration."""

import io
import json
from pathlib import Path

from PIL import Image
import pytest

from src.contracts.io import read_json
from tests.test_capture_progress import ScriptedSession, error_response
from tests.test_correction_notebooks import ocr_response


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
