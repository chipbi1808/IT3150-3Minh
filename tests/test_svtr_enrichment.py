"""Enriched OCR retains the source document and joins predictions by line ID."""

from copy import deepcopy
from hashlib import sha256

import pytest

from src.contracts.io import read_json
from src.svtr.enrichment import enrich_ocr
from src.svtr.pipeline import run_svtr
from tests.test_svtr_pipeline import FakeRecognizer, classified, page


def test_enriched_document_preserves_hunyuan_and_adds_both_predictions(tmp_path):
    manifest, classification = classified(tmp_path, ["Tiếng Việt", "$x$", "Ta có $x$"])
    category = page(tmp_path, classification)
    original_path = tmp_path / category["source_ocr"]["sidecar_path"]
    original_bytes = original_path.read_bytes()
    original = read_json(original_path)
    result = run_svtr(manifest, tmp_path, "svtr", recognizer=FakeRecognizer())
    entry = result["pages"][0]
    combined_path = tmp_path / entry["ocr_path"]
    combined = read_json(combined_path)
    assert sha256(combined_path.read_bytes()).hexdigest() == entry["ocr_sha256"]
    assert original_path.read_bytes() == original_bytes
    for key, value in original.items():
        if key != "lines":
            assert combined[key] == value
    for source, enriched in zip(original["lines"], combined["lines"]):
        assert all(enriched[key] == value for key, value in source.items())
        assert enriched["label"] and enriched["classification"]
    assert combined["lines"][0]["svtr"]["text"] == "Tiếng Việt"
    assert combined["lines"][1]["svtr"]["status"] == "skipped"
    assert combined["lines"][1]["svtr"]["text"] is None
    assert combined["lines"][1]["svtr"]["skip_reason"] == "FORMULA_ONLY"
    assert combined["lines"][2]["svtr"]["status"] == "ok"
    assert combined["lines"][2]["svtr"]["text"] == "Tiếng Việt"
    assert "skip_reason" not in combined["lines"][2]["svtr"]
    assert combined["svtr"]["run_id"] == result["run_id"]
    assert combined["svtr"]["model"] == result["model"]
    assert combined["svtr"]["recognition"]["sha256"] == entry["sidecar_sha256"]


def test_join_uses_line_id_not_prediction_position(tmp_path):
    manifest, classification = classified(tmp_path, ["first", "second"])
    result = run_svtr(manifest, tmp_path, "svtr", recognizer=FakeRecognizer())
    recognition = page(tmp_path, result)
    recognition["lines"][0]["text"] = "first prediction"
    recognition["lines"][1]["text"] = "second prediction"
    recognition["lines"].reverse()
    combined = enrich_ocr(tmp_path, page(tmp_path, classification), recognition, result["model"])
    assert [line["svtr"]["text"] for line in combined["lines"]] == ["first prediction", "second prediction"]


@pytest.mark.parametrize("failure", ["missing_line", "duplicate_line", "wrong_crop", "changed_content"])
def test_mismatched_join_is_rejected(tmp_path, failure):
    manifest, classification = classified(tmp_path, ["first", "second"])
    result = run_svtr(manifest, tmp_path, "svtr", recognizer=FakeRecognizer())
    recognition = page(tmp_path, result)
    category = page(tmp_path, classification)
    if failure == "missing_line":
        recognition["lines"].pop()
    elif failure == "duplicate_line":
        recognition["lines"].append(deepcopy(recognition["lines"][0]))
    elif failure == "wrong_crop":
        recognition["lines"][0]["crop_sha256"] = "a" * 64
    else:
        category["lines"][0]["hunyuan_content"] = "changed source"
    with pytest.raises(ValueError):
        enrich_ocr(tmp_path, category, recognition, result["model"])


def test_bad_source_ocr_hash_keeps_recognition_but_marks_stage_failed(tmp_path):
    manifest, classification = classified(tmp_path, ["text"])
    source = page(tmp_path, classification)["source_ocr"]
    (tmp_path / source["sidecar_path"]).write_text("{}")
    result = run_svtr(manifest, tmp_path, "svtr", recognizer=FakeRecognizer())
    assert result["status"] == "failed" and result["counts"]["recognized"] == 1
    assert result["pages"][0]["ocr_path"] is None
    assert page(tmp_path, result)["issues"][-1]["code"] == "SVTR_OCR_ENRICHMENT_ERROR"


def test_enriched_file_write_failure_does_not_complete_run(tmp_path, monkeypatch):
    from src.svtr import pipeline

    manifest, _ = classified(tmp_path, ["text"])
    original = pipeline.write_json_exclusive

    def fail(path, value):
        if path.name == "ocr.json":
            raise OSError("disk full")
        return original(path, value)

    monkeypatch.setattr(pipeline, "write_json_exclusive", fail)
    with pytest.raises(OSError):
        run_svtr(manifest, tmp_path, "svtr", recognizer=FakeRecognizer())
    assert not (tmp_path / "outputs/svtr/svtr/manifest.json").exists()


@pytest.mark.parametrize("status", ["empty_prediction", "failed"])
def test_enrichment_records_unsuccessful_predictions_without_replacing_ocr(tmp_path, status):
    manifest, _ = classified(tmp_path, ["Original text"])
    result = run_svtr(manifest, tmp_path, "svtr", recognizer=FakeRecognizer(status))
    combined = read_json(tmp_path / result["pages"][0]["ocr_path"])
    assert combined["lines"][0]["hunyuan_content"] == "Original text"
    assert combined["lines"][0]["svtr"]["status"] == status
    assert combined["status"] == "success"  # original OCR status is unchanged
    assert combined["svtr"]["status"] == result["status"]
