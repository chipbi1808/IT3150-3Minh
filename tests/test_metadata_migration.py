"""One-way migration tests; v1 is not an active validation contract."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from src.contracts.validators import MetadataValidationError, validate_bundle
from src.contracts.migrate_v1 import migrate_v1_bundle


ROOT = Path(__file__).resolve().parents[1]


def old_bundle():
    issue = {"code": "OCRWarning", "stage": "ocr", "severity": "warning", "message": "Synthetic old warning", "refs": []}
    return {
        "schema_version": 1,
        "exam_id": "old_submission_id",
        "run_id": "legacy_run",
        "stage": "ocr",
        "pages": [{
            "schema_version": 1, "exam_id": "old_submission_id", "page_id": "p01", "page_index": 1,
            "original_image_path": "legacy/p01.png", "processed_image_path": "legacy/p01_processed.png",
            "original_size": {"width": 800, "height": 1200}, "processed_size": {"width": 800, "height": 1200},
            "original_to_processed": [[1, 0, 0], [0, 1, 0], [0, 0, 1]], "preprocessing_sha256": "a" * 64,
            "original_sha256": "b" * 64, "status": "ok", "issues": [],
        }],
        "lines": [{
            "schema_version": 1, "exam_id": "old_submission_id", "page_id": "p01", "line_id": "line_0001",
            "bbox": [10, 20, 210, 70], "reading_order": 1, "image_path": "legacy/crops/line_0001.png",
            "text": "Tiếng Việt có dấu", "status": "ok", "issues": [issue],
        }],
        "metadata": {"source": "synthetic legacy fixture"},
    }


def two_page_bundle():
    source = old_bundle()
    page = deepcopy(source["pages"][0])
    page.update(page_id="p02", page_index=2, original_image_path="legacy/p02.png", processed_image_path="legacy/p02_processed.png")
    source["pages"].append(page)
    line = deepcopy(source["lines"][0])
    line.update(page_id="p02", image_path="legacy/crops/p02_line.png")
    source["lines"].append(line)
    return source


class MigrationTests(unittest.TestCase):
    def test_migration_preserves_source_and_marks_unverified_formula_pipeline(self):
        source = old_bundle()
        result = migrate_v1_bundle(source)
        validate_bundle(result)
        self.assertEqual(result["migration"]["source_bundle"], source)
        self.assertIsNone(result["exam_id"])
        self.assertEqual(result["submission_id"], "legacy-submission-old_submission_id")
        self.assertEqual(result["text_lines"][0]["text"], "Tiếng Việt có dấu")
        self.assertEqual(result["text_lines"][0]["status"], "uncertain")
        self.assertEqual(result["stage"], "review")
        mfd = next(item for item in result["stage_outcomes"] if item["stage"] == "mfd")
        self.assertEqual(mfd["status"], "not_run")
        self.assertFalse(result["formula_regions"])

    def test_migration_rejects_unknown_stage_and_does_not_modify_source(self):
        source = old_bundle()
        original = deepcopy(source)
        source["stage"] = "future_stage"
        with self.assertRaises(MetadataValidationError):
            migrate_v1_bundle(source)
        source = original
        migrated = migrate_v1_bundle(source)
        self.assertEqual(source, original)
        self.assertIsNot(migrated["migration"]["source_bundle"], source)

    def test_migration_rejects_orphaned_legacy_lines(self):
        source = old_bundle()
        source["lines"][0]["page_id"] = "missing_page"
        with self.assertRaisesRegex(MetadataValidationError, "unknown page"):
            migrate_v1_bundle(source)

    def test_migration_preserves_explicit_page_and_line_order(self):
        source = two_page_bundle()
        line = deepcopy(source["lines"][0])
        line.update(line_id="line_0002", reading_order=2, image_path="legacy/crops/line_0002.png", text="Dòng tiếp theo.")
        source["lines"].insert(0, line)
        source["pages"].reverse()
        original = deepcopy(source)
        result = migrate_v1_bundle(source)
        self.assertEqual([(page["page_id"], page["page_index"]) for page in result["pages"]], [("p01", 1), ("p02", 2)])
        self.assertEqual([(line["line_id"], line["reading_order"]) for line in result["text_lines"] if line["page_id"] == "p01"], [("p01:line_0001", 1), ("p01:line_0002", 2)])
        self.assertEqual(source, original)
        self.assertEqual(result["migration"]["source_bundle"], original)
        validate_bundle(result)

    def test_migration_rejects_invalid_page_indices_without_renumbering(self):
        for index in (None, 1, 3, True, 2.0):
            with self.subTest(index=index):
                source = two_page_bundle()
                source["pages"][1]["page_index"] = index
                with self.assertRaisesRegex(MetadataValidationError, "page_index"):
                    migrate_v1_bundle(source)

    def test_migration_rejects_invalid_line_orders_without_renumbering(self):
        for order in (None, 0, 2, True, 1.0):
            with self.subTest(order=order):
                source = old_bundle()
                source["lines"][0]["reading_order"] = order
                with self.assertRaisesRegex(MetadataValidationError, "reading_order"):
                    migrate_v1_bundle(source)
        source = old_bundle()
        duplicate = deepcopy(source["lines"][0])
        duplicate.update(line_id="other_line", image_path="legacy/crops/other.png")
        source["lines"].append(duplicate)
        with self.assertRaisesRegex(MetadataValidationError, "reading_order"):
            migrate_v1_bundle(source)

    def test_migration_keeps_unknown_page_failure_without_inventing_decode_failure(self):
        source = old_bundle()
        source["pages"][0]["status"] = "failed"
        result = migrate_v1_bundle(source)
        self.assertEqual(result["pages"][0]["status"], "failed")
        preprocessing = next(item for item in result["stage_outcomes"] if item["stage"] == "preprocessing")
        self.assertEqual(preprocessing["status"], "review_required")
        self.assertEqual(result["images"][0]["status"], "ready")  # No evidence of a decode failure.
        self.assertEqual(result["migration"]["source_bundle"], source)
        self.assertEqual(result["text_lines"][0]["text"], source["lines"][0]["text"])
        validate_bundle(result)

    def test_migration_keeps_explicit_stage_failure_and_issue_refs(self):
        for stage in ("preprocessing", "segmentation", "ocr"):
            with self.subTest(stage=stage):
                source = old_bundle()
                source["pages"][0].update(status="failed", issues=[{
                    "code": "LEGACY_STAGE_FAILED", "stage": stage, "severity": "error",
                    "message": "Synthetic stage failure", "refs": [{"exam_id": source["exam_id"], "page_id": "p01", "line_id": "line_0001"}],
                }])
                result = migrate_v1_bundle(source)
                outcome = next(item for item in result["stage_outcomes"] if item["stage"] == stage)
                self.assertEqual(outcome["status"], "failed")
                issue = next(issue for issue in outcome["issues"] if issue["code"] == "LEGACY_STAGE_FAILED")
                self.assertEqual(issue["refs"], [{"type": "line", "id": "p01:line_0001"}])
                self.assertEqual(result["migration"]["source_bundle"], source)
                validate_bundle(result)

    def test_migration_preserves_decode_failure_and_other_pages_and_raw_text(self):
        source = two_page_bundle()
        source["pages"][0].update(status="failed", issues=[{
            "code": "IMAGE_DECODE_FAILED", "stage": "preprocessing", "severity": "error",
            "message": "Synthetic decode failure", "refs": [],
        }])
        source["pages"][1]["status"] = "blank"
        result = migrate_v1_bundle(source)
        self.assertEqual(len(result["pages"]), 2)
        self.assertEqual([page["status"] for page in result["pages"]], ["failed", "review_required"])
        original = next(image for image in result["images"] if image["image_id"] == "p01_original")
        self.assertEqual(original["status"], "failed")
        self.assertNotIn("size", original)
        self.assertEqual(result["migration"]["source_bundle"]["pages"][0]["original_size"], source["pages"][0]["original_size"])
        self.assertEqual([line["text"] for line in result["text_lines"]], [line["text"] for line in source["lines"]])
        self.assertTrue(all(line["status"] == "uncertain" for line in result["text_lines"]))
        self.assertFalse(any(outcome["status"] in ("success", "partial") for outcome in result["stage_outcomes"] if outcome["page_id"] == "p01"))
        self.assertTrue(all(outcome["status"] == "not_run" for outcome in result["stage_outcomes"] if outcome["stage"] in ("mfd", "formula_recognition", "masking")))
        validate_bundle(result)

    def test_imported_decode_failure_still_checks_declared_crop_bounds(self):
        source = old_bundle()
        source["pages"][0].update(status="failed", issues=[{
            "code": "IMAGE_DECODE_FAILED", "stage": "preprocessing", "severity": "error",
            "message": "Synthetic decode failure", "refs": [],
        }])
        source["lines"][0]["bbox"] = [10, 20, 900, 70]  # Source width is 800.
        with self.assertRaisesRegex(MetadataValidationError, "outside image dimensions"):
            migrate_v1_bundle(source)

    def test_migrated_bundle_cannot_claim_formula_detection_or_resolved_ocr(self):
        result = migrate_v1_bundle(old_bundle())
        result["stage_outcomes"][1].update(status="success", result_count=0, config_sha256="a" * 64, model_id="mfd", model_version="1")
        with self.assertRaisesRegex(MetadataValidationError, "formula processing"):
            validate_bundle(result)
        result = migrate_v1_bundle(old_bundle())
        result["text_lines"][0]["status"] = "ok"
        with self.assertRaisesRegex(MetadataValidationError, "remain uncertain"):
            validate_bundle(result)

    def test_migration_cli_writes_a_review_required_bundle(self):
        command = [sys.executable, "-m", "src.contracts.migrate_v1"]
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "legacy.json"
            target = Path(directory) / "migrated.json"
            data = two_page_bundle()
            data["pages"][0]["status"] = "failed"
            data["pages"].reverse()
            source.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            original_bytes = source.read_bytes()
            result = subprocess.run(command + [str(source), str(target)], cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            migrated = json.loads(target.read_text(encoding="utf-8"))
            validate_bundle(migrated)
            verified = subprocess.run([sys.executable, "-m", "src.contracts", str(target)], cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(verified.returncode, 0, verified.stderr)
            self.assertEqual(source.read_bytes(), original_bytes)
            self.assertEqual(migrated["migration"]["source_bundle"], data)
            self.assertEqual([(page["page_id"], page["page_index"]) for page in migrated["pages"]], [("p01", 1), ("p02", 2)])
            self.assertIn("review", result.stdout.lower())

    def test_migration_cli_rejects_invalid_order_without_writing_output(self):
        with tempfile.TemporaryDirectory() as directory:
            source, target = Path(directory) / "legacy.json", Path(directory) / "output.json"
            data = old_bundle()
            data["pages"][0]["page_index"] = 2
            source.write_text(json.dumps(data), encoding="utf-8")
            original_bytes = source.read_bytes()
            result = subprocess.run([sys.executable, "-m", "src.contracts.migrate_v1", str(source), str(target)], cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)
            self.assertIn("page_index", result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            self.assertFalse(target.exists())
            self.assertEqual(source.read_bytes(), original_bytes)

    def test_migration_cli_never_overwrites_its_source(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "legacy.json"
            source.write_text(json.dumps(old_bundle()), encoding="utf-8")
            original_bytes = source.read_bytes()
            alias = Path(directory) / "alias.json"
            alias.symlink_to(source)
            hardlink = Path(directory) / "hardlink.json"
            hardlink.hardlink_to(source)
            for target in (source, alias, hardlink):
                with self.subTest(target=target.name):
                    result = subprocess.run([sys.executable, "-m", "src.contracts.migrate_v1", str(source), str(target)], cwd=ROOT, capture_output=True, text=True)
                    self.assertEqual(result.returncode, 1)
                    self.assertIn("source", result.stderr)
                    self.assertEqual(source.read_bytes(), original_bytes)

    def test_migration_reports_malformed_issue_and_bbox_as_contract_errors(self):
        for issue in ({"code": "broken"}, {"code": "BROKEN", "stage": "ocr", "severity": "error", "message": "bad ref", "refs": [None]}):
            with self.subTest(issue=issue):
                source = old_bundle()
                source["pages"][0]["issues"] = [issue]
                with self.assertRaises(MetadataValidationError):
                    migrate_v1_bundle(source)
        source = old_bundle()
        source["lines"][0]["bbox"] = [10, 20, "bad", 70]
        with self.assertRaises(MetadataValidationError):
            migrate_v1_bundle(source)


if __name__ == "__main__":
    unittest.main()
