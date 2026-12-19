"""Correct an explicitly ordered exam, retaining originals on every batch error."""

import json
from copy import deepcopy
from pathlib import Path

from src.contracts.io import write_json_exclusive
from .client import CorrectionError, DeepSeekClient
from .inputs import load_exam_with_sources, validate_corrected_document
from .protection import apply_edits, protect_page, validate_edits
from .alignment import align_candidates
from .evidence import filter_supported_edits, REJECTION_CODE


def _payload_size(records):
    return len(json.dumps({"lines": records}, ensure_ascii=False))


def _batches(records, max_chars, max_lines):
    current = []
    for record in records:
        if current and (len(current) >= max_lines or _payload_size(current + [record]) > max_chars):
            yield current
            current = []
        current.append(record)
    if current:
        yield current


def _correct(document, sources, client, max_chars, max_lines):
    auth_failed = False
    for page in document["pages"]:
        protected = protect_page(page)
        document["warnings"].extend(protected.warnings)
        lines = {l["line_id"]: l for l in page["lines"]}
        spans_by_line = {line_id: [] for line_id in lines}
        for span in protected.spans.values():
            spans_by_line[span.line_id].append({"span_id": span.span_id, "text": span.word})
        records = []
        supported_words = {}
        for line in page["lines"]:
            spans = spans_by_line[line["line_id"]]
            if not spans:
                line["status"] = "skipped"
            else:
                record = {"line_id": line["line_id"], "text": line["original"], "spans": spans}
                evidence = sources.get((page["page_index"], line["line_id"]))
                if evidence is not None:
                    record["ocr_sources"] = evidence
                supported_words.update(align_candidates(record, protected))
                records.append(record)
        for batch in _batches(records, max_chars, max_lines):
            code = None
            if _payload_size(batch) > max_chars:
                code, status = "BATCH_LIMIT_EXCEEDED", "skipped"
            elif auth_failed:
                code, status = "AUTH_ABORTED", "fallback"
            else:
                try:
                    allowed = {s["span_id"] for record in batch for s in record["spans"]}
                    edits = client.correct(deepcopy(batch))
                    validate_edits(edits, allowed)
                    accepted, rejected = filter_supported_edits(edits, supported_words, protected,
                                                                page["page_index"])
                    contents = apply_edits(protected, accepted, allowed_ids=allowed)
                    if rejected:
                        document.setdefault("rejected_edits", []).extend(rejected)
                        for line_id in sorted({edit["line_id"] for edit in rejected}):
                            document["warnings"].append({"code": REJECTION_CODE,
                                "page_index": page["page_index"], "line_id": line_id})
                except CorrectionError as error:
                    code, status = error.code, "fallback"
                    auth_failed = error.fatal
                except ValueError:
                    code, status = "INVALID_EDITS", "fallback"
            for record in batch:
                line = lines[record["line_id"]]
                if code:
                    line["status"] = status
                    document["warnings"].append({"code": code, "page_index": page["page_index"],
                                                 "line_id": line["line_id"]})
                else:
                    line["content"] = contents[line["line_id"]]
                    line["status"] = "corrected" if line["content"] != line["original"] else "unchanged"
    document["status"] = "review_required" if document["warnings"] else "ok"
    validate_corrected_document(document)
    return document


def correct_exam(manifest_path, *, client=None, max_batch_chars=12000, max_batch_lines=20):
    """Return a new correction document. A supplied client remains caller-owned."""
    if (type(max_batch_chars) is not int or not 1 <= max_batch_chars <= 120000
            or type(max_batch_lines) is not int or not 1 <= max_batch_lines <= 100):
        raise ValueError("Invalid batch limits: chars [1, 120000], lines [1, 100]")
    document, sources = load_exam_with_sources(manifest_path)
    owned = client is None
    client = DeepSeekClient() if owned else client
    try:
        return _correct(document, sources, client, max_batch_chars, max_batch_lines)
    finally:
        if owned:
            client.close()


def run_correction(manifest_path, output_path, *, client=None, max_batch_chars=12000, max_batch_lines=20):
    """Publish one JSON atomically, refusing an existing file before API calls."""
    output = Path(output_path)
    if output.exists() or output.is_symlink():
        raise FileExistsError("Correction output already exists")
    output.parent.mkdir(parents=True, exist_ok=True)
    document = correct_exam(manifest_path, client=client,
                            max_batch_chars=max_batch_chars, max_batch_lines=max_batch_lines)
    write_json_exclusive(output, document)
    return document
