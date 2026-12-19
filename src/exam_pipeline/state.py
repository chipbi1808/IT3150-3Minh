"""Run ownership, saved-stage integrity and an exclusive orchestration lock."""

from contextlib import contextmanager
import fcntl
import os
from pathlib import Path

from src.contracts.io import fingerprint, loads_json, output_path, read_json
from src.document_export import render_markdown
from src.llm_correction.capture_progress import capture_store, digest
from src.llm_correction.inputs import load_exam, validate_source_document
from src.llm_correction.full_document import build_sources
from src.llm_correction.restoration import restoration_checks, validate_response


class CorrectionRetryRequired(RuntimeError):
    """An earlier paid correction attempt has no committed result."""


@contextmanager
def run_lock(output):
    """Keep a stable sibling lock inode, including while capture creates the run."""
    output = Path(output)
    if output.is_symlink():
        raise ValueError("Run output must not be a symlink")
    output.parent.mkdir(parents=True, exist_ok=True)
    lock_path = output.parent / ("." + output.name + ".exam-pipeline.lock")
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "a+b") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("EXAM_PIPELINE_BUSY: another runner owns this output") from None
        yield


def saved_capture(output, images, document_id):
    """Validate a complete capture offline; partial captures use the HTTP helper."""
    with capture_store(output, images, list(images), document_id, resume=True) as (_, progress):
        if progress["status"] != "complete":
            return None
        if any(row["status"] != "succeeded" for row in progress["images"]):
            raise ValueError("Complete capture has unfinished images")
        expected = {"document_id": document_id, "pages": []}
        for row in progress["images"]:
            source = output_path(output, row["source_json"])
            if digest(source.read_bytes()) != row["response_sha256"]:
                raise ValueError("Saved OCR response hash mismatch")
            document = read_json(source)
            validate_source_document(document)
            for page in document["pages"]:
                expected["pages"].append({"page_index": len(expected["pages"]) + 1,
                    "source_json": row["source_json"], "source_page_id": page["page_id"]})
        manifest = output_path(output, "exam-input.json")
        if read_json(manifest) != expected:
            raise ValueError("Capture manifest differs from saved page inventory")
        load_exam(manifest)
        return {"status": "complete", "manifest_path": manifest,
            "progress_path": output_path(output, "exam-progress.json"),
            "images": [{k: row[k] for k in ("index", "name", "status", "attempts", "error_code")}
                       for row in progress["images"]],
            "counts": {s: sum(r["status"] == s for r in progress["images"]) for s in
                ("pending", "running", "succeeded", "failed", "unknown_outcome", "blocked")}}


def source_hashes(output):
    manifest = output_path(output, "exam-input.json")
    pages = read_json(manifest)["pages"]
    names = {"exam-input.json", *(p["source_json"] for p in pages)}
    return {name: digest(output_path(output, name).read_bytes()) for name in sorted(names)}


def read_summary(output, progress):
    path = output_path(output, "run-summary.json")
    if not path.exists():
        if any(output_path(output, name).exists() for name in ("corrected.json", "document.md")):
            raise ValueError("Existing stage artifacts lack runner provenance")
        return None
    report = read_json(path)
    correction = report.get("correction") if isinstance(report, dict) else None
    if (not isinstance(report, dict) or report.get("schema_version") != 1
            or report.get("run_id") != progress["run_id"]
            or report.get("document_id") != progress["document_id"]
            or not isinstance(correction, dict)
            or correction.get("status") not in ("not_started", "in_progress", "complete")
            or correction.get("mode", "spans") not in ("full-document", "spans")
            or not isinstance(correction.get("sources"), dict)
            or "corrected_sha256" not in correction or "markdown_sha256" not in report
            or not isinstance(report.get("artifacts"), dict)
            or any(not isinstance(v, str) for v in report["artifacts"].values())
            or not isinstance(report.get("counts"), dict)
            or any(type(v) is not int or v < 0 for v in report["counts"].values())
            or not isinstance(report.get("warning_codes"), list)
            or any(not isinstance(v, str) for v in report["warning_codes"])):
        raise ValueError("Invalid runner provenance")
    if correction.get("mode") == "full-document" and correction["status"] != "not_started":
        if not isinstance(correction.get("context_dir"), str):
            raise ValueError("Full-document correction lacks request provenance")
        output_path(output, correction["context_dir"])
    return report


def check_corrected(output, correction):
    """Recheck guard, exact source lineage and any committed artifact hashes."""
    if source_hashes(output) != correction["sources"]:
        raise ValueError("Correction source hashes changed")
    corrected = output_path(output, "corrected.json")
    document = read_json(corrected)
    whole = correction.get("mode", "spans") == "full-document"
    if not isinstance(document, dict) or (document.get("mode") == "full_document") != whole:
        raise ValueError("Corrected artifact mode differs from runner provenance")
    content = render_markdown(document)
    if whole:
        context, original = build_sources(output_path(output, "exam-input.json"))
        request = read_json(output_path(output, correction["context_dir"] + "/request.json"))
        if not isinstance(request, dict) or set(request) != {"messages"} or fingerprint(request) != document["request_sha256"]:
            raise ValueError("Full-document request hash mismatch")
        messages = request["messages"]
        if (not isinstance(messages, list) or len(messages) != 2
                or any(not isinstance(m, dict) or set(m) != {"role", "content"}
                       or not isinstance(m["content"], str) for m in messages)
                or messages[0]["role"] != "system" or messages[1]["role"] != "user"
                or loads_json(messages[1]["content"]) != context
                or document["document_id"] != context["document_id"]
                or document["model"] != correction.get("model")
                or document.get("page_indices", context["page_indices"]) != context["page_indices"]
                or document["checks"] != restoration_checks(original, document["markdown"])[0]):
            raise ValueError("Full-document artifact does not match raw source context")
        validate_response({k: document[k] for k in ("markdown", "review")}, context["page_indices"])
    else:
        original = load_exam(output_path(output, "exam-input.json"))
        def identity(value):
            return [{**page, "lines": [{k: v for k, v in line.items() if k not in ("content", "status")}
                                       for line in page["lines"]]} for page in value["pages"]]
        if document["document_id"] != original["document_id"] or identity(document) != identity(original):
            raise ValueError("Corrected document does not match original pages and lines")
    digest_value = digest(corrected.read_bytes())
    if correction["corrected_sha256"] is not None and correction["corrected_sha256"] != digest_value:
        raise ValueError("Corrected document hash changed")
    return document, content, digest_value
