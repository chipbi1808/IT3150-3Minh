"""Read metadata snapshots only. Never import OCR, recognition or image runtimes."""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path

from src.contracts.io import loads_json, relative_path, resolve_path

from .assembly import digest, page_inventory, valid_id
from .resolver import issue

STAGES = ("hunyuan_ocr", "line_classification", "svtr")
STATUSES = ("success", "no_content", "review_required", "failed")


def checked_json(root, path, expected_hash):
    if not digest(expected_hash):
        raise ValueError("Invalid artifact SHA-256")
    data = resolve_path(root, path).read_bytes()
    if sha256(data).hexdigest() != expected_hash:
        raise ValueError("Artifact SHA-256 mismatch")
    value = loads_json(data.decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError("Artifact must be a JSON object")
    return value


def validate_manifest(value, *, preprocessing=False, stages=STAGES):
    if (not isinstance(value, dict) or type(value.get("artifact_format_version")) is not int
            or value["artifact_format_version"] != 1 or not valid_id(value.get("run_id"))
            or value.get("status") not in ("success", "review_required", "failed")):
        raise ValueError("Invalid completed manifest version/run/status")
    if not preprocessing and (value.get("stage") not in stages or value.get("mode") == "crop"):
        raise ValueError("Expected a completed HunyuanOCR, Classification or document SVTR manifest")
    pages = value.get("pages")
    page_inventory(pages)
    paths = set()
    for entry in pages:
        if entry.get("status") not in STATUSES:
            raise ValueError("Invalid page status")
        relative_path(entry.get("sidecar_path"))
        if entry["sidecar_path"] in paths or not digest(entry.get("sidecar_sha256")):
            raise ValueError("Invalid/duplicate page sidecar reference")
        paths.add(entry["sidecar_path"])
        if not preprocessing:
            if (type(entry.get("line_count")) is not int or entry["line_count"] < 0
                    or entry.get("content_status") not in ("detected", "no_content", "failed")):
                raise ValueError("Invalid page line count/content status")
            if entry.get("ocr_path") is not None:
                relative_path(entry["ocr_path"])
                if not digest(entry.get("ocr_sha256")):
                    raise ValueError("Invalid enriched OCR SHA-256")
    statuses = [entry["status"] for entry in pages]
    aggregate = "failed" if "failed" in statuses else ("review_required" if "review_required" in statuses else "success")
    if aggregate != value["status"]:
        raise ValueError("Manifest status differs from page aggregate")


def _page(root, manifest, entry, *, enriched=False):
    path_key, hash_key = ("ocr_path", "ocr_sha256") if enriched else ("sidecar_path", "sidecar_sha256")
    value = checked_json(root, entry[path_key], entry[hash_key])
    if (type(value.get("artifact_format_version")) is not int or value["artifact_format_version"] != 1
            or value.get("page_id") != entry["page_id"]
            or type(value.get("page_index")) is not int or value["page_index"] != entry["page_index"]
            or not isinstance(value.get("lines"), list) or not isinstance(value.get("issues"), list)
            or any(key in value and not isinstance(value[key], dict) for key in ("svtr", "preprocessing"))):
        raise ValueError("Page sidecar identity/structure differs from manifest")
    if enriched:
        block = value.get(manifest["stage"])
        if not isinstance(block, dict) or block.get("run_id") != manifest["run_id"] or block.get("status") != entry["status"]:
            raise ValueError("Enriched OCR SVTR run/status mismatch")
    elif (value.get("run_id") != manifest["run_id"]
          or value.get("status") != entry["status"] or value.get("content_status") != entry["content_status"]):
        raise ValueError("Page sidecar run/status differs from manifest")
    if not enriched and manifest["stage"] != "hunyuan_ocr" and value.get("stage") != manifest["stage"]:
        raise ValueError("Page sidecar stage differs from manifest")
    if value.get("content_status") == "no_content" and value["lines"]:
        raise ValueError("No-content sidecar contains lines")
    return value


def _line_index(lines):
    if any(not isinstance(line, dict) or not valid_id(line.get("line_id")) for line in lines):
        raise ValueError("Invalid line identity in source join")
    indexed = {line["line_id"]: line for line in lines}
    if len(indexed) != len(lines):
        raise ValueError("Duplicate line identity in source join")
    return indexed


def _check_preserved(original, candidate):
    """Allow a missing line to become a gap; reject changed source text/geometry."""
    if any(candidate.get(key) != value for key, value in original.items()
           if key not in ("lines", "construct_provenance")):
        raise ValueError("Derived OCR changed source page metadata")
    source = _line_index(original["lines"])
    # Ambiguous candidate IDs are handled by assembly without silently deduplicating.
    for line in candidate["lines"]:
        if not isinstance(line, dict) or not valid_id(line.get("line_id")) or line["line_id"] not in source:
            continue
        # Assembly quarantines ambiguous/changed orders against expected_lines;
        # retain the other trustworthy lines instead of failing the whole page.
        if any(line.get(key) != value for key, value in source[line["line_id"]].items() if key != "reading_order"):
            raise ValueError("Derived OCR changed original line content/geometry")


def load_inputs(root, manifest_path):
    path = Path(manifest_path)
    path = path if path.is_absolute() else root / path
    relative = path.absolute().relative_to(root).as_posix()
    if path.name != "manifest.json":
        raise ValueError("Expected completed manifest.json")
    data = resolve_path(root, relative).read_bytes()
    primary = loads_json(data.decode("utf-8"))
    validate_manifest(primary)
    manifests = {primary["stage"]: primary}
    provenance = [{"stage": primary["stage"], "run_id": primary["run_id"],
                   "path": relative, "sha256": sha256(data).hexdigest()}]
    issues = []
    current = primary
    preprocessing = None
    while True:
        stage = current["stage"]
        if stage == "hunyuan_ocr":
            try:
                preprocessing = checked_json(root, current["preprocessing_manifest_path"], current["preprocessing_manifest_sha256"])
                validate_manifest(preprocessing, preprocessing=True)
                if preprocessing["run_id"] != current["preprocessing_run_id"]:
                    raise ValueError("Preprocessing run mismatch")
                provenance.append({"stage": "preprocessing", "run_id": preprocessing["run_id"],
                                   "path": current["preprocessing_manifest_path"], "sha256": current["preprocessing_manifest_sha256"]})
            except (ValueError, OSError, KeyError, TypeError) as error:
                preprocessing = None
                issues.append(issue("UPSTREAM_MANIFEST_ERROR", str(error), "error"))
            break
        key, target = ("source_classification", "line_classification") if stage == "svtr" else ("source_ocr", "hunyuan_ocr")
        try:
            reference = current[key]
            reference_path = reference.get("snapshot_path") or reference["manifest_path"]
            upstream = checked_json(root, reference_path, reference["manifest_sha256"])
            validate_manifest(upstream)
            if upstream["stage"] != target or upstream["run_id"] != reference["run_id"]:
                raise ValueError("Upstream manifest stage/run mismatch")
            manifests[target] = upstream
            provenance.append({"stage": target, "run_id": upstream["run_id"],
                               "path": reference_path, "sha256": reference["manifest_sha256"]})
            current = upstream
        except (ValueError, OSError, KeyError, TypeError) as error:
            issues.append(issue("UPSTREAM_MANIFEST_ERROR", str(error), "error"))
            break
    # The earliest known page inventory prevents downstream omissions going unnoticed.
    origin = preprocessing or manifests.get("hunyuan_ocr") or current
    inventory = {entry["page_id"]: {"page_id": entry["page_id"], "page_index": entry["page_index"]}
                 for entry in origin["pages"]}
    entry_maps = {stage: {entry["page_id"]: entry for entry in manifest["pages"]}
                  for stage, manifest in manifests.items()}
    # Inventory disagreement is a data error; retain uniquely identified extra pages.
    for manifest in manifests.values():
        for entry in manifest["pages"]:
            if entry["page_id"] not in inventory:
                if entry["page_index"] in {e["page_index"] for e in inventory.values()}:
                    raise ValueError("Conflicting upstream page identities")
                inventory[entry["page_id"]] = {"page_id": entry["page_id"], "page_index": entry["page_index"]}
                issues.append(issue("EXTRA_SOURCE_PAGE", "Downstream page absent from upstream inventory", "error", page_id=entry["page_id"]))
            elif inventory[entry["page_id"]]["page_index"] != entry["page_index"]:
                raise ValueError("Upstream page index mismatch")
    pages = []
    for pid, expected in inventory.items():
        primary_entry = entry_maps[primary["stage"]].get(pid)
        original = None
        original_entry = entry_maps.get("hunyuan_ocr", {}).get(pid)
        if original_entry is not None:
            expected["line_count"] = original_entry["line_count"]
            try:
                original = _page(root, manifests["hunyuan_ocr"], original_entry)
                original_lines = _line_index(original["lines"])
                orders = [l.get("reading_order") for l in original_lines.values()]
                if (len(original_lines) != expected["line_count"]
                        or any(type(n) is not int for n in orders)
                        or sorted(orders) != list(range(1, len(orders) + 1))):
                    raise ValueError("Original OCR line inventory/order mismatch")
                expected["expected_lines"] = [
                    {"line_id": l["line_id"], "reading_order": l["reading_order"]} for l in original["lines"]
                ]
            except (ValueError, OSError, KeyError, TypeError) as error:
                original = None
                issues.append(issue("SOURCE_OCR_INPUT_ERROR", str(error), "error", page_id=pid))
        elif primary_entry is not None:
            expected["line_count"] = primary_entry["line_count"]
        if primary_entry is None:
            continue  # Assembly retains the expected page as a gap.
        try:
            record = _page(root, primary, primary_entry, enriched=primary_entry.get("ocr_path") is not None)
            if primary["stage"] == "svtr" and primary_entry.get("ocr_path") is not None:
                recognition = _page(root, primary, primary_entry)
                predictions = _line_index(recognition["lines"])
                recognition_ref = record["svtr"].get("recognition")
                if recognition_ref != {"path": primary_entry["sidecar_path"], "sha256": primary_entry["sidecar_sha256"]}:
                    raise ValueError("Enriched OCR recognition reference mismatch")
                for line in record["lines"]:
                    if not isinstance(line, dict) or not valid_id(line.get("line_id")):
                        continue  # Assembly records malformed lines as unresolved.
                    prediction = predictions.get(line.get("line_id"))
                    if prediction is None:
                        continue  # A foreign ID is quarantined against OCR inventory.
                    if any(prediction.get(k) != line.get(k) for k in (
                        "page_id", "bbox", "crop_path", "crop_sha256", "label"
                    )):
                        raise ValueError("Enriched OCR recognition geometry mismatch")
                    predicted = {k: v for k, v in prediction.items() if k not in (
                        "page_id", "line_id", "reading_order", "bbox", "crop_path", "crop_sha256", "label"
                    )}
                    if line.get("svtr") != predicted:
                        raise ValueError("Enriched OCR changed recognition prediction")
            if primary["stage"] == "svtr" and primary_entry.get("ocr_path") is None:
                class_entry = entry_maps.get("line_classification", {}).get(pid)
                if class_entry is None or original is None:
                    raise ValueError("Legacy SVTR requires classification and original OCR snapshots")
                classification = _page(root, manifests["line_classification"], class_entry)
                classified = _line_index(classification["lines"])
                predictions = _line_index(record["lines"])
                if set(classified) != set(predictions) or set(classified) != set(original_lines):
                    raise ValueError("Legacy OCR/classification/SVTR line inventory mismatch")
                combined = deepcopy(original)
                combined["lines"] = deepcopy(classification["lines"])
                _check_preserved(original, combined)
                for line in combined["lines"]:
                    pred = predictions[line["line_id"]]
                    if any(pred.get(k) != line.get(k) for k in (
                        "page_id", "reading_order", "bbox", "crop_path", "crop_sha256", "label"
                    )):
                        raise ValueError("Legacy recognition crop/order mismatch")
                    line["svtr"] = {k: deepcopy(v) for k, v in pred.items() if k not in (
                        "page_id", "line_id", "reading_order", "bbox", "crop_path", "crop_sha256", "label"
                    )}
                combined["svtr"] = {k: deepcopy(v) for k, v in record.items() if k != "lines"}
                record = combined
            elif primary["stage"] == "line_classification":
                if original is None:
                    raise ValueError("Classification requires its original OCR snapshot")
                combined = deepcopy(original)
                combined["lines"] = deepcopy(record["lines"])
                combined["source_ocr"] = deepcopy(record["source_ocr"])
                _check_preserved(original, combined)
                record = combined
            if original is not None:
                _check_preserved(original, record)
            record["construct_provenance"] = {
                "manifest_entry": deepcopy(primary_entry), "source_manifests": deepcopy(provenance),
            }
            pages.append(record)
            if len(record["lines"]) != primary_entry["line_count"]:
                issues.append(issue("PRIMARY_LINE_COUNT_MISMATCH", "Primary page count differs from manifest", "error", page_id=pid))
        except (ValueError, OSError, KeyError, TypeError) as error:
            issues.append(issue("CONSTRUCT_PAGE_INPUT_ERROR", str(error), "error", page_id=pid))
            pages.append({"page_id": pid, "page_index": expected["page_index"], "lines": [],
                          "construct_input_failed": True, "construct_provenance": {"manifest_entry": deepcopy(primary_entry)}})
    if not pages:
        # A completely missing downstream inventory still produces a diagnostic document.
        first = next(iter(inventory.values()))
        pages.append({"page_id": first["page_id"], "page_index": first["page_index"],
                      "lines": [], "construct_input_failed": True})
    return primary, data, relative, pages, list(inventory.values()), provenance, issues
