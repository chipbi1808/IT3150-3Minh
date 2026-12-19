"""Validate the export schema plus content and inventory consistency offline."""

from copy import deepcopy
from functools import lru_cache
from pathlib import Path

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from src.contracts.io import ensure_json_value, read_json
from src.contracts.validation import StrictValidator

from .assembly import line_error, page_inventory, refresh_summary, render_document
from .resolver import resolve_content


@lru_cache(maxsize=1)
def _validator():
    root = Path(__file__).resolve().parents[2] / "schemas"
    schema = read_json(root / "document.schema.json")
    common = read_json(root / "definitions.schema.json")
    registry = Registry().with_resource(
        "https://it3150.invalid/schemas/definitions.schema.json", Resource.from_contents(common)
    )
    Draft202012Validator.check_schema(schema)
    return StrictValidator(schema, registry=registry)


def validate_document(document):
    ensure_json_value(document)
    error = next(_validator().iter_errors(document), None)
    if error is not None:
        location = ".".join(map(str, error.absolute_path)) or "root"
        raise ValueError(f"document.{location}: {error.message}")
    page_inventory(document["pages"])
    if [page["page_index"] for page in document["pages"]] != sorted(page["page_index"] for page in document["pages"]):
        raise ValueError("Document pages are out of order")
    seen = set()
    for page in document["pages"]:
        orders = [line["reading_order"] for line in page["lines"]]
        if orders != sorted(set(orders)):
            raise ValueError("Document lines are out of order or duplicated")
        for line in page["lines"]:
            original = {key: value for key, value in line.items() if key != "construct"}
            if line_error(original, page) or line["line_id"] in seen:
                raise ValueError("Invalid or duplicated document line")
            seen.add(line["line_id"])
            selection = resolve_content(original, svtr_review_threshold=document["policy"]["svtr_review_threshold"],
                                        selection_policy=document["policy"].get("selection_policy", "legacy"))
            if any(line["construct"][key] != value for key, value in selection.items()):
                raise ValueError("Document selection differs from content/review policy")
    expected = deepcopy(document)
    refresh_summary(expected)
    for key in ("is_complete", "is_provisional", "is_fully_verified", "verification_summary", "status"):
        if expected[key] != document[key]:
            raise ValueError(f"Inconsistent document {key}")
    data = render_document(expected)
    for actual_page, expected_page in zip(document["pages"], expected["pages"]):
        for actual, calculated in zip(actual_page["lines"], expected_page["lines"]):
            record = actual["construct"]
            if record["export_ranges"] != calculated["construct"]["export_ranges"]:
                raise ValueError("Invalid line export ranges")
            confirmed = record["verification_status"] in ("agreement", "reviewed")
            if record["is_provisional"] == confirmed:
                raise ValueError("Inconsistent line verification/provisional flags")
            source = record["selected_source"]
            if confirmed:
                candidates = [actual[k] for k in ("final_text", "final_content") if isinstance(actual.get(k), str)]
            elif source == "svtr":
                candidates = [actual["svtr"]["text"]]
            else:
                candidates = [actual["hunyuan_content"]]
            if not candidates or any(value != record["selected_content"] for value in candidates):
                raise ValueError("Selected content differs from its source")
            start, end = record["export_ranges"]["document.txt"]
            if data[start:end] != record["selected_content"].encode("utf-8"):
                raise ValueError("Export does not preserve selected content")
    return data
