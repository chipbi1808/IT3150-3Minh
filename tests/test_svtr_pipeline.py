"""Selection, provenance, source immutability and failure isolation."""

from hashlib import sha256

import pytest
from PIL import Image

from src.contracts.io import read_json, write_json
from src.line_classification.pipeline import run_classification
from src.svtr import pipeline
from src.svtr.__main__ import main
from tests.test_line_classification import body, ocr_run


class FakeRecognizer:
    def __init__(self, status="ok"):
        self.calls = []
        self.status = status

    def describe(self):
        return {"model": "fake", "device": "cpu"}

    def recognize_bytes(self, data, *, input_path=None):
        self.calls.append(data)
        return {
            "status": self.status, "text": "Tiếng Việt" if self.status == "ok" else "",
            "confidence": 0.9 if self.status == "ok" else None,
            "issues": [], "elapsed_seconds": 0.01,
            "preprocessing": {"vertical_padding_top_bottom": [0, 0]}, "model_input": None,
        }


def classified(root, texts=None, *, bodies=None, review=False):
    source, _ = ocr_run(root, texts, bodies=bodies, review=review)
    report = run_classification(source, root, "classified")
    return root / "outputs/line_classification/classified/manifest.json", report


def page(root, report, index=0):
    return read_json(root / report["pages"][index]["sidecar_path"])


def mutate(root, manifest, report, change, index=0):
    path = root / report["pages"][index]["sidecar_path"]
    data = read_json(path)
    change(data)
    write_json(path, data)
    report["pages"][index]["sidecar_sha256"] = sha256(path.read_bytes()).hexdigest()
    write_json(manifest, report)


def test_text_and_mixed_call_model_and_sources_are_immutable(tmp_path):
    manifest, source = classified(tmp_path, ["", "$x$", "Ta có $x$", "Việt Nam"])
    original = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    # Formula-only crops are never opened: remove them before the run.
    sidecar = page(tmp_path, source)
    for line in sidecar["lines"]:
        if line["label"] == "formula":
            (tmp_path / line["crop_path"]).unlink()
    remaining = {p: b for p, b in original.items() if p.exists()}
    recognizer = FakeRecognizer()
    result = pipeline.run_svtr(manifest, tmp_path, "svtr", recognizer=recognizer)
    assert len(recognizer.calls) == 3
    assert result["counts"] == {"recognized": 3, "empty": 0, "skipped": 1, "failed": 0}
    output = page(tmp_path, result)
    assert [r["status"] for r in output["lines"]] == ["ok", "skipped", "ok", "ok"]
    assert output["lines"][1]["skip_reason"] == "FORMULA_ONLY"
    assert all("hunyuan_content" not in r for r in output["lines"])
    assert all(p.read_bytes() == b for p, b in remaining.items())
    snapshot = tmp_path / result["source_classification"]["snapshot_path"]
    assert snapshot.read_bytes() == manifest.read_bytes()
    assert sha256((tmp_path / result["pages"][0]["sidecar_path"]).read_bytes()).hexdigest() == result["pages"][0]["sidecar_sha256"]
    with pytest.raises(FileExistsError):
        pipeline.run_svtr(manifest, tmp_path, "svtr", recognizer=recognizer)


@pytest.mark.parametrize("failure", ["hash", "missing", "dimensions"])
def test_crop_failure_isolated_to_line(tmp_path, failure):
    manifest, source = classified(tmp_path, ["first", "second"])
    crop = tmp_path / page(tmp_path, source)["lines"][0]["crop_path"]
    if failure == "missing":
        crop.unlink()
    elif failure == "hash":
        crop.write_bytes(b"corrupt")
    else:
        Image.new("L", (10, 10)).save(crop)
        mutate(tmp_path, manifest, source, lambda value: value["lines"][0].update(crop_sha256=sha256(crop.read_bytes()).hexdigest()))
    recognizer = FakeRecognizer()
    result = pipeline.run_svtr(manifest, tmp_path, "svtr", recognizer=recognizer)
    assert result["status"] == "failed" and len(recognizer.calls) == 1
    assert result["counts"]["failed"] == result["counts"]["recognized"] == 1


@pytest.mark.parametrize("tamper", [
    lambda value: value["lines"][0].update(label="unknown"),
    lambda value: value["lines"][0].update(crop_path="../outside.png"),
    lambda value: value["lines"][0].update(reading_order=9),
    lambda value: value.update(run_id="wrong"),
])
def test_invalid_sidecar_fails_page_before_inference(tmp_path, tamper):
    manifest, source = classified(tmp_path, ["text"])
    mutate(tmp_path, manifest, source, tamper)
    recognizer = FakeRecognizer()
    result = pipeline.run_svtr(manifest, tmp_path, "svtr", recognizer=recognizer)
    assert result["status"] == "failed" and not recognizer.calls
    assert page(tmp_path, result)["issues"][-1]["code"] == "SVTR_CLASSIFICATION_INPUT_ERROR"


def test_manifest_rejected_before_reserving_run(tmp_path):
    manifest, source = classified(tmp_path, ["text"])
    source["stage"] = "hunyuan_ocr"
    write_json(manifest, source)
    with pytest.raises(ValueError):
        pipeline.run_svtr(manifest, tmp_path, "svtr")
    assert not (tmp_path / "outputs/svtr/svtr").exists()


def test_formula_only_and_no_content_need_no_model(tmp_path, monkeypatch):
    manifest, _ = classified(tmp_path, bodies=[body(["$x$", "1. $$x$$."]), body([])])
    monkeypatch.setattr(pipeline, "SVTRRecognizer", lambda *_: pytest.fail("must not load model"))
    result = pipeline.run_svtr(manifest, tmp_path, "svtr", model_dir=tmp_path / "missing")
    assert result["model"] is None and result["status"] == "success"
    assert result["counts"]["skipped"] == 2 and page(tmp_path, result, 1)["lines"] == []
    assert main(["--classification-manifest", str(manifest), "--artifact-root", str(tmp_path), "--run-id", "cli"]) == 0


@pytest.mark.parametrize("content,expected", [
    ("Ta có $$x=1$$", "ok"),
    ("$$x=1$$ đúng", "ok"),
    ("$$x$$ và $$y$$", "ok"),
    ("α $$x$$", "ok"),
    ("e\u0302\u0301 $$x$$", "ok"),
    ("(II) $$x$$", "ok"),
    (r"Ta có \(x=1\)", "ok"),
    (r"\[x=1\] đúng", "ok"),
    ("$x=1", "ok"),
    ("Ta có $$x=1", "ok"),
    ("  $$x=1$$  ", "skipped"),
    ("1. $$x=1$$", "skipped"),
    ("$$x=1$$.", "skipped"),
    ("$$x$$ = $$y$$; 2", "skipped"),
    ("$$x$$ $$y$$", "skipped"),
])
def test_letters_outside_math_route_the_whole_crop_to_svtr(tmp_path, content, expected):
    manifest, classification = classified(tmp_path, [content])
    line = page(tmp_path, classification)["lines"][0]
    crop = tmp_path / line["crop_path"]
    crop_bytes = crop.read_bytes()
    if expected == "skipped":
        crop.unlink()
    recognizer = FakeRecognizer()
    result = pipeline.run_svtr(manifest, tmp_path, "svtr", recognizer=recognizer)
    output = page(tmp_path, result)["lines"][0]
    assert output["status"] == expected
    assert recognizer.calls == ([crop_bytes] if expected == "ok" else [])


@pytest.mark.parametrize("prediction_status,expected", [("empty_prediction", "review_required"), ("failed", "failed")])
def test_prediction_status(tmp_path, prediction_status, expected):
    manifest, _ = classified(tmp_path, ["text"])
    result = pipeline.run_svtr(manifest, tmp_path, "svtr", recognizer=FakeRecognizer(prediction_status))
    assert result["status"] == expected


def test_preserves_source_review(tmp_path):
    manifest, _ = classified(tmp_path, ["text"], review=True)
    result = pipeline.run_svtr(manifest, tmp_path, "svtr", recognizer=FakeRecognizer())
    assert result["status"] == "review_required"


def test_bad_sidecar_hash_does_not_block_later_pages(tmp_path):
    manifest, source = classified(tmp_path, bodies=[body(["one"]), body(["two"])])
    (tmp_path / source["pages"][0]["sidecar_path"]).write_text("{}")
    recognizer = FakeRecognizer()
    result = pipeline.run_svtr(manifest, tmp_path, "svtr", recognizer=recognizer)
    assert result["status"] == "failed" and len(recognizer.calls) == 1
    assert result["pages"][1]["status"] == "success"


def test_artifact_write_failure_never_publishes_manifest(tmp_path, monkeypatch):
    manifest, _ = classified(tmp_path, ["text"])
    original = pipeline.write_json_exclusive

    def fail(path, value):
        if path.name == "recognition.json":
            raise OSError("disk full")
        return original(path, value)

    monkeypatch.setattr(pipeline, "write_json_exclusive", fail)
    with pytest.raises(OSError):
        pipeline.run_svtr(manifest, tmp_path, "svtr", recognizer=FakeRecognizer())
    assert not (tmp_path / "outputs/svtr/svtr/manifest.json").exists()
    assert (tmp_path / "outputs/svtr/svtr/failure.json").exists()


def test_single_crop_snapshots_input(tmp_path):
    crop = tmp_path / "crop.png"
    Image.new("L", (50, 20), 255).save(crop)
    result = pipeline.run_crop(crop, tmp_path, "svtr", recognizer=FakeRecognizer())
    assert result["status"] == "success"
    assert (tmp_path / result["source_crop"]["path"]).read_bytes() == crop.read_bytes()


def test_cli_reports_bad_model_without_completion(tmp_path, capsys):
    crop = tmp_path / "crop.png"
    Image.new("L", (50, 20)).save(crop)
    code = main(["--crop", str(crop), "--artifact-root", str(tmp_path), "--model-dir", str(tmp_path / "absent"), "--run-id", "cli"])
    assert code == 1 and "failed" in capsys.readouterr().err
    assert not (tmp_path / "outputs/svtr/cli/manifest.json").exists()


def test_countercheck_inference_failure_is_warning_with_null_and_originals(tmp_path):
    manifest,_=classified(tmp_path,['first','second','$x$'])
    class OneFailure(FakeRecognizer):
        def recognize_bytes(self,data,**kwargs):
            if not self.calls:
                self.calls.append(data)
                raise RuntimeError('model failed')
            return super().recognize_bytes(data,**kwargs)
    result=pipeline.run_svtr(manifest,tmp_path,'svtr',recognizer=OneFailure(),tolerate_region_errors=True)
    enriched=read_json(tmp_path/result['pages'][0]['ocr_path'])
    a,b,c=enriched['lines']
    assert result['status']=='review_required'
    assert a['hunyuan_content']=='first' and a['svtr']['text'] is None
    assert a['svtr']['confidence'] is None and a['svtr']['issues']
    assert b['svtr']['status']=='ok' and c['svtr']['status']=='skipped'


def test_unsupported_device_is_configuration_failure_before_weights():
    from src.svtr.model import SVTRRecognizer
    with pytest.raises(ValueError,match='cpu'):
        SVTRRecognizer('missing',device='cuda')
