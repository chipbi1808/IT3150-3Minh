"""Real preprocessing, filesystem and HTTP integration; no GPU or external API."""

import json
import socket
import threading
from contextlib import contextmanager
from email.parser import BytesParser
from email.policy import default
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from src.contracts.io import read_json
from src.hunyuan_ocr.__main__ import main
from src.hunyuan_ocr.client import HunyuanOCRClient, MockHunyuanOCRClient
from src.hunyuan_ocr.config import APIConfig
from src.hunyuan_ocr.pipeline import run_preprocessed
from src.preprocessing.metadata import process_bundle
from tests.test_preprocessing import profile
from tests.test_preprocessing_geometry import HINT
from tests.test_preprocessing_integration import make_bundle

FIXTURE = Path(__file__).resolve().parents[1] / "examples/hunyuan_response.json"
EMPTY = b'{"raw_output":"[]","lines":[]}'


@contextmanager
def api_server(body=None, status=200, mode="normal"):
    requests = []
    release = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            content = self.rfile.read(int(self.headers["Content-Length"]))
            requests.append((self.path, self.headers, content))
            if mode == "timeout":
                release.wait(2)
                return
            if mode == "disconnect":
                self.connection.shutdown(socket.SHUT_RDWR)
                self.connection.close()
                return
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            if mode in ("body_timeout", "body_disconnect"):
                self.send_header("Content-Length", "200")
            self.end_headers()
            if mode in ("body_timeout", "body_disconnect"):
                self.wfile.write(b'{"raw_output":')
                self.wfile.flush()
                if mode == "body_timeout":
                    release.wait(2)
                else:
                    self.connection.shutdown(socket.SHUT_RDWR)
                    self.connection.close()
                return
            payload = body[len(requests) - 1] if isinstance(body, list) else body
            self.wfile.write(payload if payload is not None else FIXTURE.read_bytes())

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
    )
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/ocr", requests
    finally:
        release.set()
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def prepared(tmp_path, count=1, *, review=False, blank=False, resize=False):
    bundle = make_bundle(tmp_path, count)
    if blank:
        Image.new("L", (360, 240), 255).save(tmp_path / "p1.png")
        bundle["images"][0]["sha256"] = sha256(
            (tmp_path / "p1.png").read_bytes()
        ).hexdigest()
    config = profile()
    if resize:
        config["target_long_edge"] = 180
    process_bundle(
        bundle,
        tmp_path,
        config,
        "pre",
        orientation_hints=None
        if review
        else {f"p{i}": HINT for i in range(1, count + 1)},
    )
    return tmp_path / "outputs/preprocessing/pre/manifest.json"


def page(root, report, index=0):
    return read_json(root / report["pages"][index]["sidecar_path"])


def test_real_http_upload_and_traceable_19_crops_on_resized_preprocessing(tmp_path):
    manifest = prepared(tmp_path, resize=True)
    original = (tmp_path / "p1.png").read_bytes()
    with api_server() as (url, calls):
        config = APIConfig(url, "unit-test-secret", 2)
        report = run_preprocessed(
            manifest, tmp_path, HunyuanOCRClient(config), "remote"
        )
    result = page(tmp_path, report)
    assert (
        report["status"] == result["status"] == "review_required"
    )  # API clipping warning
    assert len(result["lines"]) == 19 and result["content_status"] == "detected"
    assert (
        tmp_path / result["raw_response"]["path"]
    ).read_bytes() == FIXTURE.read_bytes()
    assert result["raw_response"]["sha256"] == sha256(FIXTURE.read_bytes()).hexdigest()
    payload = read_json(FIXTURE)
    assert result["raw_output"] == payload["raw_output"]
    assert [l["hunyuan_content"] for l in result["lines"]] == [
        l["text"] for l in payload["lines"]
    ]
    assert result["original_to_normalized"] == [[0.5, 0, 0], [0, 0.5, 0], [0, 0, 1]]
    input_png = (tmp_path / result["input_image"]["path"]).read_bytes()
    path, headers, content = calls[0]
    assert path == "/ocr" and headers["Authorization"] == "Bearer unit-test-secret"
    message = BytesParser(policy=default).parsebytes(
        b"Content-Type: " + headers["Content-Type"].encode() + b"\r\n\r\n" + content
    )
    parts = list(message.iter_parts())
    assert len(parts) == 1
    assert parts[0].get_param("name", header="Content-Disposition") == "image"
    assert (
        parts[0].get_content_type() == "image/png"
        and parts[0].get_payload(decode=True) == input_png
    )
    with Image.open(BytesIO(input_png)) as image:
        assert image.size == (180, 120)
        for line in result["lines"]:
            crop_data = (tmp_path / line["crop_path"]).read_bytes()
            assert sha256(crop_data).hexdigest() == line["crop_sha256"]
            with Image.open(BytesIO(crop_data)) as crop:
                assert crop.tobytes() == image.crop(line["bbox"]).tobytes()
                x0, y0, x1, y1 = line["bbox"]
                assert crop.size == (x1 - x0, y1 - y0)
        with Image.open(tmp_path / result["overlay"]["path"]) as overlay:
            assert overlay.size == image.size and overlay.mode == "RGB"
            assert overlay.tobytes() != image.convert("RGB").tobytes()
    assert (tmp_path / "p1.png").read_bytes() == original
    assert (tmp_path / result["input_image"]["path"]).read_bytes() == input_png
    directory = tmp_path / "outputs/hunyuan_ocr/remote"
    assert "unit-test-secret" not in "".join(
        p.read_text() for p in directory.rglob("*.json")
    )
    for entry in report["pages"]:
        assert (
            sha256((tmp_path / entry["sidecar_path"]).read_bytes()).hexdigest()
            == entry["sidecar_sha256"]
        )
    assert read_json(directory / "page_0001/response.json")["http_status"] == 200
    with pytest.raises(FileExistsError):
        run_preprocessed(manifest, tmp_path, MockHunyuanOCRClient(FIXTURE), "remote")


@pytest.mark.parametrize(
    "body,status,mode,code",
    [
        (b'{"lines":', 200, "normal", "INVALID_JSON"),
        (b'{"raw_output":"", "lines":"bad"}', 200, "normal", "INVALID_RESPONSE_SCHEMA"),
        (
            b'{"raw_output":"", "lines":[{"box":[1001,0,1200,500],"text":"x"}]}',
            200,
            "normal",
            "INVALID_BBOX",
        ),
        (b"<html>upstream unavailable</html>", 503, "normal", "API_HTTP_ERROR"),
        (b"authentication failed", 401, "normal", "API_HTTP_ERROR"),
        (b"redirect", 307, "normal", "API_HTTP_ERROR"),
        (EMPTY, 200, "timeout", "API_TIMEOUT"),
        (EMPTY, 200, "disconnect", "API_CONNECTION_ERROR"),
        (EMPTY, 200, "body_timeout", "API_TIMEOUT"),
        (EMPTY, 200, "body_disconnect", "API_CONNECTION_ERROR"),
    ],
)
def test_failures_keep_raw_body_when_received_and_never_publish_crops(
    tmp_path, body, status, mode, code
):
    manifest = prepared(tmp_path)
    with api_server(body, status, mode) as (url, _):
        report = run_preprocessed(
            manifest, tmp_path, HunyuanOCRClient(APIConfig(url, "key", 0.08)), "failure"
        )
    result = page(tmp_path, report)
    assert report["status"] == result["status"] == "failed"
    assert result["issues"][0]["code"] == code
    assert result["lines"] == [] and result["overlay"] is None
    if mode == "normal":
        assert (tmp_path / result["raw_response"]["path"]).read_bytes() == body
    else:
        assert result["raw_response"] is None
    response = read_json(
        tmp_path / "outputs/hunyuan_ocr/failure/page_0001/response.json"
    )
    assert response["status"] == ("received" if mode == "normal" else "failed")
    assert response["elapsed_seconds"] >= 0
    assert (tmp_path / "outputs/hunyuan_ocr/failure/manifest.json").exists()
    assert not (tmp_path / "outputs/hunyuan_ocr/failure/page_0001/crops").exists()


def test_failure_of_one_page_does_not_skip_the_next(tmp_path):
    manifest = prepared(tmp_path, count=2)
    with api_server([b"invalid json", EMPTY]) as (url, calls):
        report = run_preprocessed(
            manifest, tmp_path, HunyuanOCRClient(APIConfig(url, "key", 2)), "batch"
        )
    assert len(calls) == 2 and report["status"] == "failed"
    assert [p["status"] for p in report["pages"]] == ["failed", "no_content"]


@pytest.mark.parametrize(
    "blank,review,expected",
    [
        (False, False, "no_content"),
        (False, True, "review_required"),
        (True, False, "review_required"),
    ],
)
def test_no_content_and_blank_image_keep_preprocessing_review(
    tmp_path, blank, review, expected
):
    manifest = prepared(tmp_path, blank=blank, review=review)
    with api_server(EMPTY) as (url, calls):
        report = run_preprocessed(
            manifest, tmp_path, HunyuanOCRClient(APIConfig(url, "key", 2)), "empty"
        )
    result = page(tmp_path, report)
    assert len(calls) == 1  # Uniform pixels do not bypass API or invent an OCR result.
    assert result["status"] == expected and result["content_status"] == "no_content"
    assert result["lines"] == [] and result["raw_output"] == "[]"
    assert (
        list((tmp_path / "outputs/hunyuan_ocr/empty/page_0001/crops").iterdir()) == []
    )
    with (
        Image.open(tmp_path / result["input_image"]["path"]) as source,
        Image.open(tmp_path / result["overlay"]["path"]) as overlay,
    ):
        assert source.convert("RGB").tobytes() == overlay.tobytes()


def test_tampered_image_fails_before_api_and_tampered_bundle_before_reservation(
    tmp_path,
):
    manifest = prepared(tmp_path)
    pre = read_json(manifest)
    source = read_json(tmp_path / pre["pages"][0]["sidecar_path"])["output"]["path"]
    (tmp_path / source).write_bytes(b"changed")
    with api_server() as (url, calls):
        report = run_preprocessed(
            manifest, tmp_path, HunyuanOCRClient(APIConfig(url, "key", 2)), "changed"
        )
    assert (
        calls == []
        and page(tmp_path, report)["issues"][0]["code"] == "ARTIFACT_HASH_MISMATCH"
    )
    (tmp_path / pre["bundle_path"]).write_bytes(b"changed bundle")
    with pytest.raises(ValueError, match="SHA-256"):
        run_preprocessed(
            manifest, tmp_path, MockHunyuanOCRClient(FIXTURE), "bad-bundle"
        )
    assert not (tmp_path / "outputs/hunyuan_ocr/bad-bundle").exists()


def test_preprocessing_failed_page_is_retained_without_calling_api(tmp_path):
    bundle = make_bundle(tmp_path, 2)
    (tmp_path / "p1.png").write_bytes(b"corrupt")
    process_bundle(
        bundle, tmp_path, profile(), "pre", orientation_hints={"p1": HINT, "p2": HINT}
    )
    manifest = tmp_path / "outputs/preprocessing/pre/manifest.json"
    with api_server(EMPTY) as (url, calls):
        report = run_preprocessed(
            manifest, tmp_path, HunyuanOCRClient(APIConfig(url, "key", 2)), "partial"
        )
    assert len(calls) == 1
    assert [p["status"] for p in report["pages"]] == ["failed", "no_content"]
    assert page(tmp_path, report)["issues"][0]["code"] == "PREPROCESSING_FAILED"


def test_incomplete_manifest_is_rejected_before_reserving_ocr_run(tmp_path):
    manifest = prepared(tmp_path)
    data = read_json(manifest)
    del data["pages"][0]["sidecar_sha256"]
    manifest.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="Incomplete preprocessing manifest"):
        run_preprocessed(
            manifest, tmp_path, MockHunyuanOCRClient(FIXTURE), "incomplete"
        )
    assert not (tmp_path / "outputs/hunyuan_ocr/incomplete").exists()


def test_offline_cli_runs_existing_preprocessing_without_credentials(tmp_path, capsys):
    folder = tmp_path / "input"
    folder.mkdir()
    make_bundle(folder)
    code = main(
        [
            "--input-dir",
            str(folder),
            "--artifact-root",
            str(tmp_path),
            "--run-id",
            "offline",
            "--mock-response",
            str(FIXTURE),
        ]
    )
    report = json.loads(capsys.readouterr().out)
    assert code == 2 and report["transport"]["mode"] == "mock"
    assert report["preprocessing_run_id"] == "offline"
    assert len(page(tmp_path, report)["lines"]) == 19
    assert page(tmp_path, report)["preprocessing"]["status"] == "review_required"


def test_remote_cli_loads_dotenv_and_reports_success(tmp_path, capsys, monkeypatch):
    manifest = prepared(tmp_path)
    for name in (
        "HUNYUAN_OCR_API_URL",
        "HUNYUAN_OCR_API_TOKEN",
        "HUNYUAN_OCR_API_TIMEOUT",
        "HUNYUAN_OCR_FILE_FIELD",
    ):
        monkeypatch.delenv(name, raising=False)
    with api_server(EMPTY) as (url, _):
        env = tmp_path / ".env"
        env.write_text(
            f"HUNYUAN_OCR_API_URL={url}\nHUNYUAN_OCR_API_TOKEN=test\nHUNYUAN_OCR_API_TIMEOUT=2\n"
        )
        assert (
            main(
                [
                    "--preprocessing-manifest",
                    str(manifest),
                    "--artifact-root",
                    str(tmp_path),
                    "--env-file",
                    str(env),
                    "--run-id",
                    "env-cli",
                ]
            )
            == 0
        )
    assert json.loads(capsys.readouterr().out)["status"] == "success"


def test_cli_missing_config_and_invalid_run_ids_fail_clearly(tmp_path, capsys):
    assert (
        main(["--input-dir", str(tmp_path), "--env-file", str(tmp_path / "missing")])
        == 1
    )
    assert json.loads(capsys.readouterr().err)["status"] == "failed"
    assert (
        main(
            [
                "--input-dir",
                str(tmp_path),
                "--artifact-root",
                str(tmp_path),
                "--mock-response",
                str(FIXTURE),
                "--run-id",
                "../bad",
            ]
        )
        == 1
    )
    assert json.loads(capsys.readouterr().err)["status"] == "failed"
    assert not (tmp_path / "outputs").exists()
