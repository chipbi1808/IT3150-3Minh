"""Join two independent branches without changing content selection or review."""

from copy import deepcopy
from hashlib import sha256
import json
import subprocess
import sys

import pytest

from src.contracts.io import read_json, write_json
from src.document_construct.pipeline import run_construct
from src.document_construct.validation import validate_document
from src.mfr.pipeline import run_mfr
from src.svtr.pipeline import run_svtr
from tests.test_line_classification import body
from tests.test_mfr_pipeline import FakeMFR
from tests.test_svtr_pipeline import FakeRecognizer, classified


def branches(root, *, bodies=None, status="ok"):
    classification, _ = classified(root, ["Tiếng Việt", "$x$", "Ta có $x$"], bodies=bodies)
    # Either execution order works; MFR never consumes the SVTR output.
    mfr = run_mfr(classification, root, "mfr", recognizer=FakeMFR(status))
    run_svtr(classification, root, "svtr", recognizer=FakeRecognizer())
    return classification, root / "outputs/svtr/svtr/manifest.json", root / "outputs/mfr/mfr/manifest.json", mfr


def document(root, report):
    return read_json(root / report["exports"]["document.json"]["path"])


@pytest.mark.parametrize("primary_stage", ["svtr", "classification"])
def test_independent_branches_merge_without_changing_exports(tmp_path, primary_stage):
    classification, svtr, mfr, _ = branches(tmp_path)
    primary = svtr if primary_stage == "svtr" else classification
    before = {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}
    baseline = run_construct(primary, tmp_path, "baseline")
    report = run_construct(primary, tmp_path, "combined", mfr_manifest=mfr)
    result = document(tmp_path, report)
    assert result["is_complete"] and result["is_provisional"]
    assert result["verification_summary"] == document(tmp_path, baseline)["verification_summary"]
    assert [l["mfr"]["status"] for l in result["pages"][0]["lines"]] == ["skipped", "ok", "skipped"]
    formula = result["pages"][0]["lines"][1]
    assert formula["mfr"]["text"] == "x^2"
    assert formula["construct"]["selected_content"] == "$x$"
    assert formula["construct"]["selected_source"] == "hunyuan"
    assert formula["construct"]["verification_status"] == "unverified"
    if primary_stage == "svtr":
        assert all("svtr" in l for l in result["pages"][0]["lines"])
    for name in ("document.md", "document.txt"):
        assert (tmp_path / report["exports"][name]["path"]).read_bytes() == (tmp_path / baseline["exports"][name]["path"]).read_bytes()
    assert (tmp_path / report["source_mfr"]["snapshot_path"]).read_bytes() == mfr.read_bytes()
    assert all(p.read_bytes() == data for p, data in before.items())
    assert "mfr" in {p["stage"] for p in result["source_manifests"]}
    validate_document(result)


def test_different_classification_hash_is_rejected_before_reserving_run(tmp_path):
    _, primary, mfr, _ = branches(tmp_path)
    value = read_json(mfr)
    value["source_classification"]["manifest_sha256"] = "0" * 64
    write_json(mfr, value)
    with pytest.raises(ValueError, match="same classification"):
        run_construct(primary, tmp_path, "bad", mfr_manifest=mfr)
    assert not (tmp_path / "outputs/document_construct/bad").exists()


@pytest.mark.parametrize("failure", ["hash", "duplicate", "geometry", "label", "prediction", "missing", "order", "hunyuan"])
def test_bad_mfr_page_keeps_primary_content_and_reports_error(tmp_path, failure):
    _, primary, mfr_path, mfr = branches(tmp_path)
    entry = mfr["pages"][0]
    key = "ocr" if failure in ("prediction", "hunyuan") else "sidecar"
    path = tmp_path / entry[f"{key}_path"]
    value = read_json(path)
    if failure == "hash":
        path.write_bytes(path.read_bytes() + b" ")
    else:
        if failure == "duplicate":
            value["lines"].append(deepcopy(value["lines"][0]))
        elif failure == "geometry":
            value["lines"][1]["bbox"] = [1, 1, 3, 4]
        elif failure == "label":
            value["lines"][1]["label"] = "text"
        elif failure == "prediction":
            value["lines"][1]["mfr"]["text"] = "tampered"
        elif failure == "missing":
            value["lines"].pop()
        elif failure == "order":
            value["lines"][1]["reading_order"] = 99
        else:
            value["lines"][1]["hunyuan_content"] = "$changed$"
        write_json(path, value)
        entry[f"{key}_sha256"] = sha256(path.read_bytes()).hexdigest()
        write_json(mfr_path, mfr)
    baseline = run_construct(primary, tmp_path, "baseline")
    report = run_construct(primary, tmp_path, "bad", mfr_manifest=mfr_path)
    result = document(tmp_path, report)
    assert report["export_completed"] and report["exit_code"] == 1 and result["is_complete"]
    assert len(result["pages"][0]["lines"]) == 3
    assert not any("mfr" in l for l in result["pages"][0]["lines"])
    assert any(i["code"] == "MFR_MERGE_INPUT_ERROR" for i in result["issues"])
    assert (tmp_path / report["exports"]["document.md"]["path"]).read_bytes() == (tmp_path / baseline["exports"]["document.md"]["path"]).read_bytes()


def test_prediction_array_order_does_not_change_join(tmp_path):
    _, primary, mfr_path, report = branches(tmp_path)
    entry = report["pages"][0]
    prediction_path = tmp_path / entry["sidecar_path"]
    prediction = read_json(prediction_path)
    prediction["lines"].reverse()
    write_json(prediction_path, prediction)
    entry["sidecar_sha256"] = sha256(prediction_path.read_bytes()).hexdigest()
    enriched_path = tmp_path / entry["ocr_path"]
    enriched = read_json(enriched_path)
    enriched["lines"].reverse()
    enriched["mfr"]["recognition"]["sha256"] = entry["sidecar_sha256"]
    write_json(enriched_path, enriched)
    entry["ocr_sha256"] = sha256(enriched_path.read_bytes()).hexdigest()
    write_json(mfr_path, report)
    result = run_construct(primary, tmp_path, "reordered", mfr_manifest=mfr_path)
    assert result["exit_code"] == 2
    assert document(tmp_path, result)["pages"][0]["lines"][1]["mfr"]["text"] == "x^2"


def test_legacy_svtr_without_enriched_ocr_can_merge_mfr(tmp_path):
    _, primary, mfr, _ = branches(tmp_path)
    manifest = read_json(primary)
    for entry in manifest["pages"]:
        entry.pop("ocr_path")
        entry.pop("ocr_sha256")
    write_json(primary, manifest)
    result = run_construct(primary, tmp_path, "legacy", mfr_manifest=mfr)
    assert result["exit_code"] == 2
    lines = document(tmp_path, result)["pages"][0]["lines"]
    assert all("svtr" in line and "mfr" in line for line in lines)


def test_bad_mfr_page_does_not_block_other_pages(tmp_path):
    _, primary, mfr, report = branches(tmp_path, bodies=[body(["$x$"]), body(["$y$"])])
    path = tmp_path / report["pages"][0]["sidecar_path"]
    path.write_bytes(path.read_bytes() + b" ")
    result = run_construct(primary, tmp_path, "partial", mfr_manifest=mfr)
    assert result["exit_code"] == 1 and result["is_complete"]
    pages = document(tmp_path, result)["pages"]
    assert "mfr" not in pages[0]["lines"][0]
    assert pages[1]["lines"][0]["mfr"]["text"] == "x^2"


@pytest.mark.parametrize("status,exit_code", [("uncertain", 2), ("empty_prediction", 2), ("failed", 1)])
def test_formula_model_status_does_not_create_review_request(tmp_path, status, exit_code):
    _, primary, mfr, _ = branches(tmp_path, status=status)
    report = run_construct(primary, tmp_path, "combined", mfr_manifest=mfr)
    assert report["exit_code"] == exit_code
    formula = document(tmp_path, report)["pages"][0]["lines"][1]
    assert formula["mfr"]["status"] == status
    assert formula["construct"]["selected_content"] == "$x$"
    assert formula["construct"]["verification_status"] == "unverified"


def test_initial_no_formula_page_can_have_no_model_identity(tmp_path, monkeypatch):
    classification, _ = classified(tmp_path, bodies=[body(["text"]), body(["$x$"])])
    from src.mfr import pipeline

    monkeypatch.setattr(pipeline, "MFRRecognizer", lambda *a, **k: FakeMFR())
    run_mfr(classification, tmp_path, "mfr")
    report = run_construct(classification, tmp_path, "combined", mfr_manifest="outputs/mfr/mfr/manifest.json")
    assert report["exit_code"] == 2
    assert document(tmp_path, report)["pages"][0]["mfr"]["model"] is None


def test_merge_runs_in_subprocess_without_image_or_model_imports(tmp_path):
    _, primary, mfr, _ = branches(tmp_path)
    # The consumer must work even when all producer runtimes are unavailable.
    code = '''
import importlib.abc, sys
class Deny(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'PIL', 'torch', 'transformers', 'optimum', 'onnxruntime', 'paddle', 'cv2'}:
            raise RuntimeError('Unexpected runtime import: ' + fullname)
sys.meta_path.insert(0, Deny())
from src.document_construct.__main__ import main
raise SystemExit(main(sys.argv[1:]))
'''
    result = subprocess.run([sys.executable, "-c", code, "--input-manifest", str(primary),
                             "--mfr-manifest", str(mfr), "--artifact-root", str(tmp_path),
                             "--run-id", "offline"], capture_output=True, text=True)
    assert result.returncode == 2, result.stderr
    assert json.loads(result.stdout)["export_completed"]
