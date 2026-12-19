"""Synthetic detection metadata, independent of OCR/model/pixel runtimes."""

from copy import deepcopy
from pathlib import Path

import pytest

from src.contracts.io import read_json
from src.contracts.validators import MetadataValidationError, validate_bundle

ROOT = Path(__file__).resolve().parents[1]


def detection_bundle():
    return read_json(ROOT / "examples/segmentation_bundle.json")


def outcome(bundle, page="p01", stage="segmentation"):
    return next(
        o
        for o in bundle["stage_outcomes"]
        if (o["page_id"], o["stage"]) == (page, stage)
    )


def test_segmentation_without_fake_recognition_keeps_mixed_formula_and_failures():
    bundle = detection_bundle()
    before = deepcopy(bundle)
    validate_bundle(bundle)
    assert bundle == before
    assert not bundle["text_lines"] and not bundle["formula_predictions"]
    assert outcome(bundle)["result_count"] == 2
    assert outcome(bundle, "p02")["result_count"] == 0  # formula-only
    assert outcome(bundle, "p05")["result_count"] == 0  # blank
    assert outcome(bundle, "p03")["status"] == "not_run"  # MFD failure
    assert outcome(bundle, "p06", "preprocessing")["status"] == "failed"
    assert all(
        o["status"] == "not_run"
        for o in bundle["stage_outcomes"]
        if o["stage"] in ("ocr", "formula_recognition", "reconstruction", "review")
    )


@pytest.mark.parametrize(
    "change",
    [
        "duplicate",
        "foreign_page",
        "stale_revision",
        "bounds",
        "polygon",
        "self_intersection",
        "nan",
        "confidence",
        "bool",
        "missing_model",
        "wrong_model",
        "unknown",
        "fake_text",
    ],
)
def test_invalid_detection_metadata_is_rejected(change):
    b = detection_bundle()
    r = b["text_regions"][0]
    if change == "duplicate":
        b["text_regions"].append(deepcopy(r))
    elif change == "foreign_page":
        r["page_id"] = "p04"
    elif change == "stale_revision":
        r["image_revision_id"] = "obsolete-revision"
    elif change == "bounds":
        r["bbox"][2] = 100000
    elif change == "polygon":
        r["polygon"][0][0] = 99
    elif change == "self_intersection":
        r["polygon"] = [[100, 300], [190, 360], [100, 350], [180, 300]]
    elif change == "nan":
        r["polygon"][0][0] = float("nan")
    elif change == "confidence":
        r["confidence"] = 1.1
    elif change == "bool":
        r["bbox"][0] = True
    elif change == "missing_model":
        del r["detector"]
    elif change == "wrong_model":
        r["detector"]["model_id"] = "foreign-model"
    elif change == "unknown":
        b["unknown"] = []
    else:
        r["text"] = "fabricated recognition"
    with pytest.raises(MetadataValidationError):
        validate_bundle(b)


@pytest.mark.parametrize(
    "change",
    [
        "count",
        "legacy_basis",
        "missing_basis",
        "missing_regions",
        "failure_as_zero",
        "not_run_with_regions",
    ],
)
def test_region_result_basis_cannot_hide_or_invent_detections(change):
    b = detection_bundle()
    s = outcome(b)
    if change == "count":
        s["result_count"] = 0
    elif change == "legacy_basis":
        s.update(result_basis="text_lines", result_count=0)
    elif change == "missing_basis":
        del s["result_basis"]
    elif change == "missing_regions":
        del b["text_regions"]
    elif change == "failure_as_zero":
        outcome(b, stage="mfd").update(
            status="failed",
            issues=[
                {
                    "code": "MFD_FAILURE",
                    "stage": "mfd",
                    "severity": "error",
                    "message": "Synthetic failure",
                    "refs": [],
                }
            ],
        )
    else:
        s.update(status="not_run", result_count=0)
    with pytest.raises(MetadataValidationError):
        validate_bundle(b)


def test_existing_v2_bundle_still_uses_legacy_line_count_and_is_not_modified():
    b = read_json(ROOT / "examples/pipeline_scenarios.json")
    original = deepcopy(b)
    validate_bundle(b)
    assert b == original and "text_regions" not in b
