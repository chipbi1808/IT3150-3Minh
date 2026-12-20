"""Consume completed OCR runs and publish independent classification artifacts."""

import re
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

from src.contracts.io import (
    loads_json,
    output_path,
    relative_path,
    resolve_path,
    write_json_exclusive,
)
from src.hunyuan_ocr.artifacts import aggregate_status, save_bytes

from . import __version__
from .rules import LABELS, RULES_VERSION, classify_content

_STATUSES = ("success", "no_content", "review_required", "failed")
_CONTENTS = ("detected", "no_content", "failed")
_DIGEST = re.compile(r"[0-9a-f]{64}")


def _now():
    return datetime.now(timezone.utc).isoformat()


def _counts(lines):
    return {label: sum(line["label"] == label for line in lines) for label in LABELS}


def _id(value):
    return isinstance(value, str) and bool(value.strip())


def _digest(value):
    return isinstance(value, str) and _DIGEST.fullmatch(value) is not None


def _load_manifest(root, manifest_path):
    path = Path(manifest_path)
    path = path if path.is_absolute() else root / path
    relative = path.absolute().relative_to(root).as_posix()
    if path.name != "manifest.json":
        raise ValueError("Expected the completed OCR manifest.json")
    data = resolve_path(root, relative).read_bytes()
    value = loads_json(data.decode("utf-8"))
    try:
        if (
            type(value["artifact_format_version"]) is not int
            or value["artifact_format_version"] != 1
            or value["stage"] != "hunyuan_ocr"
            or not _id(value["run_id"])
            or value["status"] not in ("success", "review_required", "failed")
            or not isinstance(value["pages"], list)
            or not value["pages"]
        ):
            raise ValueError("Expected a completed HunyuanOCR version 1 run")
        page_ids, indices, paths = set(), set(), set()
        for entry in value["pages"]:
            if (
                not _id(entry["page_id"])
                or entry["page_id"] in page_ids
                or type(entry["page_index"]) is not int
                or entry["page_index"] < 1
                or entry["page_index"] in indices
                or entry["status"] not in _STATUSES
                or entry["content_status"] not in _CONTENTS
                or type(entry["line_count"]) is not int
                or entry["line_count"] < 0
                or not _digest(entry["sidecar_sha256"])
            ):
                raise ValueError("Invalid or duplicate OCR page entry")
            relative_path(entry["sidecar_path"])
            if entry["sidecar_path"] in paths:
                raise ValueError("Duplicate OCR sidecar path")
            page_ids.add(entry["page_id"])
            indices.add(entry["page_index"])
            paths.add(entry["sidecar_path"])
        if value["status"] != aggregate_status([e["status"] for e in value["pages"]]):
            raise ValueError("OCR manifest aggregate status does not match pages")
    except (KeyError, TypeError) as error:
        raise ValueError("Incomplete OCR manifest") from error
    return value, data, relative


def _load_page(root, entry, source_run_id, seen_lines):
    data = resolve_path(root, entry["sidecar_path"]).read_bytes()
    if sha256(data).hexdigest() != entry["sidecar_sha256"]:
        raise ValueError("OCR sidecar SHA-256 does not match manifest")
    value = loads_json(data.decode("utf-8"))
    try:
        if (
            type(value["artifact_format_version"]) is not int
            or value["artifact_format_version"] != 1
            or type(value["page_index"]) is not int
            or value["run_id"] != source_run_id
            or any(value[key] != entry[key] for key in (
                "page_id", "page_index", "status", "content_status"
            ))
            or not isinstance(value["lines"], list)
            or len(value["lines"]) != entry["line_count"]
            or not isinstance(value["issues"], list)
            or any(not isinstance(issue, dict) for issue in value["issues"])
        ):
            raise ValueError("OCR sidecar does not match manifest")
        lines = value["lines"]
        content = value["content_status"]
        if (
            (content == "detected") != bool(lines)
            or (value["status"] == "failed") != (content == "failed")
            or (value["status"] == "no_content" and content != "no_content")
            or (value["status"] == "success" and content != "detected")
        ):
            raise ValueError("OCR status/content/line count are inconsistent")
        ids = set()
        for order, line in enumerate(lines, 1):
            if (
                not _id(line["line_id"])
                or line["line_id"] in ids
                or line["line_id"] in seen_lines
                or line["page_id"] != entry["page_id"]
                or type(line["reading_order"]) is not int
                or line["reading_order"] != order
                or not isinstance(line["hunyuan_content"], str)
                or "label" in line
                or "classification" in line
            ):
                raise ValueError("Invalid OCR line identity/order/content or reserved fields")
            bbox = line["bbox"]
            if (
                not isinstance(bbox, list)
                or len(bbox) != 4
                or any(type(edge) is not int or edge < 0 for edge in bbox)
                or bbox[0] >= bbox[2]
                or bbox[1] >= bbox[3]
                or not _digest(line["crop_sha256"])
            ):
                raise ValueError("Invalid OCR line bbox/crop metadata")
            relative_path(line["crop_path"])
            ids.add(line["line_id"])
        seen_lines.update(ids)
    except (KeyError, TypeError) as error:
        raise ValueError("Incomplete OCR sidecar") from error
    return value


def _process_page(root, entry, source_run_id, run_id, seen_lines):
    result = {
        "artifact_format_version": 1,
        "module_version": __version__,
        "stage": "line_classification",
        "run_id": run_id,
        "page_id": entry["page_id"],
        "page_index": entry["page_index"],
        "created_at": _now(),
        "status": "failed",
        "content_status": "failed",
        "source_ocr": {
            "run_id": source_run_id,
            **{key: entry[key] for key in (
                "sidecar_path", "sidecar_sha256", "status", "content_status"
            )},
        },
        "lines": [],
        "label_counts": dict.fromkeys(LABELS, 0),
        "issues": [],
    }
    try:
        source = _load_page(root, entry, source_run_id, seen_lines)
        result["issues"] = deepcopy(source["issues"])
        result["status"] = source["status"]
        result["content_status"] = source["content_status"]
        for line in source["lines"]:
            classified = deepcopy(line)
            classified.update(classify_content(line["hunyuan_content"]))
            result["lines"].append(classified)
        result["label_counts"] = _counts(result["lines"])
    except (ValueError, OSError, KeyError, TypeError) as error:
        result.update(status="failed", content_status="failed", lines=[])
        result["issues"].append({"code": "CLASSIFICATION_INPUT_ERROR", "message": str(error)})
    return result


def run_classification(manifest_path: Path, artifact_root: Path, run_id: str) -> dict:
    """Classify each page, preserving source failures and immutable run outputs."""
    if not isinstance(run_id, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", run_id
    ):
        raise ValueError("Invalid run ID")
    root = Path(artifact_root).resolve(strict=True)
    manifest, manifest_bytes, source_path = _load_manifest(root, manifest_path)
    run = output_path(root, f"outputs/line_classification/{run_id}")
    run.parent.mkdir(parents=True, exist_ok=True)
    run.mkdir()
    try:
        write_json_exclusive(run / "started.json", {"run_id": run_id, "created_at": _now()})
        input_hash = save_bytes(run / "ocr_manifest.json", manifest_bytes)
        entries, seen_lines = [], set()
        for entry in manifest["pages"]:
            directory = run / f"page_{entry['page_index']:04d}"
            directory.mkdir()
            result = _process_page(root, entry, manifest["run_id"], run_id, seen_lines)
            path = directory / "classification.json"
            digest = write_json_exclusive(path, result)
            entries.append({
                **{key: result[key] for key in (
                    "page_id", "page_index", "status", "content_status", "label_counts"
                )},
                "line_count": len(result["lines"]),
                "sidecar_path": path.relative_to(root).as_posix(),
                "sidecar_sha256": digest,
            })
        report = {
            "artifact_format_version": 1,
            "module_version": __version__,
            "rules_version": RULES_VERSION,
            "run_id": run_id,
            "stage": "line_classification",
            "created_at": _now(),
            "status": aggregate_status([e["status"] for e in entries]),
            "source_ocr": {
                "run_id": manifest["run_id"],
                "manifest_path": source_path,
                "manifest_sha256": input_hash,
                "snapshot_path": (run / "ocr_manifest.json").relative_to(root).as_posix(),
            },
            "label_counts": {
                label: sum(e["label_counts"][label] for e in entries) for label in LABELS
            },
            "pages": entries,
        }
        write_json_exclusive(run / "manifest.json", report)
        return report
    except (ValueError, OSError) as error:
        write_json_exclusive(run / "failure.json", {"status": "failed", "error": str(error)})
        raise
