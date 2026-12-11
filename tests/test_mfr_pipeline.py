"""Independent formula selection, immutable artifacts and partial failures."""

from hashlib import sha256
from pathlib import Path

from PIL import Image
import pytest

from src.contracts.io import read_json
from src.hunyuan_ocr.artifacts import save_image
from src.mfr.__main__ import main
from src.mfr import pipeline
from src.mfr.preprocessing import prepare_crop
from tests.test_line_classification import body
from tests.test_svtr_pipeline import classified, mutate, page


class FakeMFR:
    def __init__(self, status="ok"):
        self.status, self.calls = status, []

    def describe(self):
        return {"model": "fake-mfr", "device": "cpu"}

    def recognize_bytes(self, data, *, input_path=None):
        self.calls.append(data)
        padded, metadata = prepare_crop(data)
        return {
            "text": "x^2" if self.status in ("ok", "uncertain") else "",
            "confidence": None, "status": self.status,
            "issues": [] if self.status == "ok" else [{"code": "MFR_TEST", "message": self.status}],
            "elapsed_seconds": 0.01, "preprocessing": metadata,
            "model_input": {"path": str(input_path), "sha256": save_image(Path(input_path), padded)},
        }


def test_only_formula_is_opened_and_all_sources_are_immutable(tmp_path):
    manifest, classification = classified(tmp_path, ["Tiếng Việt", "$x$", "Ta có $x$", ""])
    for line in page(tmp_path, classification)["lines"]:
        if line["label"] != "formula":
            (tmp_path / line["crop_path"]).unlink()
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    recognizer = FakeMFR()
    report = pipeline.run_mfr(manifest, tmp_path, "mfr", recognizer=recognizer)
    assert len(recognizer.calls) == 1
    assert report["counts"] == {"recognized": 1, "empty": 0, "uncertain": 0, "skipped": 3, "failed": 0}
    result = page(tmp_path, report)
    assert [p["status"] for p in result["lines"]] == ["skipped", "ok", "skipped", "skipped"]
    enriched = read_json(tmp_path / report["pages"][0]["ocr_path"])
    assert enriched["lines"][1]["hunyuan_content"] == "$x$"
    assert enriched["lines"][1]["mfr"]["text"] == "x^2"
    assert all("hunyuan_content" not in p for p in result["lines"])
    assert all(p.read_bytes() == data for p, data in before.items())
    input_ref = result["lines"][1]["model_input"]
    assert sha256((tmp_path / input_ref["path"]).read_bytes()).hexdigest() == input_ref["sha256"]
    with Image.open(tmp_path / input_ref["path"]) as image:
        assert image.width == image.height
    with pytest.raises(FileExistsError):
        pipeline.run_mfr(manifest, tmp_path, "mfr", recognizer=recognizer)


@pytest.mark.parametrize("status,expected", [
    ("ok", "success"), ("uncertain", "review_required"),
    ("empty_prediction", "review_required"), ("failed", "failed"),
])
def test_prediction_status_and_partial_text(tmp_path, status, expected):
    manifest, _ = classified(tmp_path, ["$x$"])
    report = pipeline.run_mfr(manifest, tmp_path, "mfr", recognizer=FakeMFR(status))
    assert report["status"] == expected
    if status == "uncertain":
        assert page(tmp_path, report)["lines"][0]["text"] == "x^2"


def test_no_formulas_or_no_content_need_no_runtime(tmp_path, monkeypatch):
    manifest, _ = classified(tmp_path, bodies=[body(["text", "Ta có $x$"]), body([])])
    monkeypatch.setattr(pipeline, "MFRRecognizer", lambda *a, **k: pytest.fail("model must not load"))
    report = pipeline.run_mfr(manifest, tmp_path, "mfr", model_dir=tmp_path / "missing")
    assert report["status"] == "success" and report["model"] is None
    assert main(["--classification-manifest", str(manifest), "--artifact-root", str(tmp_path), "--run-id", "cli"]) == 0


@pytest.mark.parametrize("failure", ["hash", "missing", "dimensions"])
def test_bad_crop_fails_only_its_line(tmp_path, failure):
    manifest, classification = classified(tmp_path, ["$x$", "$y$"])
    crop = tmp_path / page(tmp_path, classification)["lines"][0]["crop_path"]
    if failure == "missing":
        crop.unlink()
    elif failure == "hash":
        crop.write_bytes(b"broken")
    else:
        Image.new("RGB", (3, 4)).save(crop)
        mutate(tmp_path, manifest, classification, lambda p: p["lines"][0].update(crop_sha256=sha256(crop.read_bytes()).hexdigest()))
    recognizer = FakeMFR()
    report = pipeline.run_mfr(manifest, tmp_path, "mfr", recognizer=recognizer)
    assert report["status"] == "failed" and len(recognizer.calls) == 1
    assert report["counts"]["failed"] == report["counts"]["recognized"] == 1


def test_bad_sidecar_does_not_block_later_page(tmp_path):
    manifest, classification = classified(tmp_path, bodies=[body(["$x$"]), body(["$y$"])])
    (tmp_path / classification["pages"][0]["sidecar_path"]).write_text("{}")
    report = pipeline.run_mfr(manifest, tmp_path, "mfr", recognizer=FakeMFR())
    assert report["pages"][0]["status"] == "failed" and report["pages"][1]["status"] == "success"


def test_invalid_manifest_does_not_reserve_output(tmp_path):
    manifest = tmp_path / "manifest.json"
    manifest.write_text("{}")
    with pytest.raises(ValueError):
        pipeline.run_mfr(manifest, tmp_path, "bad")
    assert not (tmp_path / "outputs/mfr/bad").exists()


def test_artifact_write_failure_does_not_complete_run(tmp_path, monkeypatch):
    manifest, _ = classified(tmp_path, ["$x$"])
    original = pipeline.write_json_exclusive

    def fail(path, value):
        if path.name == "ocr.json":
            raise OSError("disk full")
        return original(path, value)

    monkeypatch.setattr(pipeline, "write_json_exclusive", fail)
    with pytest.raises(OSError):
        pipeline.run_mfr(manifest, tmp_path, "mfr", recognizer=FakeMFR())
    assert not (tmp_path / "outputs/mfr/mfr/manifest.json").exists()


def test_single_crop_is_snapshotted_and_padded(tmp_path):
    crop = tmp_path / "crop.png"
    Image.new("L", (200, 31), 255).save(crop)
    report = pipeline.run_crop(crop, tmp_path, "mfr", recognizer=FakeMFR())
    assert report["status"] == "success"
    assert (tmp_path / report["source_crop"]["path"]).read_bytes() == crop.read_bytes()
    result = read_json(tmp_path / report["sidecar_path"])
    assert result["preprocessing"]["padding_left_top_right_bottom"] == [0, 84, 0, 85]


def test_model_initialization_error_never_completes_run(tmp_path, capsys):
    crop = tmp_path / "crop.png"
    Image.new("L", (20, 10)).save(crop)
    assert main(["--crop", str(crop), "--model-dir", str(tmp_path / "missing"),
                 "--artifact-root", str(tmp_path), "--run-id", "bad"]) == 1
    assert "failed" in capsys.readouterr().err
    assert not (tmp_path / "outputs/mfr/bad/manifest.json").exists()
