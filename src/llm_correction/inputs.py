"""Explicit exam inventory and a small correction contract, separate from OCR."""

from functools import lru_cache
from pathlib import Path

from jsonschema import Draft202012Validator

from src.contracts.io import ensure_json_value, read_json, relative_path, resolve_path
from src.contracts.validation import StrictValidator
from src.document_construct.assembly import page_inventory, positive_int, valid_id
from src.document_construct.validation import validate_document
from .protection import validate_changes
from .sources import correction_sources
from .evidence import validate_rejections


@lru_cache(maxsize=2)
def _validator(kind):
    schema = read_json(Path(__file__).resolve().parents[2] / "schemas/corrected_document.schema.json")
    Draft202012Validator.check_schema(schema)
    if kind == "input":
        schema = {"$defs": schema["$defs"], "$ref": "#/$defs/input"}
    return StrictValidator(schema)


def _check_schema(value, kind):
    ensure_json_value(value)
    if next(_validator(kind).iter_errors(value), None) is not None:
        # Do not reflect exam text from a schema error into CLI logs.
        raise ValueError(f"Invalid {kind} schema")


def _orders(records, field):
    if sorted(record[field] for record in records) != list(range(1, len(records) + 1)):
        raise ValueError(f"Duplicate or missing {field}")


def validate_source_document(document):
    """Validate a complete notebook response, without opening images or crops."""
    validate_document(document)
    if (document["status"] == "failed" or not document["is_complete"]
            or document["gaps"] or document["unresolved"]):
        raise ValueError("Incomplete or failed upstream document")
    inventory = document["source_inventory"]
    page_inventory(inventory)
    actual = {p["page_id"]: p for p in document["pages"]}
    if (len(inventory) != len(actual)
            or {e.get("page_id") for e in inventory} != set(actual)):
        raise ValueError("Upstream page inventory mismatch")
    for entry in inventory:
        source = actual[entry["page_id"]]
        if entry.get("page_index") != source["page_index"]:
            raise ValueError("Upstream page order mismatch")
        lines = source["lines"]
        _orders(lines, "reading_order")
        if "line_count" in entry and (type(entry["line_count"]) is not int or entry["line_count"] != len(lines)):
            raise ValueError("Upstream line count mismatch")
        if "expected_lines" in entry:
            expected = entry["expected_lines"]
            if (not isinstance(expected, list) or len(expected) != len(lines)
                    or any(not isinstance(e, dict) or not valid_id(e.get("line_id"))
                           or not positive_int(e.get("reading_order")) for e in expected)
                    or {(e.get("line_id"), e.get("reading_order")) for e in expected}
                    != {(l["line_id"], l["reading_order"]) for l in lines}):
                raise ValueError("Upstream line inventory mismatch")


def _load_exam(manifest_path):
    """Read once, retaining validated raw pages as well as correction evidence."""
    path = Path(manifest_path).resolve()
    manifest = read_json(path)
    _check_schema(manifest, "input")
    _orders(manifest["pages"], "page_index")
    document = {"schema_version": 1, "document_id": manifest["document_id"],
                "status": "ok", "pages": [], "warnings": []}
    cache, seen, sources = {}, set(), {}
    raw_pages = []
    for entry in sorted(manifest["pages"], key=lambda p: p["page_index"]):
        source_path = resolve_path(path.parent, entry["source_json"])
        identity = (source_path, entry["source_page_id"])
        if identity in seen:
            raise ValueError("Duplicate source page")
        seen.add(identity)
        if source_path not in cache:
            cache[source_path] = read_json(source_path)
            validate_source_document(cache[source_path])
        upstream = cache[source_path]
        source = next((p for p in upstream["pages"]
                       if p["page_id"] == entry["source_page_id"]), None)
        if source is None:
            raise ValueError("Missing source page")
        raw_pages.append((entry["page_index"], source))
        page = {**entry, "lines": []}
        for line in sorted(source["lines"], key=lambda l: l["reading_order"]):
            original = line["construct"]["selected_content"]
            label = line.get("label", "unknown")
            page["lines"].append({"line_id": line["line_id"],
                                  "reading_order": line["reading_order"],
                                  "label": label if label in ("text", "mixed", "formula") else "unknown",
                                  "original": original, "content": original, "status": "unchanged"})
            evidence = correction_sources(line)
            if evidence is not None:
                sources[(entry["page_index"], line["line_id"])] = evidence
        document["pages"].append(page)
        if upstream["status"] == "review_required" or upstream["is_provisional"]:
            document["warnings"].append({"code": "UPSTREAM_REVIEW_REQUIRED",
                                         "page_index": entry["page_index"]})
    document["status"] = "review_required" if document["warnings"] else "ok"
    validate_corrected_document(document)
    return document, sources, raw_pages


def load_exam_with_sources(manifest_path):
    """Return the document plus evidence keyed by exam page/line."""
    document, sources, _ = _load_exam(manifest_path)
    return document, sources


def load_exam_with_raw_pages(manifest_path):
    """Return the document and ordered raw OCR pages, without rereading files."""
    document, _, raw_pages = _load_exam(manifest_path)
    return document, raw_pages


def load_exam(manifest_path):
    """Read a document with the existing schema, without adding context fields."""
    return load_exam_with_sources(manifest_path)[0]


def validate_corrected_document(document):
    """Validate structure, inventory and statuses without loading source files."""
    _check_schema(document, "corrected document")
    _orders(document["pages"], "page_index")
    sources, page_line_ids = set(), {}
    warning_refs = {(w["page_index"], w.get("line_id")) for w in document["warnings"]}
    for page in document["pages"]:
        relative_path(page["source_json"])
        identity = (page["source_json"], page["source_page_id"])
        if identity in sources:
            raise ValueError("Duplicate source page")
        sources.add(identity)
        page_line_ids[page["page_index"]] = {l["line_id"] for l in page["lines"]}
        _orders(page["lines"], "reading_order")
        if len({l["line_id"] for l in page["lines"]}) != len(page["lines"]):
            raise ValueError("Duplicate line ID")
        for line in page["lines"]:
            if (line["status"] == "corrected") != (line["content"] != line["original"]):
                raise ValueError("Correction content/status mismatch")
            if line["status"] == "fallback" and (page["page_index"], line["line_id"]) not in warning_refs:
                raise ValueError("Fallback requires a line warning")
        validate_changes(page)
    for warning in document["warnings"]:
        ids = page_line_ids.get(warning["page_index"])
        if ids is None or ("line_id" in warning and warning["line_id"] not in ids):
            raise ValueError("Warning references missing page or line")
    expected = "review_required" if document["warnings"] else "ok"
    if document["status"] != expected:
        raise ValueError("Correction status/warnings mismatch")
    validate_rejections(document)
