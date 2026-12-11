"""Publish a completed document run only after all three exports are durable."""

from datetime import datetime, timezone
from hashlib import sha256
import os
from pathlib import Path
import re
import tempfile

from src.contracts.io import output_path, write_json_exclusive

from . import __version__
from .assembly import construct_document, refresh_summary
from .inputs import load_inputs
from .resolver import DEFAULT_REVIEW_THRESHOLD, check_threshold
from .validation import validate_document

EXIT_CODES = {"success": 0, "review_required": 2, "failed": 1}


def write_bytes_exclusive(path, content):
    fd, temporary = tempfile.mkstemp(prefix=".export-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temporary, path, follow_symlinks=False)
    finally:
        os.unlink(temporary)
    return sha256(content).hexdigest()


def run_construct(manifest_path, artifact_root, run_id, *, svtr_review_threshold=DEFAULT_REVIEW_THRESHOLD,
                  mfr_manifest=None):
    check_threshold(svtr_review_threshold)
    if not isinstance(run_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", run_id):
        raise ValueError("Invalid run ID")
    root = Path(artifact_root).resolve(strict=True)
    primary, data, source_path, pages, inventory, provenance, issues = load_inputs(root, manifest_path)
    mfr_source = None
    if mfr_manifest is not None:
        from .mfr import load_mfr, merge_mfr
        mfr, mfr_data, mfr_path, classification = load_mfr(root, mfr_manifest, primary, provenance)
        provenance.append({"stage": "mfr", "run_id": mfr["run_id"], "path": mfr_path,
                           "sha256": sha256(mfr_data).hexdigest()})
        merge_mfr(root, pages, mfr, classification, provenance, issues)
        mfr_source = (mfr, mfr_data, mfr_path)
    document = construct_document(pages, source_inventory=inventory, svtr_review_threshold=svtr_review_threshold)
    document["issues"].extend(issues)
    # Unavailable upstream inventory cannot certify completeness, even when the
    # latest sidecar contains apparently contiguous lines.
    if any(item["code"] in ("UPSTREAM_MANIFEST_ERROR", "SOURCE_OCR_INPUT_ERROR", "EXTRA_SOURCE_PAGE") for item in issues):
        document["gaps"].append({"kind": "source_inventory"})
    refresh_summary(document)
    created_at = datetime.now(timezone.utc).isoformat()
    document.update(run_id=run_id, module_version=__version__, created_at=created_at,
                    source_manifests=provenance)
    content = validate_document(document)
    run = output_path(root, f"outputs/document_construct/{run_id}")
    run.parent.mkdir(parents=True, exist_ok=True)
    run.mkdir()
    try:
        write_json_exclusive(run / "started.json", {"run_id": run_id, "created_at": created_at})
        input_hash = write_bytes_exclusive(run / "input_manifest.json", data)
        extra_source = None
        if mfr_source is not None:
            mfr, mfr_data, mfr_path = mfr_source
            extra_source = {"run_id": mfr["run_id"], "manifest_path": mfr_path,
                            "manifest_sha256": write_bytes_exclusive(run / "mfr_manifest.json", mfr_data),
                            "snapshot_path": (run / "mfr_manifest.json").relative_to(root).as_posix()}
        exports = {}
        for name in ("document.md", "document.txt"):
            path = run / name
            exports[name] = {"path": path.relative_to(root).as_posix(),
                             "sha256": write_bytes_exclusive(path, content)}
        path = run / "document.json"
        exports[path.name] = {"path": path.relative_to(root).as_posix(),
                              "sha256": write_json_exclusive(path, document)}
        report = {
            "artifact_format_version": 1, "module_version": __version__, "stage": "document_construct",
            "run_id": run_id, "created_at": created_at, "status": document["status"],
            "export_completed": True, "exit_code": EXIT_CODES[document["status"]],
            "is_complete": document["is_complete"], "is_provisional": document["is_provisional"],
            "is_fully_verified": document["is_fully_verified"],
            "verification_summary": document["verification_summary"], "policy": document["policy"],
            "source": {"run_id": primary["run_id"], "manifest_path": source_path,
                       "manifest_sha256": input_hash, "snapshot_path": (run / "input_manifest.json").relative_to(root).as_posix()},
            "exports": exports, "gap_count": len(document["gaps"]), "unresolved_count": len(document["unresolved"]),
            "issues": document["issues"],
        }
        if extra_source is not None:
            report["source_mfr"] = extra_source
        write_json_exclusive(run / "manifest.json", report)
        return report
    except (ValueError, OSError) as error:
        try:
            write_json_exclusive(run / "failure.json", {"run_id": run_id, "status": "failed", "error": str(error)})
        except OSError:
            pass
        raise
