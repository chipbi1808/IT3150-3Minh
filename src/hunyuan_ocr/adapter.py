"""Validate structured output and map boxes; preserve OCR text exactly."""

import math
from copy import deepcopy
from fractions import Fraction
from pathlib import Path

from jsonschema import Draft202012Validator

from src.contracts.io import loads_json, read_json

from .errors import OCRError

SCHEMA = read_json(
    Path(__file__).resolve().parents[2] / "schemas/hunyuan_response.schema.json"
)
VALIDATOR = Draft202012Validator(SCHEMA)


def parse_response(body: bytes) -> dict:
    try:
        response = loads_json(body.decode("utf-8", errors="strict"))
    except (ValueError, UnicodeError):
        raise OCRError("INVALID_JSON", "Response is not strict UTF-8 JSON") from None
    error = next(VALIDATOR.iter_errors(response), None)
    if error is not None:
        # Only a field path, never echo values (which may contain private data).
        location = ".".join(str(p) for p in error.absolute_path) or "root"
        raise OCRError(
            "INVALID_RESPONSE_SCHEMA", f"Invalid response schema at {location}"
        )
    return response


def pixel_box(box: list, size: tuple[int, int]) -> tuple[list, list, list]:
    """Return clipped normalized box, outer integer pixel edges and warnings."""
    if len(box) != 4 or any(
        type(v) not in (int, float) or (type(v) is float and not math.isfinite(v))
        for v in box
    ):
        raise OCRError("INVALID_BBOX", "Bounding box requires four finite numbers")
    if box[0] >= box[2] or box[1] >= box[3]:
        raise OCRError(
            "INVALID_BBOX", "Bounding box must have positive width and height"
        )
    if len(size) != 2 or any(type(v) is not int or v <= 0 for v in size):
        raise ValueError("Image dimensions must be positive integers")
    clipped = [max(0, min(1000, v)) for v in box]
    if clipped[0] >= clipped[2] or clipped[1] >= clipped[3]:
        raise OCRError("INVALID_BBOX", "Bounding box has no area inside the image")
    w, h = size
    # Exact decimal arithmetic avoids ceil(21.000000000000004) adding a pixel.
    edges = [
        Fraction(str(v)) * dimension / 1000
        for v, dimension in zip(clipped, (w, h, w, h))
    ]
    pixels = [
        math.floor(edges[0]),
        math.floor(edges[1]),
        math.ceil(edges[2]),
        math.ceil(edges[3]),
    ]
    return clipped, pixels, ["bbox_clipped"] if clipped != box else []


def adapt_lines(response: dict, size: tuple[int, int], page_id: str) -> list[dict]:
    lines = []
    for order, item in enumerate(response["lines"], 1):
        normalized, bbox, warnings = pixel_box(item["box"], size)
        lines.append(
            {
                "page_id": page_id,
                "line_id": f"{page_id}_l{order:04d}",
                "reading_order": order,
                "bbox": bbox,
                "bbox_normalized": normalized,
                "api_box": deepcopy(item["box"]),
                "original_box": deepcopy(item.get("original_box", item["box"])),
                "warnings": list(dict.fromkeys(item.get("warnings", []) + warnings)),
                "hunyuan_content": item["text"],
            }
        )
    return lines
