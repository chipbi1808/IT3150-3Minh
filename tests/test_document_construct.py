"""Content, inventory and verification are independent; no inference is needed."""

from copy import deepcopy

import pytest

from src.document_construct import construct_document
from src.document_construct.assembly import render_document
from src.document_construct.resolver import resolve_content
from src.document_construct.validation import validate_document


def line(text="Hunyuan", *, order=1, pid="p1", **extra):
    return {"page_id": pid, "line_id": f"{pid}_l{order}", "reading_order": order,
            "bbox": [0, 0, 100, 20], "crop_path": f"crops/{pid}_{order}.png", "crop_sha256": "a" * 64,
            "hunyuan_content": text, "label": "text", **extra}


def page(lines=None, *, pid="p1", index=1, **extra):
    return {"page_id": pid, "page_index": index, "lines": [line()] if lines is None else lines, **extra}


def svtr(text="SVTR", confidence=.99, status="ok"):
    return {"text": text, "confidence": confidence, "status": status, "issues": []}


@pytest.mark.parametrize("confidence,text,hunyuan,status", [
    (.94, "different", "source", "pending_review"),
    (.94, "same", "same", "unverified"),
    (.95, "different", "source", "unverified"),
    (.99, "different", "source", "unverified"),
    (.2, "tiếng", "tiếng", "unverified"),
    (.2, " same", "same", "pending_review"),
    (.2, "Same", "same", "pending_review"),
    (.2, "same.", "same", "pending_review"),
    (None, "different", "source", "unverified"),
    (True, "different", "source", "unverified"),
    (-.1, "different", "source", "unverified"),
    (1.1, "different", "source", "unverified"),
])
def test_review_requires_low_confidence_and_exact_nfc_disagreement(confidence, text, hunyuan, status):
    result = resolve_content(line(hunyuan, svtr=svtr(text, confidence)))
    assert result["verification_status"] == status
    assert result["selected_content"] == text
    assert result["is_provisional"]


@pytest.mark.parametrize("label", ["formula", "mixed", "unknown", None])
def test_only_text_can_request_review_or_select_svtr(label):
    result = resolve_content(line("$x=1$", label=label, svtr=svtr("wrong", .01),
                                  secondary_model="mfr", secondary_content="$x=2$"))
    assert result["selected_content"] == "$x=1$"
    assert result["verification_status"] == "unverified"


@pytest.mark.parametrize("prediction", [None, {}, svtr("", .1), svtr(" \t\n", .1),
                                       svtr(None, .1), svtr("failed text", .1, "failed"),
                                       svtr("skipped text", .1, "skipped")])
def test_unusable_svtr_falls_back_without_requesting_review(prediction):
    result = resolve_content(line(" source \n", svtr=prediction))
    assert result["selected_content"] == " source \n"
    assert result["selected_source"] == "hunyuan"
    assert result["verification_status"] == "unverified"
    assert result["issues"][0]["code"] == "SVTR_UNAVAILABLE"


@pytest.mark.parametrize("field", ["final_text", "final_content"])
@pytest.mark.parametrize("status", ["agreement", "reviewed"])
@pytest.mark.parametrize("content", ["", " \t\n", "đã xác nhận $1+1=3$"])
def test_confirmed_final_including_empty_beats_svtr(field, status, content):
    original = line(status=status, final_source="human", svtr=svtr("wrong", .01), **{field: content})
    result = construct_document([page([original])])
    selection = result["pages"][0]["lines"][0]["construct"]
    assert selection["selected_content"] == content and not selection["is_provisional"]
    assert selection["selected_source"] == "human"
    assert result["verification_summary"]["pending_review"] == 0
    assert result["is_fully_verified"] and not result["is_provisional"]
    assert validate_document(result) == content.encode()


@pytest.mark.parametrize("fields", [
    {"final_text": "not confirmed"},
    {"final_text": None, "status": "reviewed"},
    {"final_text": 1, "status": "reviewed"},
    {"final_text": "one", "final_content": "two", "status": "reviewed"},
])
def test_unconfirmed_invalid_or_conflicting_final_does_not_become_verified(fields):
    result = resolve_content(line(svtr=svtr(), **fields))
    assert result["selected_content"] == "SVTR" and result["is_provisional"]


def test_three_distinct_empty_cases():
    model_empty = construct_document([page([line(svtr=svtr("", .1))])])
    human_empty = construct_document([page([line(status="reviewed", final_text="")])])
    missing = construct_document([page([])], source_inventory=[{"page_id": "p1", "page_index": 1, "line_count": 1}])
    assert model_empty["is_complete"] and model_empty["is_provisional"]
    assert validate_document(model_empty) == b"Hunyuan"
    assert human_empty["is_complete"] and not human_empty["is_provisional"]
    assert validate_document(human_empty) == b""
    assert not missing["is_complete"] and missing["gaps"]
    assert missing["verification_summary"]["total_lines"] == 0
    assert validate_document(missing) == b""


@pytest.mark.parametrize("complete", [True, False])
@pytest.mark.parametrize("verified", [True, False])
def test_inventory_completeness_does_not_depend_on_verification(complete, verified):
    records = [line(status="reviewed", final_text="confirmed")] if verified else [line(svtr=svtr())]
    expected = [{"page_id": "p1", "page_index": 1, "line_count": 1 if complete else 2}]
    doc = construct_document([page(records)], source_inventory=expected)
    assert doc["is_complete"] == complete
    assert doc["is_provisional"] == (not verified)
    assert doc["is_fully_verified"] == verified
    summary = doc["verification_summary"]
    assert summary["total_lines"] == summary["verified"] + summary["unverified"] + summary["pending_review"]
    validate_document(doc)


@pytest.mark.parametrize("content", [
    " Tiếng Việt\t\n", "$1+1=3$", "$$x^2=-1$$", r"\(x=1\)", r"\[x=2\]",
    "Ta có $x=1$ và $y=2$.", "$x=1", r"\(x\]", r"Giá \$5", "", " \t\r\n",
    "# heading\n<script>literal</script>\n<!-- literal -->", "🙂 tiếng",
])
def test_content_and_malformed_latex_are_never_rewritten(content):
    doc = construct_document([page([line(content, label="mixed")])])
    assert validate_document(doc) == content.encode("utf-8")
    assert doc["verification_summary"]["pending_review"] == 0


def test_sorting_boundaries_byte_ranges_and_source_immutability():
    pages = [page([line("Cuối", pid="p2")], pid="p2", index=2),
             page([line("", order=3), line("đầu\nnội tại", order=1), line("  ", order=2)])]
    before = deepcopy(pages)
    doc = construct_document(pages)
    text = validate_document(doc)
    assert text == "đầu\nnội tại\n  \n\n\nCuối".encode()
    assert pages == before
    assert [p["page_id"] for p in doc["pages"]] == ["p1", "p2"]
    for p in doc["pages"]:
        for l in p["lines"]:
            for name in ("document.md", "document.txt"):
                start, end = l["construct"]["export_ranges"][name]
                assert text[start:end].decode() == l["construct"]["selected_content"]
    assert render_document(doc) == text


@pytest.mark.parametrize("mutation", [
    lambda rows: rows.append(deepcopy(rows[0])),
    lambda rows: rows[1].update(line_id=rows[0]["line_id"]),
    lambda rows: rows[1].update(reading_order=1),
    lambda rows: rows[0].update(crop_path="../escape.png"),
    lambda rows: rows[0].update(page_id="wrong"),
    lambda rows: rows[0].update(reading_order=True),
    lambda rows: rows[0].update(bbox=[0, 0, 0, 20]),
    lambda rows: rows[0].update(hunyuan_content=None),
    lambda rows: rows[0].update(crop_sha256="bad"),
    lambda rows: rows.append(None),
])
def test_ambiguous_or_invalid_lines_are_retained_unresolved(mutation):
    rows = [line(order=1), line(order=2)]
    mutation(rows)
    doc = construct_document([page(rows)])
    assert not doc["is_complete"] and doc["status"] == "failed"
    assert doc["unresolved"]
    assert doc["verification_summary"]["pending_review"] == 0
    validate_document(doc)


def test_duplicate_ids_across_pages_quarantine_both_candidates():
    doc = construct_document([page(), page([line(pid="p2", line_id="p1_l1")], pid="p2", index=2)])
    assert len(doc["unresolved"]) == 2
    assert doc["verification_summary"]["total_lines"] == 0


def test_missing_page_and_wrong_identity_with_same_order_are_detected():
    inventory = [{"page_id": "p1", "page_index": 1, "line_count": 1,
                  "expected_lines": [{"line_id": "original", "reading_order": 1}]},
                 {"page_id": "p2", "page_index": 2, "line_count": 0}]
    doc = construct_document([page()], source_inventory=inventory)
    assert len(doc["unresolved"]) == 1
    assert any(g.get("page_id") == "p2" and g["kind"] == "page" for g in doc["gaps"])
    assert not doc["is_complete"]


def test_empty_document_and_large_order_gap():
    empty = construct_document([page([])])
    assert empty["is_complete"] and not empty["is_provisional"] and not empty["is_fully_verified"]
    assert empty["verification_summary"]["total_lines"] == 0
    huge = construct_document([page([line(order=10**9)])])
    assert len(huge["gaps"]) == 1 and huge["gaps"][0]["through_reading_order"] == 10**9 - 1


def test_expected_line_ids_expose_missing_tail_without_explicit_count():
    inventory = [{"page_id": "p1", "page_index": 1,
                  "expected_lines": [{"line_id": "p1_l1", "reading_order": 1},
                                     {"line_id": "p1_l2", "reading_order": 2}]}]
    doc = construct_document([page()], source_inventory=inventory)
    assert any(g.get("reading_order") == 2 for g in doc["gaps"])
    assert not doc["is_complete"] and doc["status"] == "failed"


def test_failed_empty_page_is_not_successful_empty_inventory():
    doc = construct_document([page([], content_status="failed")])
    assert not doc["is_complete"] and doc["status"] == "failed"
    assert doc["gaps"] == [{"kind": "page_content", "page_id": "p1"}]
    validate_document(doc)


@pytest.mark.parametrize("threshold", [-.1, 1.1, True, None, float("nan")])
def test_invalid_threshold_is_rejected(threshold):
    with pytest.raises(ValueError):
        construct_document([page()], svtr_review_threshold=threshold)


def test_configurable_threshold():
    doc = construct_document([page([line(svtr=svtr("different", .94))])], svtr_review_threshold=.9)
    assert doc["verification_summary"]["pending_review"] == 0


@pytest.mark.parametrize("change", [
    lambda d: d.update(is_complete=False),
    lambda d: d["verification_summary"].update(verified=9),
    lambda d: d["pages"][0]["lines"][0]["construct"].update(selected_content="changed"),
    lambda d: d["pages"][0]["lines"][0]["construct"].update(verification_status="reviewed"),
    lambda d: d["pages"][0]["lines"][0]["construct"]["export_ranges"].update({"document.txt": [1, 2]}),
])
def test_validation_detects_content_summary_and_range_tampering(change):
    doc = construct_document([page()])
    change(doc)
    with pytest.raises(ValueError):
        validate_document(doc)


def test_new_policy_preserves_both_models_without_choosing_svtr():
    original=page([line('Hunyuan',svtr=svtr('SVTR',.99))])
    before=deepcopy(original)
    result=construct_document([original],selection_policy='preserve_predictions')
    selected=result['pages'][0]['lines'][0]
    assert selected['construct']['selected_content']=='Hunyuan'
    assert selected['svtr']['text']=='SVTR' and selected['hunyuan_content']=='Hunyuan'
    assert selected['construct']['verification_status']=='unverified'
    assert result['policy']['selection_policy']=='preserve_predictions'
    assert validate_document(result)==b'Hunyuan' and original==before
    result['policy']['selection_policy']='legacy'
    with pytest.raises(ValueError):validate_document(result)


def test_new_policy_refuses_unknown_policy():
    with pytest.raises(ValueError):construct_document([page()],selection_policy='voting')


def test_pipeline_metadata_is_optional_but_stage_timings_are_nonnegative():
    document=construct_document([page()])
    document['pipeline']={'timings':{'hunyuan':.2},'models':{},'artifacts':{'ephemeral':True}}
    validate_document(document)
    document['pipeline']['timings']['hunyuan']=-1
    with pytest.raises(ValueError):validate_document(document)


def test_preserve_policy_tolerates_absent_countercheck_object():
    result=resolve_content(line('source',svtr=None),selection_policy='preserve_predictions')
    assert result['selected_content']=='source' and result['is_provisional']
