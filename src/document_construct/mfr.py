"""Join independently produced MFR metadata without opening images or models."""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path

from src.contracts.io import loads_json, resolve_path
from src.mfr.contract import COUNTERS, IDENTITY, PREDICTION, counts, page_status

from .inputs import _check_preserved, _line_index, _page, checked_json, validate_manifest
from .resolver import issue


def load_mfr(root, manifest_path, primary, provenance):
    """Bind both branches to the exact same classification manifest bytes."""
    if primary["stage"] not in ("svtr", "line_classification"):
        raise ValueError("MFR merge requires a Classification or SVTR primary manifest")
    path = Path(manifest_path)
    path = path if path.is_absolute() else root / path
    relative = path.absolute().relative_to(root).as_posix()
    if path.name != "manifest.json":
        raise ValueError("Expected completed MFR manifest.json")
    data = resolve_path(root, relative).read_bytes()
    manifest = loads_json(data.decode("utf-8"))
    validate_manifest(manifest, stages=("mfr",))
    reference = manifest.get("source_classification", {})
    origin = next((p for p in provenance if p["stage"] == "line_classification"), None)
    if (not isinstance(reference, dict) or origin is None or reference.get("run_id") != origin["run_id"]
            or reference.get("manifest_sha256") != origin["sha256"]):
        raise ValueError("MFR and primary input must share the same classification run and SHA-256")
    classification = checked_json(root, reference.get("snapshot_path") or reference.get("manifest_path"), origin["sha256"])
    validate_manifest(classification)
    if classification["stage"] != "line_classification" or classification["run_id"] != origin["run_id"]:
        raise ValueError("Invalid MFR classification source")
    expected = {(e["page_id"], e["page_index"]) for e in classification["pages"]}
    if {(e["page_id"], e["page_index"]) for e in manifest["pages"]} != expected:
        raise ValueError("MFR page inventory differs from classification")
    for entry in [manifest, *manifest["pages"]]:
        summary = entry.get("counts")
        if (not isinstance(summary, dict) or set(summary) != set(COUNTERS)
                or any(type(n) is not int or n < 0 for n in summary.values())):
            raise ValueError("Invalid MFR counts")
        if "line_count" in entry and sum(summary.values()) != entry["line_count"]:
            raise ValueError("MFR counts differ from line count")
    if manifest["counts"] != {key: sum(e["counts"][key] for e in manifest["pages"]) for key in COUNTERS}:
        raise ValueError("MFR aggregate counts differ from pages")
    return manifest, data, relative, classification


def merge_mfr(root, pages, manifest, classification, provenance, issues):
    entries = {e["page_id"]: e for e in manifest["pages"]}
    class_entries = {e["page_id"]: e for e in classification["pages"]}
    for page in pages:
        pid = page["page_id"]
        try:
            if "mfr" in page or any("mfr" in line for line in page["lines"]):
                raise ValueError("Primary input already contains reserved MFR fields")
            entry, class_entry = entries[pid], class_entries[pid]
            source = _page(root, classification, class_entry)
            classified = _line_index(source["lines"])
            recognition = _page(root, manifest, entry)
            predictions = _line_index(recognition["lines"])
            if (set(predictions) != set(classified) or len(predictions) != entry["line_count"]
                    or len(classified) != class_entry["line_count"]
                    or recognition.get("source_classification") != {"run_id": classification["run_id"], **class_entry}):
                raise ValueError("MFR/classification line inventory or provenance mismatch")
            summary = counts(recognition["lines"])
            if recognition.get("counts") != summary or entry["counts"] != summary:
                raise ValueError("MFR prediction counts differ from manifest")
            # A failed enrichment may elevate the recognition status to failed.
            expected_status = page_status(source["status"], summary)
            if recognition["status"] not in (expected_status, "failed"):
                raise ValueError("MFR status differs from recognition results")
            if entry.get("ocr_path") is None:
                raise ValueError("MFR enriched OCR is unavailable")
            enriched = _page(root, manifest, entry, enriched=True)
            enriched_lines = _line_index(enriched["lines"])
            if set(enriched_lines) != set(classified):
                raise ValueError("MFR enriched OCR inventory mismatch")
            block = enriched["mfr"]
            if (block.get("recognition") != {"path": entry["sidecar_path"], "sha256": entry["sidecar_sha256"]}
                    or (block.get("model") is not None and block["model"] != manifest.get("model"))
                    or (sum(summary[k] for k in ("recognized", "empty", "uncertain")) > 0 and block.get("model") is None)
                    or any(block.get(k) != recognition.get(k) for k in (
                        "module_version", "run_id", "created_at", "status", "counts", "issues", "source_classification"
                    )) or block.get("source_ocr") != source.get("source_ocr")):
                raise ValueError("MFR enriched OCR metadata differs from recognition")
            origin = source["source_ocr"]
            original = checked_json(root, origin["sidecar_path"], origin["sidecar_sha256"])
            if (original.get("run_id") != origin["run_id"] or original.get("page_id") != pid
                    or original.get("page_index") != class_entry["page_index"]
                    or any(original.get(k) != origin[k] for k in ("status", "content_status"))):
                raise ValueError("MFR original OCR identity mismatch")
            _check_preserved(original, enriched)
            original_lines = _line_index(original["lines"])
            if set(original_lines) != set(classified):
                raise ValueError("MFR original OCR inventory mismatch")
            for lid, category in classified.items():
                prediction, combined = predictions[lid], enriched_lines[lid]
                if (any(category.get(k) != v for k, v in original_lines[lid].items())
                        or any(prediction.get(k) != category.get(k) for k in IDENTITY)
                        or any(combined.get(k) != v for k, v in category.items())):
                    raise ValueError("MFR changed classification content, order or crop")
                expected = {k: deepcopy(prediction[k]) for k in PREDICTION}
                if "skip_reason" in prediction:
                    expected["skip_reason"] = prediction["skip_reason"]
                if combined.get("mfr") != expected:
                    raise ValueError("MFR enriched OCR changed prediction")
            # Validate the complete join before changing even one primary line.
            for line in page["lines"]:
                lid = line.get("line_id")
                if lid not in classified or any(line.get(k) != v for k, v in classified[lid].items()):
                    raise ValueError("Primary line differs from MFR classification source")
            for line in page["lines"]:
                line["mfr"] = deepcopy(enriched_lines[line["line_id"]]["mfr"])
            page["mfr"] = deepcopy(block)
            page["construct_provenance"]["source_manifests"] = deepcopy(provenance)
        except (ValueError, OSError, KeyError, TypeError) as error:
            issues.append(issue("MFR_MERGE_INPUT_ERROR", str(error), "error", page_id=pid))
