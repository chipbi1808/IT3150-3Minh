"""Pure inventory validation and line-preserving assembly; no image/model imports."""

from collections import Counter
from copy import deepcopy
import re

from src.contracts.geometry import validate_matrix
from src.contracts.io import ensure_json_value, relative_path

from .resolver import CONFIRMED, DEFAULT_REVIEW_THRESHOLD, check_threshold, issue, resolve_content


def valid_id(value):
    return isinstance(value, str) and bool(value.strip())


def positive_int(value):
    return type(value) is int and value > 0


def digest(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def page_inventory(pages):
    if not isinstance(pages, list) or not pages:
        raise ValueError("At least one page is required")
    ids, indices = set(), set()
    for page in pages:
        if (not isinstance(page, dict) or not valid_id(page.get("page_id"))
                or not positive_int(page.get("page_index"))
                or page["page_id"] in ids or page["page_index"] in indices):
            raise ValueError("Invalid or duplicate page identity/index")
        ids.add(page["page_id"])
        indices.add(page["page_index"])


def line_error(line, page):
    if not isinstance(line, dict):
        return "Line must be an object"
    if (not valid_id(line.get("line_id")) or line.get("page_id") != page["page_id"]
            or not positive_int(line.get("reading_order"))
            or not isinstance(line.get("hunyuan_content"), str) or "construct" in line):
        return "Invalid line identity/order/content or reserved construct field"
    box = line.get("bbox")
    if (not isinstance(box, list) or len(box) != 4
            or any(type(edge) is not int or edge < 0 for edge in box)
            or box[0] >= box[2] or box[1] >= box[3] or not digest(line.get("crop_sha256"))):
        return "Invalid line bbox/crop hash"
    try:
        relative_path(line.get("crop_path"))
    except ValueError as error:
        return str(error)
    image = page.get("input_image")
    if isinstance(image, dict) and isinstance(image.get("size"), dict):
        size = image["size"]
        if (not positive_int(size.get("width")) or not positive_int(size.get("height"))
                or box[2] > size["width"] or box[3] > size["height"]):
            return "Line bbox is outside declared image dimensions"
    return None


def render_document(document):
    """Return identical MD/TXT bytes, recording half-open UTF-8 ranges per line."""
    chunks, cursor = [], 0
    for pindex, page in enumerate(document["pages"]):
        if pindex:
            chunks.append(b"\n\n")
            cursor += 2
        for lindex, line in enumerate(page["lines"]):
            if lindex:
                chunks.append(b"\n")
                cursor += 1
            content = line["construct"]["selected_content"].encode("utf-8")
            line["construct"]["export_ranges"] = {
                name: [cursor, cursor + len(content)] for name in ("document.md", "document.txt")
            }
            chunks.append(content)
            cursor += len(content)
    return b"".join(chunks)


def refresh_summary(document):
    lines = [line for page in document["pages"] for line in page["lines"]]
    counts = Counter(line["construct"]["verification_status"] for line in lines)
    verified = sum(counts[key] for key in CONFIRMED)
    summary = {"total_lines": len(lines), "verified": verified,
               "unverified": counts["unverified"], "pending_review": counts["pending_review"]}
    document.update(
        is_complete=not document["gaps"] and not document["unresolved"],
        is_provisional=bool(summary["unverified"] or summary["pending_review"]),
        is_fully_verified=bool(lines) and verified == len(lines),
        verification_summary=summary,
    )
    failed = bool(document["gaps"] or document["unresolved"]) or any(
        item.get("severity") == "error" for item in document["issues"]
    )
    upstream_failed = any(page.get("status") == "failed" or page.get("svtr", {}).get("status") == "failed"
                          or page.get("mfr", {}).get("status") == "failed"
                          for page in document["pages"])
    warnings = document["issues"] or document["is_provisional"] or any(
        page.get("status") == "review_required" or page.get("issues")
        or page.get("preprocessing", {}).get("issues") or page.get("svtr", {}).get("issues")
        or page.get("svtr", {}).get("status") == "review_required"
        or page.get("mfr", {}).get("status") == "review_required" or page.get("mfr", {}).get("issues")
        or any(line["construct"]["issues"] or line.get("warnings") for line in page["lines"])
        for page in document["pages"]
    )
    document["status"] = "failed" if failed or upstream_failed else ("review_required" if warnings else "success")


def construct_document(pages, *, source_inventory=None, svtr_review_threshold=DEFAULT_REVIEW_THRESHOLD,
                       selection_policy="legacy"):
    """Build an independent document. Inputs are JSON values and remain unchanged.

    source_inventory is a list of page entries with optional line_count and
    expected_lines [{line_id, reading_order}]. Missing records are gaps, never text.
    """
    if selection_policy not in ("legacy", "preserve_predictions"):
        raise ValueError("Unknown selection policy")
    ensure_json_value(pages)
    check_threshold(svtr_review_threshold)
    page_inventory(pages)
    for page in pages:
        if (not isinstance(page.get("lines"), list)
                or any(key in page and not isinstance(page[key], dict) for key in ("svtr", "mfr", "preprocessing"))
                or ("issues" in page and not isinstance(page["issues"], list))):
            raise ValueError("Invalid page lines/metadata structure")
    if source_inventory is not None:
        ensure_json_value(source_inventory)
        page_inventory(source_inventory)
    inventory = deepcopy(source_inventory if source_inventory is not None else [
        {"page_id": page["page_id"], "page_index": page["page_index"],
         "line_count": page.get("line_count", len(page.get("lines", [])))} for page in pages
    ])
    expected = {entry["page_id"]: entry for entry in inventory}
    actual = {page["page_id"]: page for page in pages}
    if any(pid not in expected or actual[pid]["page_index"] != expected[pid]["page_index"] for pid in actual):
        raise ValueError("Pages do not match source inventory")
    for entry in inventory:
        count = entry.get("line_count")
        if count is not None and (type(count) is not int or count < 0):
            raise ValueError("Invalid inventory line count")
        if "expected_lines" in entry:
            records = entry["expected_lines"]
            if (not isinstance(records, list)
                    or any(not isinstance(r, dict) or not valid_id(r.get("line_id"))
                           or not positive_int(r.get("reading_order")) for r in records)
                    or len({r["line_id"] for r in records}) != len(records)
                    or sorted(r["reading_order"] for r in records) != list(range(1, len(records) + 1))
                    or (count is not None and count != len(records))):
                raise ValueError("Invalid expected line inventory")
    ids = Counter(line.get("line_id") for page in pages for line in page.get("lines", [])
                  if isinstance(line, dict) and isinstance(line.get("line_id"), str))
    doc = {"artifact_format_version": 1, "stage": "document_construct",
           "policy": {"svtr_review_threshold": svtr_review_threshold, "comparison": "unicode_nfc_exact",
                      "image_bytes_checked": False},
           "source_inventory": inventory, "pages": [], "gaps": [], "unresolved": [], "issues": []}
    if selection_policy != "legacy":
        doc["policy"]["selection_policy"] = selection_policy
    for entry in sorted(inventory, key=lambda item: item["page_index"]):
        pid = entry["page_id"]
        source = actual.get(pid)
        if source is None:
            doc["pages"].append({"page_id": pid, "page_index": entry["page_index"], "lines": []})
            doc["gaps"].append({"kind": "page", "page_id": pid, "page_index": entry["page_index"]})
            doc["issues"].append(issue("MISSING_PAGE", "Page missing from inventory", "error", page_id=pid))
            continue
        page = deepcopy(source)
        raw_lines = page.get("lines")
        if not isinstance(raw_lines, list):
            raise ValueError("Page lines must be an array")
        page["lines"] = []
        orders = Counter(line.get("reading_order") for line in raw_lines
                         if isinstance(line, dict) and type(line.get("reading_order")) is int)
        expected_lines = {r["line_id"]: r["reading_order"] for r in entry.get("expected_lines", [])}
        for line in raw_lines:
            error = line_error(line, source)
            if not error and (ids[line["line_id"]] > 1 or orders[line["reading_order"]] > 1):
                error = "Duplicate line ID or reading order; no candidate was selected"
            if not error and "expected_lines" in entry and expected_lines.get(line["line_id"]) != line["reading_order"]:
                error = "Line identity/order differs from source inventory"
            if error:
                doc["unresolved"].append({"page_id": pid, "record": line, "reason": error})
                doc["issues"].append(issue("UNRESOLVED_LINE", error, "error", page_id=pid))
                continue
            line["construct"] = resolve_content(line, svtr_review_threshold=svtr_review_threshold, selection_policy=selection_policy)
            page["lines"].append(line)
        page["lines"].sort(key=lambda line: line["reading_order"])
        present_orders = {line["reading_order"] for line in page["lines"]}
        present_ids = {line["line_id"] for line in page["lines"]}
        count = entry.get("line_count")
        if count is None and "expected_lines" in entry:
            count = len(entry["expected_lines"])
        extent = max(present_orders, default=0)
        target_count = count if count is not None else extent
        # Represent large missing intervals without allocating one object per absent line.
        previous = 0
        for order in sorted(present_orders | {max(target_count, extent) + 1}):
            if order > previous + 1:
                gap = {"kind": "line", "page_id": pid, "reading_order": previous + 1}
                if order > previous + 2:
                    gap["through_reading_order"] = order - 1
                doc["gaps"].append(gap)
            previous = order
        missing_ids = set(expected_lines) - present_ids
        if missing_ids or len(raw_lines) != target_count or extent > target_count:
            doc["issues"].append(issue("LINE_INVENTORY_MISMATCH", "Line inventory/count differs from source", "error", page_id=pid))
            if not any(g["page_id"] == pid for g in doc["gaps"]) and not any(u["page_id"] == pid for u in doc["unresolved"]):
                doc["gaps"].append({"kind": "inventory", "page_id": pid})
        if any(g["page_id"] == pid for g in doc["gaps"]):
            doc["issues"].append(issue("MISSING_LINES", "Expected lines are unavailable", "error", page_id=pid))
        for key in ("original_to_normalized", "normalized_to_source"):
            if page.get(key) is not None:
                try:
                    validate_matrix(page[key])
                except ValueError:
                    doc["issues"].append(issue("INVALID_TRANSFORM", f"Invalid {key}; raw metadata retained", "error", page_id=pid))
        if source.get("content_status") == "failed" or source.get("construct_input_failed"):
            doc["gaps"].append({"kind": "page_content", "page_id": pid})
        doc["pages"].append(page)
    # Even without upstream inventory, positive page indices expose internal gaps.
    indices = {page["page_index"] for page in doc["pages"]}
    previous = 0
    for index in sorted(indices):
        if index > previous + 1:
            gap = {"kind": "page", "page_index": previous + 1}
            if index > previous + 2:
                gap["through_page_index"] = index - 1
            doc["gaps"].append(gap)
            doc["issues"].append(issue("MISSING_PAGE_INDEX", "Page indices contain a gap", "error"))
        previous = index
    render_document(doc)
    refresh_summary(doc)
    return doc
