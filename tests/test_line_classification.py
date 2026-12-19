"""Delimiter semantics, immutable artifacts, failure isolation and offline CLI."""

import json
from copy import deepcopy
from hashlib import sha256
from pathlib import Path

import pytest
import requests

from src.contracts.io import read_json, write_json
from src.hunyuan_ocr.client import APIResponse
from src.hunyuan_ocr.pipeline import run_preprocessed
from src.line_classification import classify_content
from src.line_classification.__main__ import main
from src.line_classification.pipeline import run_classification
from tests.test_hunyuan_integration import prepared


@pytest.mark.parametrize("content,label,status", [
    ("", "text", "absent"),
    (" \t\n", "text", "absent"),
    ("...", "text", "absent"),
    ("  tiếng Việt\t\n", "text", "absent"),
    ("x^2+2x=0", "text", "absent"),
    (r"\frac{a}{b} ≤ 2", "text", "absent"),
    ("1930 - 1931, 10/12/2026", "text", "absent"),
    ("1. a) (II) + -", "text", "absent"),
    (r"Giá \$5 và \$10", "text", "absent"),
    (r"\\(x\\)", "text", "absent"),
    ("$x=1$", "formula", "valid"),
    (" \t$x=1$\n", "formula", "valid"),
    ("$$x=1$$", "formula", "valid"),
    (r"\(x=1\)", "formula", "valid"),
    (r"\[x=1\]", "formula", "valid"),
    (r"$x$ \(y\) $$z$$ \[t\]", "formula", "valid"),
    (r"$x+\$1$", "formula", "valid"),
    ("$x=1$.", "formula", "valid"),
    ("1. $x=1$", "formula", "valid"),
    ("$x$ = $y$; 2", "formula", "valid"),
    ("$$x=1$$, 2.", "formula", "valid"),
    (r"\(x=1\).", "formula", "valid"),
    (r"\[x=1\];", "formula", "valid"),
    (r"$ a\overrightarrow{MA}+b\overrightarrow{MB}=\overrightarrow{0} $.", "formula", "valid"),
    ("(II) $x=1$", "mixed", "valid"),
    ("Ta có $x=1$", "mixed", "valid"),
    ("$x$ đ", "mixed", "valid"),
    ("α $x$", "mixed", "valid"),
    ("$x$ e\u0302\u0301 $y$", "mixed", "valid"),
    ("$x$, $y$", "formula", "valid"),
    (r"\\$x$", "formula", "valid"),
    ("$x=1", "mixed", "invalid"),
    (r"\(x", "mixed", "invalid"),
    (r"x\)", "mixed", "invalid"),
    (r"\[x\)", "mixed", "invalid"),
    (r"\(x\]", "mixed", "invalid"),
    (r"$\(x\)$", "mixed", "invalid"),
    (r"\(\[x\]\)", "mixed", "invalid"),
    ("$$x$", "mixed", "invalid"),
    ("$x$$", "mixed", "invalid"),
    ("$$$$", "mixed", "invalid"),
    ("$ $", "mixed", "invalid"),
    (r"\( \)", "mixed", "invalid"),
    (r"\[ \]", "mixed", "invalid"),
    ("$x$ và $", "mixed", "invalid"),
    ("$x$ $ $", "mixed", "invalid"),
    (r"\$x$", "mixed", "invalid"),
    (r"\\\(x\)", "formula", "valid"),
])
def test_content_classification(content, label, status):
    result = classify_content(content)
    assert result["label"] == label
    metadata = result["classification"]
    assert metadata["method"] == "rule_based" and metadata["rules_version"] == "2"
    assert metadata["delimiter_status"] == status
    assert bool(metadata["warnings"]) == (status == "invalid")
    assert metadata["reason_codes"]
    assert result == classify_content(content)


@pytest.mark.parametrize("content,reason", [
    ("$x", "UNCLOSED_DELIMITER"),
    (r"x\]", "UNEXPECTED_CLOSING_DELIMITER"),
    (r"\(x\]", "MISMATCHED_DELIMITER"),
    (r"$\(x\)$", "NESTED_DELIMITER"),
    ("$ $", "EMPTY_MATH_REGION"),
])
def test_invalid_delimiter_reason(content, reason):
    result = classify_content(content)
    assert result["classification"]["warnings"] == [reason]


@pytest.mark.parametrize("value", [None, 123, [], {}])
def test_rejects_non_string_content(value):
    with pytest.raises(ValueError, match="string"):
        classify_content(value)


class FixtureClient:
    def __init__(self, bodies):
        self.bodies = iter(bodies)

    def describe(self):
        return {"mode": "mock"}

    def recognize(self, data):
        return APIResponse(body=next(self.bodies), status_code=200, elapsed_seconds=0.0)


def body(texts):
    return json.dumps({
        "raw_output": "opaque: $not parsed",
        "lines": [{"box": [10, 20, 900, 200], "text": text} for text in texts],
    }, ensure_ascii=False).encode()


def ocr_run(root, texts=None, *, bodies=None, review=False):
    if bodies is None:
        bodies = [body(texts if texts is not None else ["$x=1$", "x^2+2x=0", "$x$.", "$x"])]
    pre = prepared(root, count=len(bodies), review=review)
    report = run_preprocessed(pre, root, FixtureClient(bodies), "ocr")
    return root / "outputs/hunyuan_ocr/ocr/manifest.json", report


def sidecar(root, report, index=0):
    return read_json(root / report["pages"][index]["sidecar_path"])


def mutate_page(root, manifest_path, report, mutate, index=0):
    path = root / report["pages"][index]["sidecar_path"]
    source = read_json(path)
    mutate(source)
    write_json(path, source)
    report["pages"][index]["sidecar_sha256"] = sha256(path.read_bytes()).hexdigest()
    write_json(manifest_path, report)


def test_pipeline_adds_only_metadata_and_never_modifies_source(tmp_path):
    manifest, ocr = ocr_run(tmp_path, ["  tiếng Việt\t\n", "$x=1$", "x^2+2x=0", "$x$.", "$x"])
    before = {path: path.read_bytes() for path in tmp_path.rglob("*") if path.is_file()}
    source = sidecar(tmp_path, ocr)
    report = run_classification(manifest, tmp_path, "classified")
    output = sidecar(tmp_path, report)
    assert report["status"] == output["status"] == "success"
    assert report["rules_version"] == "2"
    assert report["label_counts"] == {"text": 2, "formula": 2, "mixed": 1}
    assert output["label_counts"] == report["label_counts"]
    assert output["source_ocr"]["run_id"] == "ocr"
    for original, classified in zip(source["lines"], output["lines"]):
        preserved = deepcopy(classified)
        del preserved["label"], preserved["classification"]
        assert preserved == original
        assert classified["hunyuan_content"].encode() == original["hunyuan_content"].encode()
    assert "secondary_model" not in output["lines"][0]
    assert "final_content" not in output["lines"][0]
    snapshot = tmp_path / report["source_ocr"]["snapshot_path"]
    assert snapshot.read_bytes() == manifest.read_bytes()
    assert sha256(snapshot.read_bytes()).hexdigest() == report["source_ocr"]["manifest_sha256"]
    for entry in report["pages"]:
        digest = sha256((tmp_path / entry["sidecar_path"]).read_bytes()).hexdigest()
        assert digest == entry["sidecar_sha256"]
    assert all(path.read_bytes() == data for path, data in before.items())
    with pytest.raises(FileExistsError):
        run_classification(manifest, tmp_path, "classified")
    again = run_classification(manifest, tmp_path, "classified-again")
    assert sidecar(tmp_path, again)["lines"] == output["lines"]


def test_source_failure_no_content_and_next_page_are_preserved(tmp_path):
    manifest, ocr = ocr_run(tmp_path, bodies=[b"bad json", body([]), body(["$x$."])])
    report = run_classification(manifest, tmp_path, "batch")
    assert report["status"] == "failed"
    assert [p["status"] for p in report["pages"]] == ["failed", "no_content", "success"]
    assert sidecar(tmp_path, report)["issues"] == sidecar(tmp_path, ocr)["issues"]
    assert sidecar(tmp_path, report, 1)["lines"] == []
    assert report["label_counts"] == {"text": 0, "formula": 1, "mixed": 0}


def test_review_is_not_cleared_and_cli_is_offline(tmp_path, monkeypatch, capsys):
    manifest, _ = ocr_run(tmp_path, review=True)

    def unexpected(*args, **kwargs):
        pytest.fail("Classification must not call the network or load OCR configuration")

    monkeypatch.setattr(requests, "post", unexpected)
    monkeypatch.setattr("src.hunyuan_ocr.config.APIConfig.from_env", unexpected)
    code = main([
        "--ocr-manifest", str(manifest), "--artifact-root", str(tmp_path), "--run-id", "cli"
    ])
    report = json.loads(capsys.readouterr().out)
    assert code == 2 and report["status"] == "review_required"
    assert sidecar(tmp_path, report)["source_ocr"]["status"] == "review_required"


@pytest.mark.parametrize("texts,code", [(["$x$"], 0), ([], 0)])
def test_cli_success_and_empty(tmp_path, capsys, texts, code):
    manifest, _ = ocr_run(tmp_path, texts)
    assert main(["--ocr-manifest", str(manifest), "--artifact-root", str(tmp_path)]) == code
    report = json.loads(capsys.readouterr().out)
    assert len(report["pages"]) == 1


def test_hash_mismatch_isolated_and_cli_failed(tmp_path, capsys):
    manifest, ocr = ocr_run(tmp_path, bodies=[body(["text"]), body(["$y$"])])
    path = tmp_path / ocr["pages"][0]["sidecar_path"]
    path.write_bytes(path.read_bytes() + b" ")
    code = main([
        "--ocr-manifest", str(manifest), "--artifact-root", str(tmp_path),
        "--run-id", "bad-hash",
    ])
    assert code == 1
    report = json.loads(capsys.readouterr().out)
    assert [p["status"] for p in report["pages"]] == ["failed", "success"]
    assert "SHA-256" in sidecar(tmp_path, report)["issues"][0]["message"]


@pytest.mark.parametrize("mutate", [
    lambda page: page.update(run_id="other"),
    lambda page: page.update(page_id="other"),
    lambda page: page.update(page_index=True),
    lambda page: page["lines"].append(deepcopy(page["lines"][0])),
    lambda page: page["lines"][1].update(line_id=page["lines"][0]["line_id"]),
    lambda page: page["lines"][0].update(hunyuan_content=None),
    lambda page: page["lines"][0].update(reading_order=2),
    lambda page: page["lines"][0].update(label="formula"),
    lambda page: page["lines"][0].update(crop_path="../outside.png"),
    lambda page: page.update(issues={}),
])
def test_rejects_inconsistent_sidecar_without_losing_batch(tmp_path, mutate):
    manifest, ocr = ocr_run(tmp_path)
    mutate_page(tmp_path, manifest, ocr, mutate)
    report = run_classification(manifest, tmp_path, "bad-sidecar")
    assert report["status"] == "failed"
    output = sidecar(tmp_path, report)
    assert output["lines"] == []
    assert output["issues"][0]["code"] == "CLASSIFICATION_INPUT_ERROR"


@pytest.mark.parametrize("mutate", [
    lambda m: m.update(stage="preprocessing"),
    lambda m: m.update(artifact_format_version=2),
    lambda m: m.update(status="failed"),
    lambda m: m.update(pages=[]),
    lambda m: m["pages"].append(deepcopy(m["pages"][0])),
    lambda m: m["pages"][0].update(sidecar_path="../escape.json"),
])
def test_rejects_bad_manifest_before_reserving_run(tmp_path, mutate):
    manifest, ocr = ocr_run(tmp_path)
    mutate(ocr)
    write_json(manifest, ocr)
    with pytest.raises(ValueError):
        run_classification(manifest, tmp_path, "bad-manifest")
    assert not (tmp_path / "outputs/line_classification/bad-manifest").exists()


def test_missing_manifest_bad_run_id_and_outside_root(tmp_path, capsys):
    manifest, _ = ocr_run(tmp_path)
    code = main([
        "--ocr-manifest", str(manifest.parent / "started.json"),
        "--artifact-root", str(tmp_path),
    ])
    assert code == 1
    assert json.loads(capsys.readouterr().err)["status"] == "failed"
    with pytest.raises(ValueError, match="run ID"):
        run_classification(manifest, tmp_path, "../bad")
    other_root = tmp_path / "other-root"
    other_root.mkdir()
    with pytest.raises(ValueError):
        run_classification(manifest, other_root, "outside")
    with pytest.raises(FileNotFoundError):
        run_classification(Path("missing/manifest.json"), tmp_path, "missing")


def test_output_write_failure_does_not_publish_completion(tmp_path, monkeypatch):
    manifest, _ = ocr_run(tmp_path)
    import src.line_classification.pipeline as pipeline

    original = pipeline.write_json_exclusive

    def fail_page(path, value):
        if path.name == "classification.json":
            raise OSError("simulated output failure")
        return original(path, value)

    monkeypatch.setattr(pipeline, "write_json_exclusive", fail_page)
    with pytest.raises(OSError, match="output failure"):
        run_classification(manifest, tmp_path, "io-failure")
    run = tmp_path / "outputs/line_classification/io-failure"
    assert (run / "failure.json").is_file()
    assert not (run / "manifest.json").exists()
