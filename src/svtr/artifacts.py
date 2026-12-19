"""Validate completed classification inputs before recognizing any crops."""

import re
from hashlib import sha256
from pathlib import Path

from src.contracts.io import loads_json, relative_path, resolve_path
from src.hunyuan_ocr.artifacts import aggregate_status

LABELS = ("text", "formula", "mixed")
STATUSES = ("success", "no_content", "review_required", "failed")


def valid_id(value):
    return isinstance(value, str) and bool(value.strip())


def digest(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def label_counts(lines):
    return {label: sum(line["label"] == label for line in lines) for label in LABELS}


def check_counts(value):
    if (not isinstance(value, dict) or set(value) != set(LABELS)
            or any(type(count) is not int or count < 0 for count in value.values())):
        raise ValueError("Invalid classification label counts")


def load_manifest(root, manifest_path):
    path = Path(manifest_path)
    path = path if path.is_absolute() else root / path
    relative = path.absolute().relative_to(root).as_posix()
    if path.name != "manifest.json":
        raise ValueError("Expected completed classification manifest.json")
    data = resolve_path(root, relative).read_bytes()
    value = loads_json(data.decode("utf-8"))
    try:
        if (type(value["artifact_format_version"]) is not int
                or value["artifact_format_version"] != 1
                or value["stage"] != "line_classification"
                or not valid_id(value["run_id"])
                or value["status"] not in ("success", "review_required", "failed")
                or not isinstance(value["pages"], list) or not value["pages"]):
            raise ValueError("Expected completed line classification v1 run")
        page_ids, indices, paths = set(), set(), set()
        for page in value["pages"]:
            if (not valid_id(page["page_id"]) or page["page_id"] in page_ids
                    or type(page["page_index"]) is not int or page["page_index"] < 1
                    or page["page_index"] in indices or page["status"] not in STATUSES
                    or page["content_status"] not in ("detected", "no_content", "failed")
                    or type(page["line_count"]) is not int or page["line_count"] < 0
                    or not digest(page["sidecar_sha256"])):
                raise ValueError("Invalid/duplicate classification page entry")
            relative_path(page["sidecar_path"])
            if page["sidecar_path"] in paths:
                raise ValueError("Duplicate classification sidecar path")
            check_counts(page["label_counts"])
            if sum(page["label_counts"].values()) != page["line_count"]:
                raise ValueError("Classification counts disagree with line count")
            page_ids.add(page["page_id"])
            indices.add(page["page_index"])
            paths.add(page["sidecar_path"])
        check_counts(value["label_counts"])
        if value["label_counts"] != {
            key: sum(page["label_counts"][key] for page in value["pages"]) for key in LABELS
        } or value["status"] != aggregate_status([page["status"] for page in value["pages"]]):
            raise ValueError("Classification aggregate does not match pages")
    except (KeyError, TypeError, AttributeError) as error:
        raise ValueError("Incomplete classification manifest") from error
    return value, data, relative


def load_page(root, entry, run_id, seen_lines):
    data = resolve_path(root, entry["sidecar_path"]).read_bytes()
    if sha256(data).hexdigest() != entry["sidecar_sha256"]:
        raise ValueError("Classification sidecar SHA-256 mismatch")
    value = loads_json(data.decode("utf-8"))
    try:
        if (type(value["artifact_format_version"]) is not int
                or value["artifact_format_version"] != 1
                or value["stage"] != "line_classification" or value["run_id"] != run_id
                or type(value["page_index"]) is not int
                or any(value[key] != entry[key] for key in (
                    "page_id", "page_index", "status", "content_status", "label_counts"))
                or not isinstance(value["lines"], list)
                or len(value["lines"]) != entry["line_count"]
                or not isinstance(value["issues"], list)
                or any(not isinstance(issue, dict) for issue in value["issues"])):
            raise ValueError("Classification sidecar does not match manifest")
        content = value["content_status"]
        if ((content == "detected") != bool(value["lines"])
                or (value["status"] == "failed") != (content == "failed")
                or (value["status"] == "success" and content != "detected")
                or (value["status"] == "no_content" and content != "no_content")):
            raise ValueError("Classification status/content inventory mismatch")
        ids = set()
        for order, line in enumerate(value["lines"], 1):
            if (not valid_id(line["line_id"]) or line["line_id"] in ids
                    or line["line_id"] in seen_lines or line["page_id"] != entry["page_id"]
                    or type(line["reading_order"]) is not int or line["reading_order"] != order
                    or line["label"] not in LABELS
                    or not isinstance(line["hunyuan_content"], str)
                    or not isinstance(line["classification"], dict)
                    or not digest(line["crop_sha256"])):
                raise ValueError("Invalid classification line identity/order/label/crop")
            box = line["bbox"]
            if (not isinstance(box, list) or len(box) != 4
                    or any(type(edge) is not int or edge < 0 for edge in box)
                    or box[0] >= box[2] or box[1] >= box[3]):
                raise ValueError("Invalid line bbox")
            relative_path(line["crop_path"])
            ids.add(line["line_id"])
        if label_counts(value["lines"]) != entry["label_counts"]:
            raise ValueError("Classification labels disagree with counts")
        seen_lines.update(ids)
    except (KeyError, TypeError, AttributeError) as error:
        raise ValueError("Incomplete classification sidecar") from error
    return value
