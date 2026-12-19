"""Export actual transport captures and replay per image without any network call."""

import json
from copy import deepcopy
from hashlib import sha256

import pytest
import requests
from PIL import Image

from src.contracts.io import write_json
from src.hunyuan_ocr.__main__ import main
from src.hunyuan_ocr.client import HunyuanOCRClient
from src.hunyuan_ocr.config import APIConfig
from src.hunyuan_ocr.errors import OCRError
from src.hunyuan_ocr.pipeline import run_preprocessed
from src.hunyuan_ocr.recording import RecordedHunyuanOCRClient, export_recording
from src.preprocessing.metadata import process_bundle
from tests.test_hunyuan_integration import api_server, page
from tests.test_preprocessing import profile
from tests.test_preprocessing_geometry import HINT
from tests.test_preprocessing_integration import make_bundle


def online_run(root):
    bundle = make_bundle(root, 2)
    # Distinct inputs must receive distinct responses; include exact UTF-8/whitespace.
    path = root / "p2.png"
    with Image.open(path) as source:
        image = source.copy()
    image.putpixel((0, 0), 0)
    image.save(path)
    bundle["images"][1]["sha256"] = sha256(path.read_bytes()).hexdigest()
    process_bundle(
        bundle,
        root,
        profile(),
        "pre-recording",
        orientation_hints={"p1": HINT, "p2": HINT},
    )
    bodies = [
        '{ "raw_output" : "transcript 1", "lines" : [{"box": [0,0,1000,1000], "text": "  Sai chín tả\\n"}] }\n'.encode(),
        json.dumps(
            {
                "raw_output": "transcript 2",
                "lines": [{"box": [10, 20, 500, 400], "text": "Dòng hai: tiếng Việt"}],
            },
            ensure_ascii=False,
        ).encode(),
    ]
    pre_manifest = root / "outputs/preprocessing/pre-recording/manifest.json"
    with api_server(bodies) as (url, _):
        report = run_preprocessed(
            pre_manifest,
            root,
            HunyuanOCRClient(APIConfig(url, "recording-test-secret", 2)),
            "online-recording",
        )
    return (
        pre_manifest,
        root / "outputs/hunyuan_ocr/online-recording/manifest.json",
        report,
        bodies,
    )


def test_export_and_offline_cli_reproduce_each_images_actual_raw_json_and_crops(
    tmp_path, monkeypatch, capsys
):
    pre, manifest, online, bodies = online_run(tmp_path)
    output = tmp_path / "mocks/capture.json"
    recording = export_recording([manifest], tmp_path, output)
    assert len(recording["responses"]) == 2
    assert "recording-test-secret" not in output.read_text()
    assert [r["response_body_utf8"].encode() for r in recording["responses"]] == bodies
    assert [r["source_pages"][0]["source_path"] for r in recording["responses"]] == [
        "p1.png",
        "p2.png",
    ]

    def unexpected_network(*args, **kwargs):
        pytest.fail("Offline recording must never call requests.post")

    monkeypatch.setattr(requests, "post", unexpected_network)
    monkeypatch.setenv("HUNYUAN_OCR_API_URL", "invalid even if an environment exists")
    code = main(
        [
            "--preprocessing-manifest",
            str(pre),
            "--artifact-root",
            str(tmp_path),
            "--mock-recording",
            str(output),
            "--run-id",
            "offline-recording",
        ]
    )
    offline = json.loads(capsys.readouterr().out)
    assert code == 0 and offline["transport"]["mode"] == "mock_recording"
    assert offline["transport"]["matching"] == "normalized_png_sha256"
    for index, body in enumerate(bodies):
        actual, expected = page(tmp_path, offline, index), page(tmp_path, online, index)
        assert (
            actual["lines"][0]["hunyuan_content"]
            == expected["lines"][0]["hunyuan_content"]
        )
        assert actual["lines"][0]["bbox"] == expected["lines"][0]["bbox"]
        assert actual["lines"][0]["crop_sha256"] == expected["lines"][0]["crop_sha256"]
        assert actual["raw_output"] == expected["raw_output"]
        assert actual["overlay"]["sha256"] == expected["overlay"]["sha256"]
        assert (tmp_path / actual["raw_response"]["path"]).read_bytes() == body


def test_recording_refuses_unknown_image_instead_of_returning_another_pages_text(
    tmp_path,
):
    _, manifest, _, _ = online_run(tmp_path)
    output = tmp_path / "recording.json"
    export_recording([manifest], tmp_path, output)
    client = RecordedHunyuanOCRClient(output)
    with pytest.raises(OCRError) as caught:
        client.recognize(b"another normalized image")
    assert caught.value.code == "MOCK_IMAGE_NOT_RECORDED"


def test_export_verifies_raw_hash_and_does_not_overwrite_existing_recording(tmp_path):
    _, manifest, online, _ = online_run(tmp_path)
    output = tmp_path / "recording.json"
    export_recording([manifest], tmp_path, output)
    with pytest.raises(FileExistsError):
        export_recording([manifest], tmp_path, output)
    raw = tmp_path / page(tmp_path, online)["raw_response"]["path"]
    raw.write_bytes(b"changed capture")
    with pytest.raises(ValueError, match="SHA-256"):
        export_recording([manifest], tmp_path, tmp_path / "tampered.json")
    assert not (tmp_path / "tampered.json").exists()


@pytest.mark.parametrize(
    "change", ["version", "hash", "status", "json", "duplicate", "empty"]
)
def test_invalid_or_modified_recordings_are_rejected(tmp_path, change):
    body = b'{"raw_output":"[]", "lines":[]}'
    record = {
        "recording_format_version": 1,
        "matching": "normalized_png_sha256",
        "responses": [
            {
                "input_image_sha256": "a" * 64,
                "http_status": 200,
                "response_body_utf8": body.decode(),
                "response_sha256": sha256(body).hexdigest(),
            }
        ],
    }
    if change == "version":
        record["recording_format_version"] = True
    elif change == "hash":
        record["responses"][0]["response_sha256"] = "0" * 64
    elif change == "status":
        record["responses"][0]["http_status"] = 500
    elif change == "json":
        record["responses"][0].update(
            response_body_utf8="bad JSON",
            response_sha256=sha256(b"bad JSON").hexdigest(),
        )
    elif change == "duplicate":
        record["responses"].append(deepcopy(record["responses"][0]))
    else:
        record["responses"] = []
    path = tmp_path / "invalid.json"
    write_json(path, record)
    with pytest.raises(ValueError):
        RecordedHunyuanOCRClient(path)


def test_export_only_accepts_remote_manifest(tmp_path):
    path = tmp_path / "mock-manifest.json"
    write_json(path, {"stage": "hunyuan_ocr", "transport": {"mode": "mock_recording"}})
    with pytest.raises(ValueError, match="remote"):
        export_recording([path], tmp_path, tmp_path / "export.json")
