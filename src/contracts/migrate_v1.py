"""One-way importer for saved metadata bundles from the removed v1 contract."""

import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path

from .io import ensure_json_value, read_json, write_json
from .validators import MetadataValidationError, validate_bundle, validate_structure


STAGES = ("preprocessing", "mfd", "formula_recognition", "masking", "segmentation", "ocr", "reconstruction", "review")
REVIEW_ISSUE = {
    "code": "LEGACY_IMPORT_REVIEW_REQUIRED",
    "stage": "review",
    "severity": "error",
    "message": "Imported OCR data is unverified; review against the original page before use.",
    "refs": [],
}


def _legacy_issue():
    return deepcopy(REVIEW_ISSUE)


def _ordered_records(records, field, location):
    order = [item.get(field) for item in records]
    if any(type(value) is not int for value in order) or sorted(order) != list(range(1, len(records) + 1)):
        raise MetadataValidationError(f"{location}.{field}: expected unique integer values contiguous from 1")
    return sorted(records, key=lambda item: item[field])


def _import_issues(issues, source_exam_id):
    """Retain legacy issue details while translating page-scoped line refs."""
    if not isinstance(issues, list):
        raise MetadataValidationError("Legacy issues must be an array")
    converted = deepcopy(issues)
    for issue in converted:
        if not isinstance(issue, dict) or any(not isinstance(issue.get(field), str) or not issue[field].strip() for field in ("code", "stage", "severity", "message")) or not isinstance(issue.get("refs"), list):
            raise MetadataValidationError("Legacy issue requires code, stage, severity, message and refs")
        for ref in issue["refs"]:
            if not isinstance(ref, dict) or any(not isinstance(ref.get(field), str) or not ref[field].strip() for field in ("exam_id", "page_id", "line_id")) or ref["exam_id"] != source_exam_id:
                raise MetadataValidationError("Legacy issue has an invalid or foreign submission reference")
        issue["refs"] = [
            {"type": "line", "id": f"{ref['page_id']}:{ref['line_id']}"}
            for ref in issue["refs"]
        ]
    return converted


def _page_outcomes(page, issues, source_stage, line_count):
    outcomes = []
    for stage in STAGES:
        errors = [issue for issue in issues if issue["stage"] == stage and issue["severity"] == "error"]
        outcome = {"page_id": page["page_id"], "stage": stage, "status": "not_run", "issues": []}
        if stage in ("mfd", "formula_recognition", "masking", "reconstruction"):
            pass  # The legacy contract records no execution evidence for these stages.
        elif stage == "review":
            outcome.update(status="review_required", issues=[_legacy_issue()])
        elif errors:
            outcome.update(status="failed", issues=deepcopy(errors))
        elif stage == "preprocessing" and page["status"] in ("ok", "blank"):
            outcome.update(status="success", result_count=1)
        elif stage == "preprocessing" or stage == "segmentation" or source_stage == "ocr":
            outcome.update(status="review_required", issues=[_legacy_issue()])
        if stage == "preprocessing":
            outcome["config_sha256"] = page["preprocessing_sha256"]
        if stage in ("segmentation", "ocr") and outcome["status"] == "review_required":
            outcome["result_count"] = line_count
        outcomes.append(outcome)
    return outcomes


def migrate_v1_bundle(source):
    """Convert a stored v1 bundle to the current contract, preserving it verbatim.

    Imported OCR is always uncertain and requires human review. Since v1 did not
    record formula detection, formula-related stages remain ``not_run``.
    """
    ensure_json_value(source)
    if not isinstance(source, dict) or source.get("schema_version") != 1:
        raise MetadataValidationError("Expected a saved schema_version 1 bundle")
    source_stage = source.get("stage")
    if source_stage not in ("segmentation", "ocr"):
        raise MetadataValidationError("Legacy stage must be segmentation or ocr")
    source_exam_id = source.get("exam_id")
    if not isinstance(source_exam_id, str) or not source_exam_id.strip():
        raise MetadataValidationError("Legacy exam_id is required to identify the source submission")
    pages = source.get("pages")
    lines = source.get("lines", [])
    if not isinstance(pages, list) or not pages:
        raise MetadataValidationError("Legacy bundle must contain at least one page")
    if not isinstance(lines, list) or any(not isinstance(line, dict) for line in lines):
        raise MetadataValidationError("Legacy lines must be an array of objects")
    if any(not isinstance(page, dict) for page in pages):
        raise MetadataValidationError("Legacy pages must be an array of objects")
    pages = _ordered_records(pages, "page_index", "legacy pages")
    if any(not isinstance(page.get("page_id"), str) or not page["page_id"].strip() for page in pages):
        raise MetadataValidationError("Legacy pages require nonempty page_id values")
    page_id_set = {page["page_id"] for page in pages}
    if any(line.get("page_id") not in page_id_set for line in lines):
        raise MetadataValidationError("Legacy line references an unknown page")
    if any(line.get("exam_id", source_exam_id) != source_exam_id for line in lines):
        raise MetadataValidationError("Legacy line exam_id does not match its bundle")

    run_id = source.get("run_id")
    if not isinstance(run_id, str) or not run_id.strip():
        raise MetadataValidationError("Legacy run_id is required")
    snapshot = hashlib.sha256(json.dumps(source, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")).hexdigest()
    submission_id = f"legacy-submission-{source_exam_id}"
    converted_pages, images, outcomes, text_lines = [], [], [], []
    page_index_by_id = {}
    for old_page in pages:
        page_index = old_page["page_index"]
        page_id = old_page.get("page_id")
        if not isinstance(page_id, str) or not page_id.strip() or page_id in page_index_by_id:
            raise MetadataValidationError("Legacy pages require unique nonempty page_id values")
        page_index_by_id[page_id] = page_index
        original_size = old_page.get("original_size")
        processed_size = old_page.get("processed_size")
        if not isinstance(original_size, dict) or not isinstance(processed_size, dict):
            raise MetadataValidationError(f"Legacy page {page_id}: original and processed dimensions are required")
        preprocessing_hash = old_page.get("preprocessing_sha256")
        original_hash = old_page.get("original_sha256")
        if not isinstance(preprocessing_hash, str) or not isinstance(original_hash, str):
            raise MetadataValidationError(f"Legacy page {page_id}: preprocessing and original image hashes are required")
        original_path = old_page.get("original_image_path")
        processed_path = old_page.get("processed_image_path")
        if not isinstance(original_path, str) or not isinstance(processed_path, str):
            raise MetadataValidationError(f"Legacy page {page_id}: original image path is required")
        original_id, normalized_id = f"{page_id}_original", f"{page_id}_normalized"
        if old_page.get("status") not in ("ok", "blank", "failed", "review_required"):
            raise MetadataValidationError(f"Legacy page {page_id}: unknown status")
        old_page_lines = [line for line in lines if line.get("page_id") == page_id]
        page_issues = _import_issues(old_page.get("issues", []), source_exam_id)
        line_issues = [issue for line in old_page_lines for issue in _import_issues(line.get("issues", []), source_exam_id)]
        issues = page_issues + line_issues
        decode_failed = any(issue["code"] == "IMAGE_DECODE_FAILED" and issue["stage"] == "preprocessing" and issue["severity"] == "error" for issue in issues)
        page_failed = old_page["status"] == "failed" or decode_failed
        converted_pages.append({"page_id": page_id, "page_index": page_index, "status": "failed" if page_failed else "review_required", "issues": page_issues + [_legacy_issue()]})
        images.append({
            "image_id": original_id, "revision_id": f"{page_id}_original_revision", "page_id": page_id,
            "role": "original", "path": original_path, "status": "ready", "size": deepcopy(original_size),
            "sha256": original_hash,
        })
        transform = old_page.get("original_to_processed")
        images.append({
            "image_id": normalized_id, "revision_id": f"{page_id}_normalized_revision", "page_id": page_id,
            "role": "normalized", "path": processed_path, "status": "ready", "size": deepcopy(processed_size),
            "source_image_id": original_id, "transform": deepcopy(transform),
        })
        for old_line in _ordered_records(old_page_lines, "reading_order", f"legacy page {page_id}"):
            old_id = old_line.get("line_id")
            bbox = old_line.get("bbox")
            crop_path = old_line.get("image_path")
            if not isinstance(old_id, str) or not isinstance(bbox, list) or not isinstance(crop_path, str):
                raise MetadataValidationError(f"Legacy page {page_id}: each line needs id, bbox, and crop path")
            if len(bbox) != 4 or any(type(coordinate) is not int or coordinate < 0 for coordinate in bbox):
                raise MetadataValidationError(f"Legacy page {page_id}, line {old_id}: bbox must contain four nonnegative integer coordinates")
            line_id = f"{page_id}:{old_id}"
            crop_id = f"{line_id}_crop"
            x0, y0, x1, y1 = bbox
            images.append({
                "image_id": crop_id, "revision_id": f"{crop_id}_revision", "page_id": page_id,
                "role": "text_crop", "path": crop_path, "status": "ready",
                "size": {"width": x1 - x0, "height": y1 - y0},
                "source_image_id": normalized_id, "source_bbox": deepcopy(bbox),
            })
            text_lines.append({
                "line_id": line_id, "page_id": page_id, "image_id": normalized_id,
                "bbox": deepcopy(bbox), "crop_image_id": crop_id, "reading_order": old_line["reading_order"],
                "text": old_line.get("text", ""), "status": "uncertain", "confidence": None,
                "issues": _import_issues(old_line.get("issues", []), source_exam_id) + [_legacy_issue()],
            })
        outcomes.extend(_page_outcomes(old_page, issues, source_stage, len(old_page_lines)))
        if decode_failed:
            for image in images:
                if image["page_id"] == page_id:
                    validate_structure("image", image)
                    image["status"] = "failed"
                    image.pop("size", None)

    converted = {
        "schema_version": 2,
        "exam_id": None,
        "submission_id": submission_id,
        "run_id": f"migration-{run_id}",
        "input_snapshot_sha256": snapshot,
        "stage": "review",
        "migration": {
            "source_schema_version": 1,
            "source_exam_id": source_exam_id,
            "source_run_id": run_id,
            "source_stage": source_stage,
            "status": "needs_review",
            "source_bundle": deepcopy(source),
        },
        "pages": converted_pages,
        "images": images,
        "stage_outcomes": outcomes,
        "formula_regions": [], "formula_predictions": [], "masks": [],
        "text_lines": text_lines, "text_segments": [], "layouts": [], "revisions": [],
    }
    validate_bundle(converted)
    return converted


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", help="saved legacy JSON bundle")
    parser.add_argument("destination", help="path for the review-required migrated bundle")
    args = parser.parse_args()
    try:
        source_path, destination_path = Path(args.source), Path(args.destination)
        if source_path.resolve() == destination_path.resolve() or (destination_path.exists() and source_path.samefile(destination_path)):
            raise MetadataValidationError("Migration destination must differ from the source artifact")
        converted = migrate_v1_bundle(read_json(args.source))
        write_json(args.destination, converted)
    except (ValueError, OSError) as error:
        parser.exit(1, f"Migration failed: {error}\n")
    print(f"Imported {len(converted['pages'])} pages; human review required before use.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
