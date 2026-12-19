"""Run SVTR on verified text crops and publish independent immutable artifacts."""

import re
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
from io import BytesIO
from pathlib import Path

from PIL import Image

from src.contracts.io import output_path, resolve_path, write_json_exclusive
from src.hunyuan_ocr.artifacts import aggregate_status, save_bytes

from . import __version__
from .artifacts import load_manifest, load_page
from .enrichment import enrich_ocr
from .model import DEFAULT_MODEL, SVTRRecognizer

COUNTERS = ("recognized", "empty", "skipped", "failed")


def now():
    return datetime.now(timezone.utc).isoformat()


def counts(lines):
    names = {"ok": "recognized", "empty_prediction": "empty", "skipped": "skipped", "failed": "failed"}
    result = dict.fromkeys(COUNTERS, 0)
    for line in lines:
        result[names[line["status"]]] += 1
    return result


def reserve_run(root, run_id):
    if not isinstance(run_id, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", run_id):
        raise ValueError("Invalid run ID")
    run = output_path(root, f"outputs/svtr/{run_id}")
    run.parent.mkdir(parents=True, exist_ok=True)
    run.mkdir()
    write_json_exclusive(run / "started.json", {"run_id": run_id, "created_at": now()})
    return run


def recognize_line(root, directory, line, get_recognizer):
    record = {key: deepcopy(line[key]) for key in (
        "page_id", "line_id", "reading_order", "bbox", "crop_path", "crop_sha256", "label"
    )}
    record.update(text=None, confidence=None, status="skipped", issues=[],
                  elapsed_seconds=0.0, preprocessing=None, model_input=None)
    if line["label"] != "text":
        record["skip_reason"] = "LABEL_NOT_TEXT"
        return record
    try:
        data = resolve_path(root, line["crop_path"]).read_bytes()
        if sha256(data).hexdigest() != line["crop_sha256"]:
            raise ValueError("Crop SHA-256 mismatch")
        with Image.open(BytesIO(data)) as image:
            box = line["bbox"]
            if image.size != (box[2] - box[0], box[3] - box[1]):
                raise ValueError("Crop dimensions disagree with line bbox")
    except (OSError, ValueError, Image.DecompressionBombError) as error:
        record.update(status="failed", issues=[{"code": "SVTR_CROP_INPUT_ERROR", "message": str(error)}])
        return record
    inputs = directory / "recognition_inputs"
    inputs.mkdir(exist_ok=True)
    path = inputs / f"line_{line['reading_order']:04d}.png"
    active = get_recognizer()  # Initialization/configuration failures must propagate.
    try:
        result = active.recognize_bytes(data, input_path=path)
    except (RuntimeError, ValueError) as error:
        record.update(status="failed", issues=[{"code": "SVTR_REGION_INFERENCE_FAILED",
                      "message": f"Countercheck failed ({type(error).__name__}); Hunyuan retained"}])
        return record
    if result.get("status") == "failed":
        result = {**result, "text": None, "confidence": None}

    record.update(result)
    if record["model_input"] is not None:
        record["model_input"]["path"] = Path(record["model_input"]["path"]).relative_to(root).as_posix()
    elif record["preprocessing"] is not None:
        record["model_input"] = {"path": line["crop_path"], "sha256": line["crop_sha256"]}
    return record


def process_page(root, directory, source, get_recognizer, *, tolerate_region_errors=False):
    lines = [recognize_line(root, directory, line, get_recognizer) for line in source["lines"]]
    summary = counts(lines)
    status = source["status"]
    if summary["failed"]:
        status = ("review_required" if tolerate_region_errors and status != "failed" else "failed")
    elif summary["empty"] and status != "failed":
        status = "review_required"
    return lines, summary, status


def run_svtr(classification_manifest, artifact_root, run_id, model_dir=DEFAULT_MODEL, *, recognizer=None,
             tolerate_region_errors=False):
    root = Path(artifact_root).resolve(strict=True)
    manifest, manifest_bytes, source_path = load_manifest(root, classification_manifest)
    run = reserve_run(root, run_id)
    # Lazily initialize so no-text and upstream-failed runs need no Paddle/model.
    active = recognizer

    def get_recognizer():
        nonlocal active
        if active is None:
            active = SVTRRecognizer(model_dir)
        return active

    try:
        input_hash = save_bytes(run / "classification_manifest.json", manifest_bytes)
        entries, seen_lines = [], set()
        for entry in sorted(manifest["pages"], key=lambda item: item["page_index"]):
            directory = run / f"page_{entry['page_index']:04d}"
            directory.mkdir()
            result = {
                "artifact_format_version": 1, "module_version": __version__,
                "stage": "svtr", "run_id": run_id, "created_at": now(),
                "page_id": entry["page_id"], "page_index": entry["page_index"],
                "status": "failed", "content_status": entry["content_status"],
                "source_classification": {"run_id": manifest["run_id"], **entry},
                "lines": [], "counts": dict.fromkeys(COUNTERS, 0), "issues": [],
            }
            enriched = None
            try:
                source = load_page(root, entry, manifest["run_id"], seen_lines)
            except (ValueError, OSError) as error:
                result["issues"].append({"code": "SVTR_CLASSIFICATION_INPUT_ERROR", "message": str(error)})
            else:
                result["issues"] = deepcopy(source["issues"])
                result["lines"], result["counts"], result["status"] = process_page(
                    root, directory, source, get_recognizer, tolerate_region_errors=tolerate_region_errors
                )
                try:
                    enriched = enrich_ocr(root, source, result, active.describe() if active is not None else None)
                except (ValueError, OSError) as error:
                    result["status"] = "failed"
                    result["issues"].append({"code": "SVTR_OCR_ENRICHMENT_ERROR", "message": str(error)})
            path = directory / "recognition.json"
            digest = write_json_exclusive(path, result)
            ocr_path, ocr_digest = None, None
            if enriched is not None:
                enriched["svtr"]["recognition"] = {
                    "path": path.relative_to(root).as_posix(), "sha256": digest,
                }
                combined_path = directory / "ocr.json"
                ocr_digest = write_json_exclusive(combined_path, enriched)
                ocr_path = combined_path.relative_to(root).as_posix()
            entries.append({
                **{key: result[key] for key in ("page_id", "page_index", "status", "content_status", "counts")},
                "line_count": len(result["lines"]),
                "sidecar_path": path.relative_to(root).as_posix(), "sidecar_sha256": digest,
                "ocr_path": ocr_path, "ocr_sha256": ocr_digest,
            })
        report = {
            "artifact_format_version": 1, "module_version": __version__, "stage": "svtr",
            "run_id": run_id, "created_at": now(),
            "status": aggregate_status([entry["status"] for entry in entries]),
            "source_classification": {
                "run_id": manifest["run_id"], "manifest_path": source_path,
                "manifest_sha256": input_hash,
                "snapshot_path": (run / "classification_manifest.json").relative_to(root).as_posix(),
            },
            "model": active.describe() if active is not None else None,
            "counts": {key: sum(entry["counts"][key] for entry in entries) for key in COUNTERS},
            "pages": entries,
        }
        write_json_exclusive(run / "manifest.json", report)
        return report
    except (ValueError, OSError, RuntimeError, ImportError) as error:
        write_json_exclusive(run / "failure.json", {"status": "failed", "error": str(error)})
        raise


def run_crop(crop_path, artifact_root, run_id, model_dir=DEFAULT_MODEL, *, recognizer=None):
    root = Path(artifact_root).resolve(strict=True)
    source = Path(crop_path)
    source = source if source.is_absolute() else root / source
    data = source.read_bytes()
    with Image.open(BytesIO(data)) as image:
        width, height = image.size
    run = reserve_run(root, run_id)
    try:
        digest = save_bytes(run / "source_crop", data)
        line = {
            "page_id": "crop", "line_id": "crop_line_1", "reading_order": 1,
            "bbox": [0, 0, width, height], "label": "text", "crop_sha256": digest,
            "crop_path": (run / "source_crop").relative_to(root).as_posix(),
        }
        active = recognizer if recognizer is not None else SVTRRecognizer(model_dir)
        result = recognize_line(root, run, line, lambda: active)
        digest = write_json_exclusive(run / "recognition.json", result)
        report = {
            "artifact_format_version": 1, "module_version": __version__, "stage": "svtr",
            "run_id": run_id, "created_at": now(), "mode": "crop",
            "status": {"ok": "success", "empty_prediction": "review_required", "failed": "failed"}[result["status"]],
            "source_crop": {"path": line["crop_path"], "sha256": line["crop_sha256"]},
            "model": active.describe(), "counts": counts([result]),
            "sidecar_path": (run / "recognition.json").relative_to(root).as_posix(),
            "sidecar_sha256": digest,
        }
        write_json_exclusive(run / "manifest.json", report)
        return report
    except (ValueError, OSError, RuntimeError, ImportError) as error:
        write_json_exclusive(run / "failure.json", {"status": "failed", "error": str(error)})
        raise
