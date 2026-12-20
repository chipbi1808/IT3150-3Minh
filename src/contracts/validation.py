"""Structural and cross-record validation for OCR metadata schema."""

import math
from functools import lru_cache
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker, validators

from .io import ensure_json_value, read_json, relative_path


class MetadataValidationError(ValueError):
    """Contract violation with the relevant record location or identity."""


SCHEMA_ROOT = Path(__file__).resolve().parents[2] / "schemas"


def _is_number(checker, value):
    return type(value) is int or (type(value) is float and math.isfinite(value))


STRICT_TYPES = Draft202012Validator.TYPE_CHECKER.redefine(
    "integer",
    lambda checker, value: type(value) is int,
).redefine("number", _is_number)
StrictValidator = validators.extend(Draft202012Validator, type_checker=STRICT_TYPES)


@lru_cache(maxsize=16)
def _validator(name):
    names = {
        "bundle",
        "page",
        "image",
        "stage_outcome",
        "formula_region",
        "formula_prediction",
        "mask",
        "text_line",
        "text_segment",
        "layout",
        "revision",
        "text_region",
        "region_order",
        "detector",
        "preprocessing_record",
        "preprocessing_config",
    }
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
        page = next(
            (
                page
                for page in migration["source_bundle"].get("pages", [])
                if page.get("page_id") == image["page_id"]
            ),
            {},
        )
        field = {"original": "original_size", "normalized": "processed_size"}.get(
            image["role"]
        )
        size = page.get(field)
    if size is None:
        raise MetadataValidationError(f"{location}: referenced image has no dimensions")
    if not isinstance(size, dict) or any(
        type(size.get(field)) is not int or size[field] <= 0
        for field in ("width", "height")
    ):
        raise MetadataValidationError(f"{location}: invalid declared image dimensions")
    x0, y0, x1, y1 = box
    if not (0 <= x0 < x1 <= size["width"] and 0 <= y0 < y1 <= size["height"]):
        raise MetadataValidationError(
            f"{location}: bbox is empty or outside image dimensions"
        )


def _check_transform(matrix, location):
    if matrix[2] != [0, 0, 1]:
        raise MetadataValidationError(
            f"{location}: affine matrix last row must be [0, 0, 1]"
        )
    a, b = matrix[0][:2]
    c, d = matrix[1][:2]
    determinant = a * d - b * c
    if not math.isfinite(determinant) or determinant == 0:
        raise MetadataValidationError(
            f"{location}: transform is singular or outside numeric range"
        )


def _check_issues(records, known, location):
    for record in records:
        for issue in record.get("issues", []):
            for ref in issue["refs"]:
                if ref["id"] not in known.get(ref["type"], set()):
                    raise MetadataValidationError(
                        f"{location}: unresolved {ref['type']} reference {ref['id']!r}"
                    )


def validate_provenance(outcomes: list, images: dict) -> None:
    for outcome in outcomes:
        if "provenance" not in outcome:
            continue
        location = f"{outcome['page_id']}/{outcome['stage']}.provenance"
        provenance = outcome["provenance"]
        if outcome["status"] == "not_run":
            raise MetadataValidationError(
                f"{location}: unexecuted stage cannot have observed provenance"
            )
        if (
            outcome["status"] in ("success", "partial")
            and outcome["stage"]
            in ("mfd", "formula_recognition", "segmentation", "ocr")
            and (
                outcome["stage"] in ("mfd", "segmentation")
                or outcome.get("result_count", 1) != 0
            )
            and not provenance["input_images"]
        ):
            raise MetadataValidationError(
                f"{location}: executed model requires an input image revision"
            )
        for ref in provenance["input_images"] + provenance["output_images"]:
            image = images.get(ref["image_id"])
            if (
                image is None
                or image["page_id"] != outcome["page_id"]
                or image["revision_id"] != ref["revision_id"]
            ):
                raise MetadataValidationError(
                    f"{location}: invalid or stale image revision reference"
                )
            if outcome["status"] == "success" and image["status"] != "ready":
                raise MetadataValidationError(
                    f"{location}: success cannot reference failed image"
                )
        for artifact in provenance["artifacts"]:
            relative_path(artifact["path"])
        if provenance["image_to_model"] is not None:
            _check_transform(provenance["image_to_model"], location)
