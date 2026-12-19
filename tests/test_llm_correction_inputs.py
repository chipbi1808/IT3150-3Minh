"""Notebook response contracts and explicit ordering across independent OCR calls."""

from copy import deepcopy
import json

import pytest

from src.contracts.io import read_json, write_json
from src.document_construct import construct_document
from src.line_classification.rules import classify_content
from tests.test_document_construct import line, page
from src.llm_correction.inputs import load_exam, validate_corrected_document


def make_exam(root, texts=("Tính diên tích khi $r=2$.", "Câu 2. Cho $x=1$.")):
    entries = []
    for index, text in enumerate(texts, 1):
        # Independent requests deliberately reuse source page and line IDs/index.
        lines = [line(value, order=n, **classify_content(value))
                 for n, value in enumerate(text.splitlines() or [""], 1)]
        doc = construct_document([page(lines)], selection_policy="preserve_predictions")
        name = f"image-{index}.json"
        write_json(root / name, doc)
        entries.append({"page_index": index, "source_json": name, "source_page_id": "p1"})
    path = root / "exam.json"
    write_json(path, {"document_id": "de-001", "pages": entries})
    return path


def test_independent_requests_have_explicit_global_order_and_unchanged_sources(tmp_path):
    path = make_exam(tmp_path)
    before = {p: p.read_bytes() for p in tmp_path.iterdir()}
    manifest = read_json(path)
    manifest["pages"].reverse()
    write_json(path, manifest)
    before[path] = path.read_bytes()
    doc = load_exam(path)
    validate_corrected_document(doc)
    assert [p["page_index"] for p in doc["pages"]] == [1, 2]
    assert [p["source_page_id"] for p in doc["pages"]] == ["p1", "p1"]
    assert [p["lines"][0]["line_id"] for p in doc["pages"]] == ["p1_l1", "p1_l1"]
    assert doc["pages"][0]["lines"][0]["original"] == "Tính diên tích khi $r=2$."
    assert doc["status"] == "review_required"
    assert {w["code"] for w in doc["warnings"]} == {"UPSTREAM_REVIEW_REQUIRED"}
    assert all(p.read_bytes() == b for p, b in before.items())


@pytest.mark.parametrize("change", [
    lambda m: m["pages"].append(deepcopy(m["pages"][0])),
    lambda m: m["pages"][1].update(page_index=3),
    lambda m: m["pages"][0].update(page_index=True),
    lambda m: m["pages"][0].update(source_json="../outside.json"),
    lambda m: m["pages"][0].update(source_json="missing.json"),
    lambda m: m["pages"][0].update(source_page_id="missing"),
    lambda m: m["pages"][1].update(source_json="image-1.json"),
    lambda m: m.update(document_id=" "),
    lambda m: m.update(unexpected=True),
])
def test_invalid_manifest_fails_before_any_correction(tmp_path, change):
    path = make_exam(tmp_path)
    manifest = read_json(path)
    change(manifest)
    write_json(path, manifest)
    with pytest.raises((ValueError, OSError)):
        load_exam(path)


def test_symlink_escape_is_rejected(tmp_path):
    path = make_exam(tmp_path)
    (tmp_path / "escape.json").symlink_to(tmp_path.parent / "outside.json")
    manifest = read_json(path)
    manifest["pages"][0]["source_json"] = "escape.json"
    write_json(path, manifest)
    with pytest.raises(ValueError):
        load_exam(path)


@pytest.mark.parametrize("change", [
    lambda d: d.update(is_complete=False),
    lambda d: d.update(status="failed"),
    lambda d: d["pages"][0]["lines"][0]["construct"].update(selected_content="changed"),
    lambda d: d["pages"][0]["lines"][0].update(reading_order=2),
    lambda d: d["pages"][0]["lines"].clear(),
])
def test_invalid_or_incomplete_upstream_is_rejected(tmp_path, change):
    path = make_exam(tmp_path)
    upstream = tmp_path / "image-1.json"
    doc = read_json(upstream)
    change(doc)
    write_json(upstream, doc)
    with pytest.raises(ValueError):
        load_exam(path)


def test_multiple_pages_in_one_response_and_empty_page(tmp_path):
    doc = construct_document([page([], pid="empty", index=2), page()],
                             selection_policy="preserve_predictions")
    write_json(tmp_path / "multi.json", doc)
    path = tmp_path / "exam.json"
    write_json(path, {"document_id": "exam", "pages": [
        {"page_index": 1, "source_json": "multi.json", "source_page_id": "p1"},
        {"page_index": 2, "source_json": "multi.json", "source_page_id": "empty"},
    ]})
    result = load_exam(path)
    assert result["pages"][1]["lines"] == []
    validate_corrected_document(result)


@pytest.mark.parametrize("change", [
    lambda d: d.update(schema_version=True),
    lambda d: d.update(status="ok"),
    lambda d: d["pages"][0]["lines"][0].update(content="changed"),
    lambda d: d["pages"][0]["lines"][0].update(status="corrected"),
    lambda d: d["pages"][0]["lines"][0].update(reading_order=True),
    lambda d: d["warnings"].append({"code": "X", "page_index": 3}),
    lambda d: d.update(extra="no"),
])
def test_correction_contract_rejects_inconsistent_output(tmp_path, change):
    doc = load_exam(make_exam(tmp_path))
    change(doc)
    with pytest.raises(ValueError):
        validate_corrected_document(doc)


def test_duplicate_json_keys_are_not_accepted(tmp_path):
    path = tmp_path / "exam.json"
    path.write_text('{"document_id":"a","document_id":"b","pages":[]}', encoding="utf-8")
    with pytest.raises(ValueError):
        load_exam(path)


def test_schema_is_valid_json_schema():
    from jsonschema import Draft202012Validator
    from pathlib import Path
    schema = json.loads(Path("schemas/corrected_document.schema.json").read_text())
    Draft202012Validator.check_schema(schema)


@pytest.mark.parametrize("change", [
    lambda d: d["source_inventory"][0].update(expected_lines=[{"line_id": [], "reading_order": 1}]),
    lambda d: d["source_inventory"][0].update(line_count=True),
    lambda d: d["source_inventory"][0].update(page_index=True),
])
def test_untrusted_inventory_is_rejected_as_a_contract_error(tmp_path, change):
    path = make_exam(tmp_path)
    source = tmp_path / "image-1.json"
    doc = read_json(source)
    change(doc)
    write_json(source, doc)
    with pytest.raises(ValueError):
        load_exam(path)
