"""Run ownership, saved-stage integrity and an exclusive orchestration lock."""

from contextlib import contextmanager
import fcntl
import os
from pathlib import Path

from src.contracts.io import output_path, read_json
from src.document_export import render_markdown
from src.llm_correction.capture_progress import capture_store, digest
from src.llm_correction.inputs import load_exam, validate_source_document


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
            or not isinstance(correction.get("sources"), dict)
            or "corrected_sha256" not in correction or "markdown_sha256" not in report
            or not isinstance(report.get("artifacts"), dict)
            or any(not isinstance(v, str) for v in report["artifacts"].values())
            or not isinstance(report.get("counts"), dict)
            or any(type(v) is not int or v < 0 for v in report["counts"].values())
            or not isinstance(report.get("warning_codes"), list)
            or any(not isinstance(v, str) for v in report["warning_codes"])):
        raise ValueError("Invalid runner provenance")
    return report


def check_corrected(output, correction):
    """Recheck guard, exact source lineage and any committed artifact hashes."""
    if source_hashes(output) != correction["sources"]:
        raise ValueError("Correction source hashes changed")
    corrected = output_path(output, "corrected.json")
    document = read_json(corrected)
    content = render_markdown(document)  # Schema and immutable-span guard.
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
