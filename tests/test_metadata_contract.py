"""Contract tests for synthetic OCR data, including math formulas."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import unittest

from jsonschema import Draft202012Validator

from src.contracts.io import read_json
from src.contracts.validators import (
    MetadataValidationError, validate_bundle, validate_current_snapshot, validate_revision_currentness,
    validate_structure,
)


ROOT = Path(__file__).resolve().parents[1]


def revision(revision_id, snapshot, *, parent=None, action="corrected", minute=0):
    return {
        "revision_id": revision_id, "target_type": "formula", "target_id": "p01_f1",
        "action": action, "parent_revision_id": parent, "input_snapshot_sha256": snapshot,
        "actor": "grader", "created_at": f"2026-12-03T12:{minute:02}:00Z", "reason": "Synthetic review",
        **({"value": "x + 1"} if action == "corrected" else {}),
    }


class MetadataContractTests(unittest.TestCase):
    def setUp(self):
        self.bundle = read_json(ROOT / "examples/pipeline_scenarios.json")

    def assert_invalid(self, bundle):
        with self.assertRaises(MetadataValidationError):
            validate_bundle(bundle)

    def test_fixture_is_valid_and_covers_text_formula_and_failures(self):
        validate_bundle(self.bundle)
        self.assertEqual(self.bundle["stage"], "review")
        self.assertEqual(len(self.bundle["pages"]), 6)
        self.assertEqual(self.bundle["stage_outcomes"][-1]["status"], "not_run")

    def test_structures_validate_individually(self):
        validate_structure("page", self.bundle["pages"][0])
        validate_structure("image", self.bundle["images"][0])
        validate_structure("formula_region", self.bundle["formula_regions"][0])
        validate_structure("text_line", self.bundle["text_lines"][0])
        validate_structure("layout", self.bundle["layouts"][0])

    def test_every_schema_file_is_valid_draft_2020_12(self):
        for path in (ROOT / "schemas").glob("*.schema.json"):
            with self.subTest(schema=path.name):
                Draft202012Validator.check_schema(read_json(path))

    def test_inline_formula_is_ordered_between_text_segments(self):
        items = self.bundle["layouts"][0]["blocks"][0]["items"]
        self.assertEqual([item["kind"] for item in items], ["text", "formula", "text"])
        self.assertEqual(items[1]["formula_id"], "p01_f1")

    def test_formula_only_page_uses_unresolved_marker_without_fake_text(self):
        page = self.bundle["pages"][1]["page_id"]
        self.assertFalse(any(line["page_id"] == page for line in self.bundle["text_lines"]))
        self.assertEqual(self.bundle["layouts"][1]["blocks"][0]["items"][0]["resolution"], "unresolved")
        validate_bundle(self.bundle)

    def test_zero_formula_page_proceeds_without_mask_on_unmasked_image(self):
        page = self.bundle["pages"][3]["page_id"]
        self.assertEqual(next(item for item in self.bundle["stage_outcomes"] if item["page_id"] == page and item["stage"] == "mfd")["result_count"], 0)
        self.assertFalse(any(mask["page_id"] == page for mask in self.bundle["masks"]))
        line = next(item for item in self.bundle["text_lines"] if item["page_id"] == page)
        self.assertEqual(next(item for item in self.bundle["images"] if item["image_id"] == line["image_id"])["role"], "normalized")
        validate_bundle(self.bundle)

    def test_blank_page_and_decode_failure_are_distinct_and_explicit(self):
        blank = next(page for page in self.bundle["pages"] if page["page_id"] == "p05")
        failed = next(page for page in self.bundle["pages"] if page["page_id"] == "p06")
        failed_image = next(image for image in self.bundle["images"] if image["image_id"] == "p06_original")
        self.assertEqual(blank["status"], "blank")
        self.assertEqual(failed["status"], "failed")
        self.assertNotIn("size", failed_image)
        validate_bundle(self.bundle)

    def test_mfd_failure_cannot_be_counted_as_zero_or_publish_later_success(self):
        data = deepcopy(self.bundle)
        outcome = next(item for item in data["stage_outcomes"] if item["page_id"] == "p03" and item["stage"] == "mfd")
        outcome.update(status="success", result_count=0)
        self.assert_invalid(data)
        data = deepcopy(self.bundle)
        outcome = next(item for item in data["stage_outcomes"] if item["page_id"] == "p03" and item["stage"] == "segmentation")
        outcome.update(status="success", result_count=0)
        self.assert_invalid(data)

    def test_downstream_success_requires_preprocessing_mfd_and_masking(self):
        for stage in ("preprocessing", "mfd", "masking", "segmentation"):
            for status in ("not_run", "failed", "partial", "review_required"):
                with self.subTest(stage=stage, status=status):
                    data = deepcopy(self.bundle)
                    outcome = next(item for item in data["stage_outcomes"] if item["page_id"] == "p01" and item["stage"] == stage)
                    outcome["status"] = status
                    if status != "not_run":
                        outcome["issues"] = [{"code": "STAGE_UNRESOLVED", "stage": stage, "severity": "error", "message": "Synthetic unresolved prerequisite", "refs": []}]
                    with self.assertRaisesRegex(MetadataValidationError, stage):
                        validate_bundle(data)

    def test_reconstruction_requires_recorded_text_stages(self):
        for missing in ("segmentation", "ocr"):
            with self.subTest(missing=missing):
                data = deepcopy(self.bundle)
                for outcome in data["stage_outcomes"]:
                    if outcome["page_id"] == "p04" and outcome["stage"] in (missing, "ocr"):
                        outcome["status"] = "not_run"
                with self.assertRaisesRegex(MetadataValidationError, f"reconstruction requires recorded {missing}"):
                    validate_bundle(data)

    def test_edited_image_cannot_bypass_mfd_for_text_results(self):
        data = deepcopy(self.bundle)
        image = next(item for item in data["images"] if item["image_id"] == "p04_normalized")
        image["role"] = "edited"
        for outcome in data["stage_outcomes"]:
            if outcome["page_id"] == "p04" and outcome["stage"] != "preprocessing":
                outcome["status"] = "not_run"
        with self.assertRaisesRegex(MetadataValidationError, "mfd"):
            validate_bundle(data)

    def test_included_formula_cannot_use_unmasked_edited_text_image(self):
        data = deepcopy(self.bundle)
        source = next(item for item in data["images"] if item["image_id"] == "p01_normalized")
        source["role"] = "edited"
        # Retain another ready normalized revision, so this only tests the text input.
        normalized = deepcopy(source)
        normalized.update(image_id="p01_other_normalized", revision_id="p01_other_revision", role="normalized")
        data["images"].append(normalized)
        data["text_lines"][0]["image_id"] = source["image_id"]
        next(item for item in data["images"] if item["image_id"] == "p01_text_crop")["source_image_id"] = source["image_id"]
        with self.assertRaisesRegex(MetadataValidationError, "masked"):
            validate_bundle(data)

    def test_zero_formula_page_can_skip_masking_and_formula_recognition(self):
        for outcome in self.bundle["stage_outcomes"]:
            if outcome["page_id"] == "p04" and outcome["stage"] in ("masking", "formula_recognition"):
                outcome["status"] = "not_run"
        validate_bundle(self.bundle)

    def test_rejects_bad_bbox_crop_source_and_path(self):
        for mutate in (
            lambda data: data["formula_regions"][0].update(bbox=[799, 1, 801, 2]),
            lambda data: data["images"][2].update(source_image_id="p01_masked"),
            lambda data: data["images"][0].update(path="../outside.png"),
        ):
            data = deepcopy(self.bundle)
            mutate(data)
            self.assert_invalid(data)

    def test_mask_geometry_records_applied_clamped_padding(self):
        data = deepcopy(self.bundle)
        region = data["masks"][0]["regions"][0]
        region["padding"] = [5, 7, 9, 11]
        region["mask_bbox"] = [189, 295, 407, 369]
        validate_bundle(data)
        region["mask_bbox"] = [200, 300, 400, 360]
        self.assert_invalid(data)

    def test_masked_image_requires_identity_transform(self):
        for transform in (
            [[1, 0, 100], [0, 1, 0], [0, 0, 1]],
            [[2, 0, 0], [0, 2, 0], [0, 0, 1]],
            [[0, -1, 0], [1, 0, 0], [0, 0, 1]],
        ):
            with self.subTest(transform=transform):
                data = deepcopy(self.bundle)
                next(item for item in data["images"] if item["image_id"] == "p01_masked")["transform"] = transform
                with self.assertRaisesRegex(MetadataValidationError, "identity"):
                    validate_bundle(data)

    def test_mask_record_and_masked_image_must_share_source_revision(self):
        data = deepcopy(self.bundle)
        alternate = deepcopy(next(item for item in data["images"] if item["image_id"] == "p01_normalized"))
        alternate.update(image_id="p01_alternate", revision_id="p01_alternate_revision")
        data["images"].append(alternate)
        next(item for item in data["images"] if item["image_id"] == "p01_masked")["source_image_id"] = alternate["image_id"]
        with self.assertRaisesRegex(MetadataValidationError, "source"):
            validate_bundle(data)

    def test_preprocessing_transform_can_remain_non_identity(self):
        next(item for item in self.bundle["images"] if item["image_id"] == "p01_normalized")["transform"] = [[1, 0, 5], [0, 1, 7], [0, 0, 1]]
        validate_bundle(self.bundle)

    def test_rejects_missing_formula_placement(self):
        self.bundle["layouts"][0]["blocks"][0]["items"].pop(1)
        with self.assertRaisesRegex(MetadataValidationError, "each included formula"):
            validate_bundle(self.bundle)

    def test_rejects_duplicate_formula_placement_with_distinct_item_ids(self):
        items = self.bundle["layouts"][0]["blocks"][0]["items"]
        duplicate = {**items[1], "item_id": "duplicate_formula_placement"}
        items.insert(2, duplicate)
        with self.assertRaisesRegex(MetadataValidationError, "each included formula"):
            validate_bundle(self.bundle)

    def test_rejects_reversed_inline_layout_text_order(self):
        self.bundle["layouts"][0]["blocks"][0]["items"].reverse()
        with self.assertRaisesRegex(MetadataValidationError, "reading order"):
            validate_bundle(self.bundle)

    def test_rejects_missing_and_duplicate_text_segments(self):
        for duplicate in (False, True):
            with self.subTest(duplicate=duplicate):
                data = deepcopy(self.bundle)
                items = data["layouts"][0]["blocks"][0]["items"]
                if duplicate:
                    items.append({**items[0], "item_id": "duplicate_text_placement"})
                else:
                    items.pop(0)
                with self.assertRaisesRegex(MetadataValidationError, "each text segment"):
                    validate_bundle(data)

    def two_line_layout(self):
        data = deepcopy(self.bundle)
        line = deepcopy(next(item for item in data["text_lines"] if item["page_id"] == "p04"))
        old_crop = next(item for item in data["images"] if item["image_id"] == line["crop_image_id"])
        line.update(line_id="p04_l2", reading_order=2, crop_image_id="p04_crop2", bbox=[100, 500, 500, 560], text="Dòng thứ hai.")
        data["text_lines"].append(line)
        crop = deepcopy(old_crop)
        crop.update(image_id=line["crop_image_id"], revision_id="p04_crop2_revision", path="crops/p04_line2.png", source_bbox=line["bbox"])
        data["images"].append(crop)
        data["text_segments"].append({"segment_id": "p04_s2", "line_id": line["line_id"], "text": line["text"], "issues": []})
        layout = next(item for item in data["layouts"] if item["page_id"] == "p04")
        layout["blocks"].append({"block_id": "p04_b2", "block_order": 2, "items": [{"item_id": "p04_i2", "kind": "text", "segment_id": "p04_s2"}]})
        for outcome in data["stage_outcomes"]:
            if outcome["page_id"] == "p04" and outcome["stage"] in ("segmentation", "ocr", "reconstruction"):
                outcome["result_count"] = 2
        return data, layout

    def test_layout_blocks_follow_explicit_order_and_line_reading_order(self):
        data, layout = self.two_line_layout()
        layout["blocks"].reverse()  # Storage array order does not replace block_order.
        validate_bundle(data)
        for block in layout["blocks"]:
            block["block_order"] = 3 - block["block_order"]
        with self.assertRaisesRegex(MetadataValidationError, "reading order"):
            validate_bundle(data)

    def test_rejects_unknown_refs_and_mismatched_detection_count(self):
        data = deepcopy(self.bundle)
        data["formula_predictions"][0]["formula_id"] = "missing"
        self.assert_invalid(data)
        data = deepcopy(self.bundle)
        outcome = next(item for item in data["stage_outcomes"] if item["page_id"] == "p01" and item["stage"] == "mfd")
        outcome["result_count"] = 0
        self.assert_invalid(data)

    def test_segments_cannot_drop_or_invent_raw_text(self):
        data = deepcopy(self.bundle)
        data["text_segments"][0]["text"] = "Hãy tính"
        self.assert_invalid(data)

    def test_schema_and_validator_reject_nonfinite_confidence(self):
        data = deepcopy(self.bundle)
        data["text_lines"][0]["confidence"] = 1.1
        self.assert_invalid(data)

    def test_current_snapshot_is_explicit_and_does_not_change_input(self):
        original = deepcopy(self.bundle)
        validate_current_snapshot(self.bundle, "a" * 64)
        with self.assertRaisesRegex(MetadataValidationError, "stale"):
            validate_current_snapshot(self.bundle, "c" * 64)
        self.assertEqual(self.bundle, original)

    def test_approval_rejects_correction_from_another_snapshot(self):
        self.bundle["revisions"] = [
            revision("old_correction", "b" * 64),
            revision("approval", "a" * 64, parent="old_correction", action="approved", minute=1),
        ]
        with self.assertRaisesRegex(MetadataValidationError, "snapshot"):
            validate_bundle(self.bundle)
        with self.assertRaisesRegex(MetadataValidationError, "snapshot"):
            validate_revision_currentness(self.bundle, "approval", "a" * 64)

    def test_revision_currentness_also_checks_the_bundle_snapshot(self):
        self.bundle["revisions"] = [revision("correction", "b" * 64)]
        with self.assertRaisesRegex(MetadataValidationError, "stale"):
            validate_revision_currentness(self.bundle, "correction", "b" * 64)

    def test_new_correction_can_keep_history_from_an_older_snapshot(self):
        self.bundle["revisions"] = [
            revision("old", "b" * 64),
            revision("new", "a" * 64, parent="old", minute=1),
            revision("approval", "a" * 64, parent="new", action="approved", minute=2),
        ]
        original = deepcopy(self.bundle)
        validate_revision_currentness(self.bundle, "approval", "a" * 64)
        self.assertEqual(self.bundle, original)

    def test_correction_and_approval_keep_raw_prediction_and_detect_stale_revision(self):
        data = deepcopy(self.bundle)
        target = "p01_f1"
        data["revisions"] = [
            {"revision_id": "rev_corrected", "target_type": "formula", "target_id": target, "action": "corrected", "parent_revision_id": None, "input_snapshot_sha256": "a" * 64, "actor": "grader_1", "created_at": "2026-12-03T12:00:00Z", "reason": "Human correction", "value": "x^2 + 2"},
            {"revision_id": "rev_approved", "target_type": "formula", "target_id": target, "action": "approved", "parent_revision_id": "rev_corrected", "input_snapshot_sha256": "a" * 64, "actor": "grader_1", "created_at": "2026-12-03T12:01:00Z", "reason": "Reviewed correction"},
        ]
        review = next(item for item in data["stage_outcomes"] if item["page_id"] == "p01" and item["stage"] == "review")
        review.update(status="success", result_count=2)
        validate_bundle(data)
        validate_revision_currentness(data, "rev_approved", "a" * 64)
        self.assertEqual(data["formula_predictions"][0]["raw_output"], "x^2 + 1")
        with self.assertRaisesRegex(MetadataValidationError, "stale"):
            validate_revision_currentness(data, "rev_approved", "c" * 64)

    def test_cli_accepts_fixture_and_rejects_invalid_input(self):
        command = [sys.executable, "-m", "src.contracts"]
        valid = subprocess.run(command + ["examples/pipeline_scenarios.json"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(valid.returncode, 0, valid.stderr)
        self.assertIn("Valid contract", valid.stdout)
        with tempfile_json(self.bundle) as path:
            data = deepcopy(self.bundle)
            data["formula_regions"][0]["formula_id"] = "duplicate"
            path.write_text(json.dumps(data), encoding="utf-8")
            invalid = subprocess.run(command + [str(path)], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(invalid.returncode, 1)


class tempfile_json:
    """Small context manager keeping CLI test files outside the repository."""

    def __init__(self, value):
        import tempfile
        self._temporary = tempfile.TemporaryDirectory()
        self.path = Path(self._temporary.name) / "invalid.json"
        self.path.write_text(json.dumps(value), encoding="utf-8")

    def __enter__(self):
        return self.path

    def __exit__(self, *_):
        self._temporary.cleanup()


if __name__ == "__main__":
    unittest.main()
