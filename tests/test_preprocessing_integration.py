"""Real filesystem integration, including failure isolation and immutable runs."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from hashlib import sha256

import pytest
from PIL import Image

from src.contracts.io import read_json, write_json
from src.contracts.validators import (
    STAGES,
    MetadataValidationError,
    validate_bundle,
    validate_current_snapshot,
)
from src.preprocessing.contract import validate_manifest
from src.preprocessing.metadata import process_bundle
from tests.test_preprocessing import profile
from tests.test_preprocessing_geometry import HINT
from tests.test_preprocessing_quality import text_pattern


def make_bundle(root, count=1):
    bundle = {
        "schema_version": 2,
        "exam_id": "synthetic-exam",
        "submission_id": "synthetic-submission",
        "run_id": "uploaded",
        "input_snapshot_sha256": "0" * 64,
        "stage": "preprocessing",
        "pages": [],
        "images": [],
        "stage_outcomes": [],
        **{
            key: []
            for key in (
                "formula_regions",
                "formula_predictions",
                "masks",
                "text_lines",
                "text_segments",
                "layouts",
                "revisions",
            )
        },
    }
    for i in range(1, count + 1):
        page = f"p{i}"
        path = root / f"{page}.png"
        text_pattern().save(path)
        bundle["pages"].append(
            {"page_id": page, "page_index": i, "status": "ok", "issues": []}
        )
        bundle["images"].append(
            {
                "image_id": f"{page}-original",
                "revision_id": f"{page}-original-r1",
                "page_id": page,
                "role": "original",
                "status": "ready",
                "path": path.name,
                "size": {"width": 360, "height": 240},
                "sha256": sha256(path.read_bytes()).hexdigest(),
            }
        )
        bundle["stage_outcomes"].extend(
            {"page_id": page, "stage": stage, "status": "not_run", "issues": []}
            for stage in STAGES
        )
    validate_bundle(bundle)
    return bundle


def test_run_writes_traceable_png_sidecar_and_compatible_bundle(tmp_path):
    bundle = make_bundle(tmp_path)
    before = deepcopy(bundle)
    report = process_bundle(
        bundle, tmp_path, profile(), "first", orientation_hints={"p1": HINT}
    )
    assert report["status"] == "success"
    result = read_json(tmp_path / report["bundle_path"])
    validate_bundle(result)
    assert (
        bundle == before
        and result["input_snapshot_sha256"] != bundle["input_snapshot_sha256"]
    )
    sidecar = read_json(tmp_path / report["pages"][0]["sidecar_path"])
    validate_manifest(sidecar)
    image = sidecar["output"]
    assert (
        sha256((tmp_path / image["path"]).read_bytes()).hexdigest() == image["sha256"]
    )
    with Image.open(tmp_path / image["path"]) as output:
        assert output.mode == "L"
    assert sidecar["source"]["revision_id"] == "p1-original-r1"
    assert all(
        o["status"] == "not_run"
        for o in result["stage_outcomes"]
        if o["stage"] != "preprocessing"
    )
    assert not result["revisions"] and not result["text_lines"]
    with pytest.raises(MetadataValidationError):
        validate_current_snapshot(result, bundle["input_snapshot_sha256"])


def test_failed_and_unconfirmed_pages_remain_in_batch(tmp_path):
    bundle = make_bundle(tmp_path, 3)
    (tmp_path / "p2.png").write_bytes(b"broken")
    bundle["images"][1]["sha256"] = sha256(b"broken").hexdigest()
    report = process_bundle(
        bundle, tmp_path, profile(), "mixed", orientation_hints={"p1": HINT}
    )
    assert [p["status"] for p in report["pages"]] == [
        "success",
        "failed",
        "review_required",
    ]
    result = read_json(tmp_path / report["bundle_path"])
    validate_bundle(result)
    assert len(result["pages"]) == 3
    failed = next(i for i in result["images"] if i["image_id"] == "p2-original")
    assert failed["status"] == "failed" and "size" not in failed
    assert report["status"] == "failed"


def test_retry_and_concurrent_reservation_do_not_overwrite(tmp_path):
    bundle = make_bundle(tmp_path)

    def run():
        try:
            return process_bundle(
                bundle, tmp_path, profile(), "same", orientation_hints={"p1": HINT}
            )["status"]
        except FileExistsError:
            return "duplicate"

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(lambda _: run(), range(2))) == ["duplicate", "success"]
    manifest = tmp_path / "outputs/preprocessing/same/manifest.json"
    before = manifest.read_bytes()
    with pytest.raises(FileExistsError):
        process_bundle(bundle, tmp_path, profile(), "same")
    assert manifest.read_bytes() == before


def test_output_symlink_and_unknown_hint_are_rejected_before_publish(tmp_path):
    bundle = make_bundle(tmp_path)
    (tmp_path / "outputs").symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(ValueError):
        process_bundle(bundle, tmp_path, profile(), "unsafe")
    (tmp_path / "outputs").unlink()
    with pytest.raises(ValueError):
        process_bundle(
            bundle, tmp_path, profile(), "bad", orientation_hints={"unknown": HINT}
        )
    assert not (tmp_path / "outputs/preprocessing/bad").exists()


def test_save_failure_is_not_success_and_other_pages_continue(tmp_path, monkeypatch):
    from src.preprocessing import metadata

    bundle = make_bundle(tmp_path, 2)
    original = metadata.save_png

    def save(path, image):
        if path.parent.name == "p1":
            raise OSError("synthetic disk failure")
        return original(path, image)

    monkeypatch.setattr(metadata, "save_png", save)
    report = process_bundle(
        bundle, tmp_path, profile(), "io", orientation_hints={"p1": HINT, "p2": HINT}
    )
    assert [p["status"] for p in report["pages"]] == ["failed", "success"]
    validate_bundle(read_json(tmp_path / report["bundle_path"]))


def test_edited_transform_chain_is_composed_and_missing_chain_requires_review(tmp_path):
    bundle = make_bundle(tmp_path)
    image = text_pattern().resize((180, 120))
    image.save(tmp_path / "edited.png")
    edited = {
        **bundle["images"][0],
        "role": "edited",
        "image_id": "edited",
        "revision_id": "edited-r1",
        "source_image_id": "p1-original",
        "path": "edited.png",
        "size": {"width": 180, "height": 120},
        "sha256": sha256((tmp_path / "edited.png").read_bytes()).hexdigest(),
        "transform": [[0.5, 0, 0], [0, 0.5, 0], [0, 0, 1]],
    }
    bundle["images"].append(edited)
    with pytest.raises(ValueError):
        process_bundle(bundle, tmp_path, profile(), "ambiguous")
    report = process_bundle(
        bundle,
        tmp_path,
        profile(),
        "edited",
        source_image_ids={"p1": "edited"},
        orientation_hints={"p1": HINT},
    )
    sidecar = read_json(tmp_path / report["pages"][0]["sidecar_path"])
    assert sidecar["original_to_normalized"] == edited["transform"]
    del edited["transform"]
    report = process_bundle(
        bundle,
        tmp_path,
        profile(),
        "missing",
        source_image_ids={"p1": "edited"},
        orientation_hints={"p1": HINT},
    )
    sidecar = read_json(tmp_path / report["pages"][0]["sidecar_path"])
    assert (
        report["status"] == "review_required"
        and sidecar["original_to_normalized"] is None
    )


def test_source_path_cannot_alias_new_run_directory(tmp_path):
    bundle = make_bundle(tmp_path)
    config = profile()
    config["target_long_edge"] = 120
    report = process_bundle(
        bundle, tmp_path, config, "hash", orientation_hints={"p1": HINT}
    )
    p = tmp_path / report["pages"][0]["sidecar_path"]
    assert sha256(p.read_bytes()).hexdigest() == report["pages"][0]["sidecar_sha256"]
    write_json(tmp_path / "saved-input.json", bundle)
    assert read_json(tmp_path / "saved-input.json") == bundle


@pytest.mark.parametrize("mapping", [[], {"p1": []}, {"p1": True}])
def test_invalid_source_mapping_rejected_before_reservation(tmp_path, mapping):
    bundle = make_bundle(tmp_path)
    with pytest.raises(ValueError):
        process_bundle(bundle, tmp_path, profile(), "bad-map", source_image_ids=mapping)
    assert not (tmp_path / "outputs/preprocessing/bad-map").exists()


def test_source_changed_during_processing_is_not_published_success(
    tmp_path, monkeypatch
):
    from src.preprocessing import metadata

    bundle = make_bundle(tmp_path)
    normalize = metadata.normalize_image

    def changing(*args, **kwargs):
        result = normalize(*args, **kwargs)
        (tmp_path / "p1.png").write_bytes(b"concurrent change")
        return result

    monkeypatch.setattr(metadata, "normalize_image", changing)
    report = process_bundle(
        bundle, tmp_path, profile(), "stale", orientation_hints={"p1": HINT}
    )
    assert report["status"] == "failed"
    sidecar = read_json(tmp_path / report["pages"][0]["sidecar_path"])
    assert sidecar["output"] is None
    assert sidecar["observed_source_sha256"] == sha256(b"concurrent change").hexdigest()


def test_direct_page_api_cannot_write_outside_reserved_run(tmp_path):
    from src.preprocessing.metadata import PageRequest, process_page

    bundle = make_bundle(tmp_path)
    request = PageRequest(
        tmp_path, tmp_path, "outside", bundle["pages"][0], bundle["images"][0], [], HINT
    )
    with pytest.raises(ValueError):
        process_page(request, profile())
    assert not (tmp_path / "p1").exists()


def test_json_manifest_is_not_visible_when_flush_fails(tmp_path, monkeypatch):
    from src.preprocessing import io

    def fail(_):
        raise OSError("synthetic fsync failure")

    monkeypatch.setattr(io.os, "fsync", fail)
    with pytest.raises(OSError):
        io.write_json_exclusive(tmp_path / "manifest.json", {"status": "success"})
    assert not (tmp_path / "manifest.json").exists()


def test_new_run_keeps_input_history_but_does_not_reuse_downstream(tmp_path):
    bundle = make_bundle(tmp_path)
    bundle["stage"] = "ocr"
    # A past failed OCR attempt is valid history, not current preprocessing output.
    issue = {
        "code": "PAST_OCR_FAILURE",
        "stage": "ocr",
        "severity": "error",
        "message": "Synthetic past error",
        "refs": [],
    }
    next(o for o in bundle["stage_outcomes"] if o["stage"] == "ocr").update(
        status="failed", config_sha256="1" * 64, issues=[issue]
    )
    validate_bundle(bundle)
    report = process_bundle(
        bundle, tmp_path, profile(), "history", orientation_hints={"p1": HINT}
    )
    result = read_json(tmp_path / report["bundle_path"])
    assert (
        next(o for o in result["stage_outcomes"] if o["stage"] == "ocr")["status"]
        == "not_run"
    )
    assert (
        read_json(tmp_path / "outputs/preprocessing/history/input_bundle.json")
        == bundle
    )


def test_orientation_hint_change_changes_snapshot(tmp_path):
    bundle = make_bundle(tmp_path)
    first = process_bundle(
        bundle, tmp_path, profile(), "hint0", orientation_hints={"p1": HINT}
    )
    second = process_bundle(
        bundle,
        tmp_path,
        profile(),
        "hint90",
        orientation_hints={"p1": {**HINT, "rotation_ccw": 90}},
    )
    assert first["input_snapshot_sha256"] != second["input_snapshot_sha256"]


@pytest.mark.parametrize("page_id", ["bundle.json", "manifest.json", "../untrusted"])
def test_page_ids_cannot_collide_with_run_files_or_escape(tmp_path, page_id):
    bundle = make_bundle(tmp_path)
    bundle["pages"][0]["page_id"] = page_id
    bundle["images"][0]["page_id"] = page_id
    for outcome in bundle["stage_outcomes"]:
        outcome["page_id"] = page_id
    report = process_bundle(
        bundle, tmp_path, profile(), "encoded", orientation_hints={page_id: HINT}
    )
    assert report["status"] == "success"
    assert report["pages"][0]["page_id"] == page_id
    validate_bundle(read_json(tmp_path / report["bundle_path"]))


def test_sidecar_write_failure_is_isolated_with_fallback_report(tmp_path, monkeypatch):
    from src.preprocessing import metadata

    bundle = make_bundle(tmp_path, 2)
    original = metadata.write_json_exclusive

    def write(path, value):
        if path.parent.name == "p1":
            raise OSError("synthetic page directory failure")
        return original(path, value)

    monkeypatch.setattr(metadata, "write_json_exclusive", write)
    report = process_bundle(
        bundle,
        tmp_path,
        profile(),
        "sidecar-io",
        orientation_hints={"p1": HINT, "p2": HINT},
    )
    assert [p["status"] for p in report["pages"]] == ["failed", "success"]
    validate_manifest(read_json(tmp_path / report["pages"][0]["sidecar_path"]))


def test_historical_corrections_and_approvals_are_retained_only_in_input_history(
    tmp_path,
):
    from pathlib import Path

    from tests.test_metadata_contract import revision

    bundle = read_json(
        Path(__file__).resolve().parents[1] / "examples/pipeline_scenarios.json"
    )
    snapshot = bundle["input_snapshot_sha256"]
    bundle["revisions"] = [
        revision("synthetic-correction", snapshot),
        revision(
            "synthetic-approval",
            snapshot,
            parent="synthetic-correction",
            action="approved",
            minute=1,
        ),
    ]
    for image in bundle["images"]:
        if image["role"] != "original" or image["status"] != "ready":
            continue
        path = tmp_path / image["path"]
        path.parent.mkdir(parents=True, exist_ok=True)
        size = image["size"]
        Image.new("L", (size["width"], size["height"]), 255).save(path)
        image["sha256"] = sha256(path.read_bytes()).hexdigest()
    validate_bundle(bundle)
    before = deepcopy(bundle)
    report = process_bundle(bundle, tmp_path, profile(), "past-approval")
    current = read_json(tmp_path / report["bundle_path"])
    assert current["revisions"] == [] and bundle == before
    assert (
        read_json(tmp_path / "outputs/preprocessing/past-approval/input_bundle.json")[
            "revisions"
        ]
        == before["revisions"]
    )


def test_canonical_preprocessing_records_are_the_exact_sidecar_projection(tmp_path):
    bundle = make_bundle(tmp_path, 2)
    report = process_bundle(
        bundle, tmp_path, profile(), "canonical", orientation_hints={"p1": HINT}
    )
    result = read_json(tmp_path / report["bundle_path"])
    records = result["preprocessing_records"]
    assert len(records) == 2
    assert [r["status"] for r in records] == ["success", "review_required"]
    for record, entry in zip(records, report["pages"]):
        assert record == read_json(tmp_path / entry["sidecar_path"])
    validate_bundle(result)
    modified = deepcopy(result)
    modified["preprocessing_records"][0]["output"]["revision_id"] = "stale"
    with pytest.raises(MetadataValidationError, match="snapshot|revision"):
        validate_bundle(modified)


def test_new_preprocessing_run_clears_detection_results_but_archives_them(tmp_path):
    from tests.test_detection_contract import detection_bundle

    bundle = detection_bundle()
    for image in bundle["images"]:
        if image["role"] == "original" and image["status"] == "ready":
            path = tmp_path / image["path"]
            path.parent.mkdir(parents=True, exist_ok=True)
            size = image["size"]
            Image.new("L", (size["width"], size["height"]), 255).save(path)
            image["sha256"] = sha256(path.read_bytes()).hexdigest()
    before = deepcopy(bundle)
    validate_bundle(bundle)
    report = process_bundle(bundle, tmp_path, profile(), "invalidate-regions")
    result = read_json(tmp_path / report["bundle_path"])
    assert result["text_regions"] == [] and result["region_orders"] == []
    assert len(result["preprocessing_records"]) == len(bundle["pages"])
    assert bundle == before
    assert (
        read_json(
            tmp_path / "outputs/preprocessing/invalidate-regions/input_bundle.json"
        )
        == before
    )
    assert all(
        o["status"] == "not_run"
        for o in result["stage_outcomes"]
        if o["stage"] != "preprocessing"
    )
