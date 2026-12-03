"""Structural and cross-record validation for OCR metadata schema."""

from functools import lru_cache
from datetime import datetime
import math
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker, validators

from .io import ensure_json_value, read_json, relative_path


class MetadataValidationError(ValueError):
    """Contract violation with the relevant record location or identity."""


SCHEMA_ROOT = Path(__file__).resolve().parents[2] / "schemas"
STAGES = ("preprocessing", "mfd", "formula_recognition", "masking", "segmentation", "ocr", "reconstruction", "review")
STAGE_ORDER = {stage: index for index, stage in enumerate(STAGES)}


def _is_number(checker, value):
    return type(value) is int or (type(value) is float and math.isfinite(value))


STRICT_TYPES = Draft202012Validator.TYPE_CHECKER.redefine(
    "integer", lambda checker, value: type(value) is int,
).redefine("number", _is_number)
StrictValidator = validators.extend(Draft202012Validator, type_checker=STRICT_TYPES)


@lru_cache(maxsize=16)
def _validator(name):
    names = {"bundle", "page", "image", "stage_outcome", "formula_region", "formula_prediction", "mask", "text_line", "text_segment", "layout", "revision"}
    if name not in names:
        raise MetadataValidationError(f"Unsupported schema: {name}")
    definitions = read_json(SCHEMA_ROOT / "definitions.schema.json")["$defs"]
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$defs": definitions,
        "$ref": f"#/$defs/{name}",
    }
    Draft202012Validator.check_schema(schema)
    return StrictValidator(schema, format_checker=FormatChecker())


def validate_structure(name, value):
    """Validate one record without checking references between records."""
    try:
        ensure_json_value(value)
    except ValueError as error:
        raise MetadataValidationError(str(error)) from error
    error = next(_validator(name).iter_errors(value), None)
    if error is not None:
        path = ".".join(map(str, error.absolute_path)) or "root"
        raise MetadataValidationError(f"schema.{name}.{path}: {error.message}")


def _unique(records, key, label):
    seen = set()
    for record in records:
        value = key(record)
        if value in seen:
            raise MetadataValidationError(f"{label}: duplicate identity {value!r}")
        seen.add(value)
    return seen


def _check_bbox(box, image, location, migration=None):
    size = image.get("size")
    if size is None and migration is not None and image["status"] == "failed":
        # Imported artifacts may predate a recorded decode failure. Use the
        # original declared geometry only for bounds; do not claim a ready image.
        page = next((page for page in migration["source_bundle"].get("pages", []) if page.get("page_id") == image["page_id"]), {})
        field = {"original": "original_size", "normalized": "processed_size"}.get(image["role"])
        size = page.get(field)
    if size is None:
        raise MetadataValidationError(f"{location}: referenced image has no dimensions")
    if not isinstance(size, dict) or any(type(size.get(field)) is not int or size[field] <= 0 for field in ("width", "height")):
        raise MetadataValidationError(f"{location}: invalid declared image dimensions")
    x0, y0, x1, y1 = box
    if not (0 <= x0 < x1 <= size["width"] and 0 <= y0 < y1 <= size["height"]):
        raise MetadataValidationError(f"{location}: bbox is empty or outside image dimensions")


def _check_transform(matrix, location):
    if matrix[2] != [0, 0, 1]:
        raise MetadataValidationError(f"{location}: affine matrix last row must be [0, 0, 1]")
    a, b = matrix[0][:2]
    c, d = matrix[1][:2]
    determinant = a * d - b * c
    if not math.isfinite(determinant) or determinant == 0:
        raise MetadataValidationError(f"{location}: transform is singular or outside numeric range")


def _check_issues(records, known, location):
    for record in records:
        for issue in record.get("issues", []):
            for ref in issue["refs"]:
                if ref["id"] not in known.get(ref["type"], set()):
                    raise MetadataValidationError(f"{location}: unresolved {ref['type']} reference {ref['id']!r}")


def _check_stage_prerequisites(page_ids, outcomes, formulas):
    for page_id in page_ids:
        has_formulas = any(item["page_id"] == page_id and item["disposition"] == "include" for item in formulas)
        for stage in STAGES[1:-1]:
            if outcomes[(page_id, stage)]["status"] not in ("success", "partial"):
                continue
            required = ["preprocessing"]
            if stage != "mfd":
                required.append("mfd")
            if stage in ("segmentation", "ocr", "reconstruction") and has_formulas:
                required.append("masking")
            if stage == "ocr":
                required.append("segmentation")
            for prerequisite in required:
                if outcomes[(page_id, prerequisite)]["status"] != "success":
                    raise MetadataValidationError(f"page {page_id}: {stage} requires successful {prerequisite}")
            if stage == "reconstruction":
                # Failed recognition may still be reconstructed with explicit markers.
                for prerequisite in ("segmentation", "ocr"):
                    if outcomes[(page_id, prerequisite)]["status"] == "not_run":
                        raise MetadataValidationError(f"page {page_id}: reconstruction requires recorded {prerequisite}")


def validate_bundle(value):
    """Validate a complete pipeline artifact without reading or changing images."""
    validate_structure("bundle", value)
    migration = value.get("migration")
    if migration is not None and (value.get("exam_id") is not None or value.get("stage") != "review"):
        raise MetadataValidationError("migration: imported bundles must have no exam_id and remain at review")
    if value.get("exam_id") is None and migration is None:
        raise MetadataValidationError("bundle.exam_id: null is allowed only for a migrated legacy bundle")
    pages = value["pages"]
    page_ids = _unique(pages, lambda item: item["page_id"], "pages")
    if sorted(item["page_index"] for item in pages) != list(range(1, len(pages) + 1)):
        raise MetadataValidationError("pages.page_index: values must be unique and contiguous from 1")
    page_map = {item["page_id"]: item for item in pages}

    images = value["images"]
    image_ids = _unique(images, lambda item: item["image_id"], "images")
    _unique(images, lambda item: item["revision_id"], "images.revision_id")
    image_map = {item["image_id"]: item for item in images}
    original_pages = []
    for image in images:
        location = f"image {image['image_id']}"
        if image["page_id"] not in page_ids:
            raise MetadataValidationError(f"{location}: unknown page")
        try:
            relative_path(image["path"])
        except ValueError as error:
            raise MetadataValidationError(f"{location}.path: {error}") from error
        if image["status"] == "ready" and "size" not in image:
            raise MetadataValidationError(f"{location}: ready image requires dimensions")
        if "sha256" in image and len(image["sha256"]) != 64:
            raise MetadataValidationError(f"{location}: invalid SHA-256")
        if image["status"] == "failed" and "size" in image:
            raise MetadataValidationError(f"{location}: failed decode must not invent dimensions")
        if image["role"] == "original":
            original_pages.append(image["page_id"])
            if "source_image_id" in image or "source_bbox" in image:
                raise MetadataValidationError(f"{location}: original image cannot have a derived source")
        elif "source_image_id" not in image:
            raise MetadataValidationError(f"{location}: derived image requires source_image_id")
        if "source_image_id" in image:
            source = image_map.get(image["source_image_id"])
            if source is None or source["page_id"] != image["page_id"]:
                raise MetadataValidationError(f"{location}: source image is missing or belongs to another page")
            if image["role"] in ("text_crop", "formula_crop"):
                if "source_bbox" not in image:
                    raise MetadataValidationError(f"{location}: crop requires source_bbox")
                _check_bbox(image["source_bbox"], source, location + ".source_bbox", migration)
                if image["status"] == "ready":
                    x0, y0, x1, y1 = image["source_bbox"]
                    if image["size"] != {"width": x1 - x0, "height": y1 - y0}:
                        raise MetadataValidationError(f"{location}: crop dimensions do not match source_bbox")
                if image["role"] == "formula_crop" and source["role"] in ("masked", "text_crop", "formula_crop"):
                    raise MetadataValidationError(f"{location}: formula crop must come from an unmasked page image")
                if image["role"] == "text_crop" and source["role"] not in ("masked", "normalized", "edited"):
                    raise MetadataValidationError(f"{location}: text crop must come from a page image")
            if image["role"] == "masked" and ("size" not in source or image.get("size") != source.get("size")):
                raise MetadataValidationError(f"{location}: masked image must preserve source dimensions")
            if image["role"] == "masked" and source["role"] in ("masked", "text_crop", "formula_crop"):
                raise MetadataValidationError(f"{location}: masking must derive from an unmasked page image")
        if image["role"] in ("normalized", "masked") and "transform" not in image:
            raise MetadataValidationError(f"{location}: derived page image requires an explicit coordinate transform")
        if image["role"] == "masked" and image["transform"] != [[1, 0, 0], [0, 1, 0], [0, 0, 1]]:
            raise MetadataValidationError(f"{location}: masked image requires an identity transform in its source frame")
        if "transform" in image:
            _check_transform(image["transform"], location + ".transform")
    if sorted(original_pages) != sorted(page_ids):
        raise MetadataValidationError("images: each page must have exactly one original image")

    outcomes = value["stage_outcomes"]
    outcome_keys = _unique(outcomes, lambda item: (item["page_id"], item["stage"]), "stage_outcomes")
    outcome_map = {(item["page_id"], item["stage"]): item for item in outcomes}
    expected = {(page_id, stage) for page_id in page_ids for stage in STAGES}
    if outcome_keys != expected:
        raise MetadataValidationError("stage_outcomes: every page must explicitly record every stage, including not_run")
    for outcome in outcomes:
        if outcome["status"] == "success" and "result_count" not in outcome:
            raise MetadataValidationError(f"{outcome['page_id']}/{outcome['stage']}: success requires result_count, including zero")
        if outcome["status"] in ("success", "partial", "failed") and outcome["stage"] != "review" and "config_sha256" not in outcome and not (migration is not None and outcome["status"] == "failed"):
            raise MetadataValidationError(f"{outcome['page_id']}/{outcome['stage']}: processing outcome requires configuration fingerprint")
        if outcome["status"] in ("success", "partial") and outcome["stage"] in ("mfd", "formula_recognition", "ocr") and not all(outcome.get(field) for field in ("model_id", "model_version")):
            raise MetadataValidationError(f"{outcome['page_id']}/{outcome['stage']}: inference outcome requires model identity and version")
        if STAGE_ORDER[outcome["stage"]] > STAGE_ORDER[value["stage"]] and outcome["status"] != "not_run":
            raise MetadataValidationError(f"{outcome['page_id']}/{outcome['stage']}: stage is beyond the bundle's recorded stage")
        if outcome["status"] == "success" and any(issue["severity"] == "error" for issue in outcome["issues"]):
            raise MetadataValidationError(f"{outcome['page_id']}/{outcome['stage']}: success cannot carry an error issue")
        if outcome["status"] in ("failed", "partial", "review_required") and not any(issue["severity"] == "error" for issue in outcome["issues"]):
            raise MetadataValidationError(f"{outcome['page_id']}/{outcome['stage']}: non-success outcome requires an error issue")
        if outcome["stage"] == "mfd" and outcome["status"] == "success" and "result_count" not in outcome:
            raise MetadataValidationError(f"{outcome['page_id']}/mfd: successful detection must record result_count, including zero")

    if migration is not None:
        if any(page["status"] not in ("failed", "review_required") for page in pages):
            raise MetadataValidationError("migration: every imported page must remain failed or require human review")
        for page_id in page_ids:
            if outcome_map[(page_id, "review")]["status"] != "review_required":
                raise MetadataValidationError(f"migration: page {page_id} review outcome must remain required")
            if any(outcome_map[(page_id, stage)]["status"] != "not_run" for stage in ("mfd", "formula_recognition", "masking")):
                raise MetadataValidationError(f"migration: page {page_id} formula processing cannot be inferred from legacy data")
        if any(value[field] for field in ("formula_regions", "formula_predictions", "masks", "layouts")):
            raise MetadataValidationError("migration: formula records/layout cannot be inferred from legacy data")
        if any(line["status"] != "uncertain" for line in value["text_lines"]):
            raise MetadataValidationError("migration: imported OCR lines must remain uncertain until reviewed")

    formulas = value["formula_regions"]
    _check_stage_prerequisites(page_ids, outcome_map, formulas)
    formula_ids = _unique(formulas, lambda item: item["formula_id"], "formula_regions")
    formula_map = {item["formula_id"]: item for item in formulas}
    for formula in formulas:
        if formula["page_id"] not in page_ids or formula["image_id"] not in image_ids:
            raise MetadataValidationError(f"formula {formula['formula_id']}: unresolved page or image")
        source = image_map[formula["image_id"]]
        if source["page_id"] != formula["page_id"] or source["role"] in ("masked", "text_crop", "formula_crop"):
            raise MetadataValidationError(f"formula {formula['formula_id']}: detection must reference an unmasked page image")
        _check_bbox(formula["bbox"], source, f"formula {formula['formula_id']}.bbox")
        crop = image_map.get(formula["crop_image_id"])
        if crop is None or crop["role"] != "formula_crop" or crop.get("source_image_id") != formula["image_id"] or crop.get("source_bbox") != formula["bbox"]:
            raise MetadataValidationError(f"formula {formula['formula_id']}: crop must match its unmasked region")
        if formula["disposition"] == "excluded" and "exclusion_reason" not in formula:
            raise MetadataValidationError(f"formula {formula['formula_id']}: excluded region requires a reason")
    for index, first in enumerate(formulas):
        for second in formulas[index + 1:]:
            if first["page_id"] != second["page_id"] or first["image_id"] != second["image_id"]:
                continue
            a0, b0, a1, b1 = first["bbox"]
            c0, d0, c1, d1 = second["bbox"]
            overlaps = max(a0, c0) < min(a1, c1) and max(b0, d0) < min(b1, d1)
            if overlaps and not any(issue["severity"] in ("warning", "error") for issue in first["issues"] + second["issues"]):
                raise MetadataValidationError(f"formula regions {first['formula_id']} and {second['formula_id']} overlap without a review issue")
    for page_id in page_ids:
        mfd = outcome_map[(page_id, "mfd")]
        count = sum(item["page_id"] == page_id for item in formulas)
        if mfd["status"] == "success" and mfd["result_count"] != count:
            raise MetadataValidationError(f"page {page_id}: MFD result_count does not match detected regions")
        if mfd["status"] not in ("success", "not_run"):
            for stage in STAGES[STAGE_ORDER["formula_recognition"]:STAGE_ORDER["reconstruction"] + 1]:
                later = outcome_map[(page_id, stage)]["status"]
                if later in ("success", "partial"):
                    raise MetadataValidationError(f"page {page_id}: {stage} cannot succeed after unresolved MFD failure")
        if mfd["status"] == "success" and not any(image["page_id"] == page_id and image["role"] == "normalized" and image["status"] == "ready" for image in images):
            raise MetadataValidationError(f"page {page_id}: successful MFD requires a ready normalized image")

    for page_id in page_ids:
        page_formulas = [item for item in formulas if item["page_id"] == page_id]
        recognition = outcome_map[(page_id, "formula_recognition")]
        page_predictions = [item for item in value["formula_predictions"] if item["formula_id"] in {formula["formula_id"] for formula in page_formulas}]
        if recognition["status"] == "success" and recognition.get("result_count") != sum(item["status"] == "ok" for item in page_predictions):
            raise MetadataValidationError(f"page {page_id}: formula recognition count does not match successful predictions")
        if recognition["status"] == "success" and len(page_predictions) != len(page_formulas):
            raise MetadataValidationError(f"page {page_id}: successful formula recognition requires one prediction per region")

    predictions = value["formula_predictions"]
    _unique(predictions, lambda item: item["formula_id"], "formula_predictions")
    predictions_by_id = {item["formula_id"]: item for item in predictions}
    for prediction in predictions:
        if prediction["formula_id"] not in formula_ids:
            raise MetadataValidationError(f"formula prediction references unknown formula {prediction['formula_id']!r}")
        if prediction["status"] == "ok" and not prediction["raw_output"].strip():
            raise MetadataValidationError(f"formula {prediction['formula_id']}: ok prediction requires output")
        if prediction["status"] in ("empty_prediction", "uncertain", "failed") and not any(issue["severity"] == "error" for issue in prediction["issues"]):
            raise MetadataValidationError(f"formula {prediction['formula_id']}: unresolved prediction requires an error issue")

    masks = value["masks"]
    mask_ids = _unique(masks, lambda item: item["mask_id"], "masks")
    for mask in masks:
        source = image_map.get(mask["source_image_id"])
        derived = image_map.get(mask["masked_image_id"])
        if source is None or derived is None or source["page_id"] != mask["page_id"] or derived["page_id"] != mask["page_id"] or source["role"] in ("masked", "text_crop", "formula_crop") or derived["role"] != "masked":
            raise MetadataValidationError(f"mask {mask['mask_id']}: source/derived image references are invalid")
        if mask["mask_id"] not in derived.get("mask_ids", []):
            raise MetadataValidationError(f"mask {mask['mask_id']}: derived image must link back to mask")
        if derived.get("source_image_id") != mask["source_image_id"]:
            raise MetadataValidationError(f"mask {mask['mask_id']}: derived image and mask must reference the same source")
        seen_regions = set()
        for region in mask["regions"]:
            formula = formula_map.get(region["formula_id"])
            if formula is None or formula["page_id"] != mask["page_id"] or formula["image_id"] != mask["source_image_id"] or region["bbox"] != formula["bbox"]:
                raise MetadataValidationError(f"mask {mask['mask_id']}: region geometry/reference mismatch")
            if region["formula_id"] in seen_regions:
                raise MetadataValidationError(f"mask {mask['mask_id']}: duplicate region")
            seen_regions.add(region["formula_id"])
            _check_bbox(region["mask_bbox"], source, f"mask {mask['mask_id']}.mask_bbox")
            x0, y0, x1, y1 = region["bbox"]
            top, right, bottom, left = region["padding"]
            expected_mask_bbox = [max(0, x0 - left), max(0, y0 - top), min(source["size"]["width"], x1 + right), min(source["size"]["height"], y1 + bottom)]
            if region["mask_bbox"] != expected_mask_bbox:
                raise MetadataValidationError(f"mask {mask['mask_id']}: mask_bbox must record the padded, clipped geometry")
        if mask["safety_status"] == "safe" and not mask.get("safety_evidence"):
            raise MetadataValidationError(f"mask {mask['mask_id']}: safe status requires explicit verification evidence")
    for page_id in page_ids:
        page_masks = [item for item in masks if item["page_id"] == page_id]
        masking = outcome_map[(page_id, "masking")]
        included = {item["formula_id"] for item in formulas if item["page_id"] == page_id and item["disposition"] == "include"}
        masked_regions = {region["formula_id"] for mask in page_masks for region in mask["regions"]}
        if masking["status"] == "success" and masking.get("result_count") != len(page_masks):
            raise MetadataValidationError(f"page {page_id}: masking result_count does not match mask records")
        if masking["status"] == "success" and included != masked_regions:
            raise MetadataValidationError(f"page {page_id}: successful masking must link every included formula exactly once")
        if len(masked_regions) != sum(len(mask["regions"]) for mask in page_masks):
            raise MetadataValidationError(f"page {page_id}: duplicate formula region across masks")
        if len(page_masks) > 1:
            raise MetadataValidationError(f"page {page_id}: supports one derived mask record per page")

    lines = value["text_lines"]
    line_ids = _unique(lines, lambda item: item["line_id"], "text_lines")
    line_map = {item["line_id"]: item for item in lines}
    line_orders = {page_id: [] for page_id in page_ids}
    for line in lines:
        image = image_map.get(line["image_id"])
        if line["page_id"] not in page_ids or image is None or image["page_id"] != line["page_id"] or image["role"] not in ("masked", "normalized", "edited"):
            raise MetadataValidationError(f"line {line['line_id']}: invalid page/text image reference")
        if migration is None and outcome_map[(line["page_id"], "mfd")]["status"] != "success":
            raise MetadataValidationError(f"line {line['line_id']}: text OCR requires successful mfd")
        if image["role"] != "masked" and any(item["page_id"] == line["page_id"] and item["disposition"] == "include" for item in formulas):
            raise MetadataValidationError(f"line {line['line_id']}: formula page must OCR text from a masked image")
        if image["role"] == "masked" and (outcome_map[(line["page_id"], "masking")]["status"] != "success" or not any(mask["masked_image_id"] == image["image_id"] for mask in masks)):
            raise MetadataValidationError(f"line {line['line_id']}: masked text input requires successful masking and a linked mask record")
        _check_bbox(line["bbox"], image, f"line {line['line_id']}.bbox", migration)
        crop = image_map.get(line["crop_image_id"])
        if crop is None or crop["role"] != "text_crop" or crop.get("source_image_id") != line["image_id"] or crop.get("source_bbox") != line["bbox"]:
            raise MetadataValidationError(f"line {line['line_id']}: crop must match line image and bbox")
        if line["status"] == "ok" and not line["text"].strip():
            raise MetadataValidationError(f"line {line['line_id']}: ok status requires nonblank text")
        if line["status"] in ("empty_prediction", "uncertain", "failed") and not any(issue["severity"] == "error" for issue in line["issues"]):
            raise MetadataValidationError(f"line {line['line_id']}: unresolved OCR requires an error issue")
        line_orders[line["page_id"]].append(line["reading_order"])
    for page_id, orders in line_orders.items():
        if sorted(orders) != list(range(1, len(orders) + 1)):
            raise MetadataValidationError(f"page {page_id}: text reading_order must be contiguous from 1")
        for stage, expected_count in (("segmentation", len(orders)), ("ocr", len(orders))):
            outcome = outcome_map[(page_id, stage)]
            if outcome["status"] == "success" and outcome.get("result_count") != expected_count:
                raise MetadataValidationError(f"page {page_id}: {stage} result_count does not match text lines")
        page = page_map[page_id]
        if page["status"] in ("failed", "review_required") and not any(issue["severity"] == "error" for issue in page["issues"]):
            raise MetadataValidationError(f"page {page_id}: failed/review_required status requires an error issue")
        if page["status"] == "blank" and (orders or any(item["page_id"] == page_id for item in formulas)):
            raise MetadataValidationError(f"page {page_id}: blank page cannot contain recognized text or formulas")
        if page["status"] == "blank" and (outcome_map[(page_id, "mfd")]["status"] != "success" or outcome_map[(page_id, "mfd")].get("result_count") != 0):
            raise MetadataValidationError(f"page {page_id}: blank status requires successful MFD with zero regions")

    segments = value["text_segments"]
    segment_ids = _unique(segments, lambda item: item["segment_id"], "text_segments")
    for segment in segments:
        if segment["line_id"] not in line_ids:
            raise MetadataValidationError(f"segment {segment['segment_id']}: unknown line")
    for page_id in page_ids:
        if outcome_map[(page_id, "reconstruction")]["status"] == "success":
            page_lines = {item["line_id"] for item in lines if item["page_id"] == page_id}
            segmented_lines = {item["line_id"] for item in segments if item["line_id"] in page_lines}
            if page_lines != segmented_lines:
                raise MetadataValidationError(f"page {page_id}: each text line needs at least one segment in a completed layout")
            for line_id in page_lines:
                joined = "".join(item["text"] for item in segments if item["line_id"] == line_id)
                if joined != line_map[line_id]["text"]:
                    raise MetadataValidationError(f"line {line_id}: text segments must preserve the raw OCR text")
    layouts = value["layouts"]
    _unique(layouts, lambda item: item["page_id"], "layouts")
    layout_pages = set()
    block_ids, item_ids_global = set(), set()
    for layout in layouts:
        page_id = layout["page_id"]
        if page_id not in page_ids:
            raise MetadataValidationError(f"layout: unknown page {page_id!r}")
        layout_pages.add(page_id)
        blocks = layout["blocks"]
        if sorted(item["block_order"] for item in blocks) != list(range(1, len(blocks) + 1)):
            raise MetadataValidationError(f"layout {page_id}: block_order must be contiguous from 1")
        current_block_ids = _unique(blocks, lambda item: item["block_id"], f"layout {page_id}.blocks")
        if block_ids.intersection(current_block_ids):
            raise MetadataValidationError("layout: duplicate block identity across pages")
        block_ids.update(current_block_ids)
        item_ids, placed_formulas, placed_segments = set(), [], []
        for block in sorted(blocks, key=lambda item: item["block_order"]):
            if any(item["kind"] == "formula" and formula_map.get(item["formula_id"], {}).get("kind") == "display" for item in block["items"]):
                if any(item["kind"] != "formula" for item in block["items"]):
                    raise MetadataValidationError(f"layout {page_id}: display formulas must occupy a separate block")
            for item in block["items"]:
                if item["item_id"] in item_ids:
                    raise MetadataValidationError(f"layout {page_id}: duplicate item id")
                item_ids.add(item["item_id"])
                if item["item_id"] in item_ids_global:
                    raise MetadataValidationError("layout: duplicate item identity across pages")
                item_ids_global.add(item["item_id"])
                if item["kind"] == "text":
                    segment = next((record for record in segments if record["segment_id"] == item["segment_id"]), None)
                    if segment is None or segment["line_id"] not in line_map or line_map[segment["line_id"]]["page_id"] != page_id:
                        raise MetadataValidationError(f"layout {page_id}: text item references unknown/foreign segment")
                    placed_segments.append(segment["segment_id"])
                else:
                    formula_id = item["formula_id"]
                    formula = formula_map.get(formula_id)
                    if formula is None or formula["page_id"] != page_id or formula["disposition"] != "include":
                        raise MetadataValidationError(f"layout {page_id}: formula item references unknown/foreign/excluded formula")
                    prediction = predictions_by_id.get(formula_id)
                    if item["resolution"] == "recognized" and (prediction is None or prediction["status"] != "ok"):
                        raise MetadataValidationError(f"layout {page_id}: recognized formula requires successful prediction")
                    if item["resolution"] == "unresolved" and (prediction is None or prediction["status"] == "ok"):
                        raise MetadataValidationError(f"layout {page_id}: unresolved formula requires failed/uncertain prediction")
                    placed_formulas.append(formula_id)
        expected_formulas = [item["formula_id"] for item in formulas if item["page_id"] == page_id and item["disposition"] == "include"]
        if outcome_map[(page_id, "reconstruction")]["status"] == "success":
            if sorted(placed_formulas) != sorted(expected_formulas):
                raise MetadataValidationError(f"layout {page_id}: each included formula must appear exactly once")
            expected_segments = [item["segment_id"] for item in segments if line_map[item["line_id"]]["page_id"] == page_id]
            if sorted(placed_segments) != sorted(expected_segments):
                raise MetadataValidationError(f"layout {page_id}: each text segment must appear exactly once")
            ordered_lines = sorted((line for line in lines if line["page_id"] == page_id), key=lambda item: item["reading_order"])
            expected_order = [segment["segment_id"] for line in ordered_lines for segment in segments if segment["line_id"] == line["line_id"]]
            if placed_segments != expected_order:
                raise MetadataValidationError(f"layout {page_id}: text segments violate line/segment reading order")
            if outcome_map[(page_id, "reconstruction")].get("result_count") != len(blocks):
                raise MetadataValidationError(f"layout {page_id}: reconstruction result_count must equal block count")
    for page_id in page_ids:
        if outcome_map[(page_id, "reconstruction")]["status"] == "success" and page_id not in layout_pages:
            raise MetadataValidationError(f"page {page_id}: successful reconstruction requires layout, including an empty layout for blank page")

    revisions = value["revisions"]
    revision_ids = _unique(revisions, lambda item: item["revision_id"], "revisions")
    valid_targets = {"line": line_ids, "formula": formula_ids}
    for revision in revisions:
        if revision["target_id"] not in valid_targets[revision["target_type"]]:
            raise MetadataValidationError(f"revision {revision['revision_id']}: unknown target")
        if revision["parent_revision_id"] is not None and revision["parent_revision_id"] not in revision_ids:
            raise MetadataValidationError(f"revision {revision['revision_id']}: unknown parent revision")
        if revision["action"] == "approved" and revision["parent_revision_id"] is None:
            raise MetadataValidationError(f"revision {revision['revision_id']}: approval must refer to the revision reviewed")
        if revision["parent_revision_id"] is not None:
            parent = next(item for item in revisions if item["revision_id"] == revision["parent_revision_id"])
            if (parent["target_type"], parent["target_id"]) != (revision["target_type"], revision["target_id"]):
                raise MetadataValidationError(f"revision {revision['revision_id']}: parent targets another record")
            parent_time = datetime.fromisoformat(parent["created_at"].replace("Z", "+00:00"))
            revision_time = datetime.fromisoformat(revision["created_at"].replace("Z", "+00:00"))
            if parent_time >= revision_time:
                raise MetadataValidationError(f"revision {revision['revision_id']}: parent must precede child")
            if revision["action"] == "approved" and parent["action"] != "corrected":
                raise MetadataValidationError(f"revision {revision['revision_id']}: approval must refer to a correction")
            if revision["action"] == "approved" and parent["input_snapshot_sha256"] != revision["input_snapshot_sha256"]:
                raise MetadataValidationError(f"revision {revision['revision_id']}: approval snapshot differs from reviewed correction")
    target_pages = {"line": {item["line_id"]: item["page_id"] for item in lines}, "formula": {item["formula_id"]: item["page_id"] for item in formulas}}
    for page_id in page_ids:
        review = outcome_map[(page_id, "review")]
        page_revisions = [item for item in revisions if target_pages[item["target_type"]][item["target_id"]] == page_id]
        if review["status"] == "success" and review["result_count"] != len(page_revisions):
            raise MetadataValidationError(f"page {page_id}: review result_count does not match revision records")
    known_refs = {"page": page_ids, "image": image_ids, "formula": formula_ids, "line": line_ids, "segment": segment_ids, "mask": mask_ids, "revision": revision_ids}
    _check_issues(pages + images + outcomes + formulas + predictions + masks + lines + segments, known_refs, "issues")
    return None


def validate_current_snapshot(bundle, current_snapshot_sha256):
    """Reject stale bundle inputs using a current hash supplied by the caller."""
    validate_bundle(bundle)
    if current_snapshot_sha256 != bundle["input_snapshot_sha256"]:
        raise MetadataValidationError("bundle is stale: input snapshot does not match current inputs")


def validate_revision_currentness(bundle, revision_id, current_snapshot_sha256):
    """Check one approval/correction revision against caller-provided current inputs."""
    validate_current_snapshot(bundle, current_snapshot_sha256)
    revision = next((item for item in bundle["revisions"] if item["revision_id"] == revision_id), None)
    if revision is None:
        raise MetadataValidationError(f"unknown revision {revision_id!r}")
    if revision["input_snapshot_sha256"] != current_snapshot_sha256:
        raise MetadataValidationError(f"revision {revision_id!r} is stale for current inputs")
