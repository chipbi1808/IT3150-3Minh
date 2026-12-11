"""Immutable run artifacts and the adapter to existing OCR bundle version 2."""

import logging
import platform
import re
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

import numpy as np
from PIL import __version__ as pillow_version

from src.contracts.io import ensure_json_value, read_json, resolve_path
from src.contracts.validators import STAGES, validate_bundle, validate_structure

from . import __version__
from .contract import fingerprint, validate_config, validate_manifest
from .core import normalize_image, operation, validate_hint
from .geometry import IDENTITY, invert, multiply
from .io import InputError, load_source, output_path, save_png, write_json_exclusive

LOGGER = logging.getLogger(__name__)


@dataclass
class PageRequest:
    artifact_root: Path
    run_directory: Path
    run_id: str
    page: dict
    source: dict
    upstream: list[dict]
    orientation_hint: dict | None = None


@dataclass
class ProcessedPage:
    sidecar: dict
    sources: list[dict]
    sidecar_path: Path


def _identity(run_id: str, page_id: str, role: str) -> str:
    return str(uuid5(NAMESPACE_URL, fingerprint([run_id, page_id, role])))


def _segment(page_id: str) -> str:
    reserved = {
        "bundle.json",
        "manifest.json",
        "input_bundle.json",
        "started.json",
        "failure.json",
        "scan.json",
    }
    if (
        re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}", page_id)
        and page_id not in reserved
        and not page_id.startswith("page-failure-")
    ):
        return page_id
    return "page-" + sha256(page_id.encode("utf-8")).hexdigest()


def _issue(page_id: str, code: str, message: str) -> dict:
    return {
        "code": code,
        "stage": "preprocessing",
        "severity": "error",
        "message": message,
        "refs": [{"type": "page", "id": page_id}],
    }


def _chain(source: dict, images: dict) -> list[dict]:
    """Return ancestors in original→parent order; cycles/foreign pages are invalid."""
    chain = []
    seen = {source["image_id"]}
    current = source
    while current["role"] != "original":
        parent = images.get(current.get("source_image_id"))
        if (
            parent is None
            or parent["image_id"] in seen
            or parent["page_id"] != source["page_id"]
        ):
            raise ValueError("Invalid or cyclic source image chain")
        if parent["role"] not in ("original", "edited"):
            raise ValueError("Source chain must contain only original/edited images")
        seen.add(parent["image_id"])
        chain.append(parent)
        current = parent
    return list(reversed(chain))


def process_page(request: PageRequest, config: dict) -> ProcessedPage:
    """Process one page inside a newly reserved run; preserve expected page failures."""
    validate_config(config)
    root = Path(request.artifact_root).resolve(strict=True)
    expected = output_path(root, f"outputs/preprocessing/{request.run_id}")
    validate_structure("page", request.page)
    if (
        request.run_directory != expected
        or not (expected / "started.json").is_file()
        or read_json(expected / "started.json").get("run_id") != request.run_id
        or request.source["page_id"] != request.page["page_id"]
    ):
        raise ValueError(
            "Page API requires its reserved run directory and matching page source"
        )
    directory = expected / _segment(request.page["page_id"])
    sources = deepcopy(request.upstream + [request.source])
    source = sources[-1]
    sidecar = {
        "artifact_format_version": 1,
        "module_version": __version__,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "run_id": request.run_id,
        "page_id": request.page["page_id"],
        "status": "failed",
        "source": source,
        "declared_source": deepcopy(request.source),
        "upstream": sources[:-1],
        "output": None,
        "observed_source_sha256": None,
        "config": deepcopy(config),
        "config_sha256": fingerprint(config),
        "runtime": {
            "python": platform.python_version(),
            "pillow": pillow_version,
            "numpy": np.__version__,
        },
        "operations": [],
        "issues": [],
        "source_to_normalized": None,
        "normalized_to_source": None,
        "original_to_normalized": None,
    }
    active = source
    try:
        directory.mkdir()
        if source["status"] == "failed":
            previous = next(
                (
                    issue
                    for issue in request.page["issues"]
                    if issue["stage"] == "preprocessing"
                    and issue["severity"] == "error"
                ),
                None,
            )
            if previous is not None:
                raise InputError(previous["code"], previous["message"])
        image, digest = load_source(root, source, config)
        sidecar["observed_source_sha256"] = digest
        source["sha256"] = digest
        for parent in sources[:-1]:
            active = parent
            _, digest = load_source(root, parent, config)
            parent["sha256"] = digest
        active = source
        result = normalize_image(image, config, request.orientation_hint)
        sidecar["operations"] = [
            operation(
                "decode",
                "applied",
                "Bounded byte snapshot verified",
                parameters={
                    "raw_mode": image.mode,
                    "raw_size": list(image.size),
                    "decoder": image.info.get("preprocessing_decoder", {}),
                },
            )
        ] + result.operations
        issues = result.issues[:]
        upstream = [row[:] for row in IDENTITY]
        for item in sources[1:]:
            if item.get("transform") is None:
                upstream = None
                issues.append(
                    (
                        "UPSTREAM_TRANSFORM_UNAVAILABLE",
                        "Mapping from edited image to original is unavailable",
                    )
                )
                break
            upstream = multiply(item["transform"], upstream)
        # Recheck declared sources immediately before publishing derived artifacts.
        # This detects ordinary concurrent edits; callers still own filesystem locking.
        for item in sources:
            active = item
            load_source(root, item, config)
        active = source
        digest = save_png(directory / "normalized.png", result.image)
        output = {
            "image_id": _identity(request.run_id, source["page_id"], "normalized"),
            "revision_id": _identity(
                request.run_id, source["page_id"], "normalized-revision"
            ),
            "page_id": source["page_id"],
            "role": "normalized",
            "status": "ready",
            "source_image_id": source["image_id"],
            "path": (directory / "normalized.png").relative_to(root).as_posix(),
            "size": {"width": result.image.width, "height": result.image.height},
            "sha256": digest,
            "transform": result.transform,
        }
        sidecar.update(
            output=output,
            status="review_required" if issues else "success",
            source_to_normalized=result.transform,
            normalized_to_source=invert(result.transform),
            original_to_normalized=multiply(result.transform, upstream)
            if upstream is not None
            else None,
            issues=[
                _issue(source["page_id"], code, message) for code, message in issues
            ],
        )
    except (InputError, OSError) as error:
        code = error.code if isinstance(error, InputError) else "PAGE_IO_FAILED"
        sidecar["issues"] = [_issue(source["page_id"], code, str(error))]
        sidecar["operations"].append(
            operation("processing", "failed", str(error), parameters={"code": code})
        )
        if isinstance(error, InputError):
            if active["image_id"] == source["image_id"]:
                sidecar["observed_source_sha256"] = (
                    error.observed_sha256 or sidecar["observed_source_sha256"]
                )
            # A new observation revision retains the declared record in sidecar/history.
            active["status"] = "failed"
            active.pop("size", None)
            active["revision_id"] = _identity(
                request.run_id, active["image_id"], "failed-observation"
            )
        LOGGER.warning("Preprocessing page outcome: %s", code)
    validate_manifest(sidecar)
    sidecar_path = directory / "preprocessing.json"
    try:
        write_json_exclusive(sidecar_path, sidecar)
    except OSError as error:
        sidecar.update(
            status="failed",
            output=None,
            source_to_normalized=None,
            normalized_to_source=None,
            original_to_normalized=None,
        )
        sidecar["issues"].append(
            _issue(source["page_id"], "PAGE_REPORT_WRITE_FAILED", str(error))
        )
        sidecar["operations"].append(operation("persistence", "failed", str(error)))
        validate_manifest(sidecar)
        sidecar_path = expected / (
            "page-failure-" + _segment(source["page_id"]) + ".json"
        )
        write_json_exclusive(sidecar_path, sidecar)
        LOGGER.warning("Preprocessing page outcome: PAGE_REPORT_WRITE_FAILED")
    return ProcessedPage(sidecar, sources, sidecar_path)


def process_bundle(
    bundle: dict,
    artifact_root: Path,
    config: dict,
    run_id: str,
    *,
    source_image_ids: dict | None = None,
    orientation_hints: dict | None = None,
    input_inventory: dict | None = None,
) -> dict:
    """Create a new run; an existing run ID is always refused, including partial runs."""
    validate_bundle(bundle)
    validate_config(config)
    bundle = deepcopy(bundle)
    config = deepcopy(config)
    if input_inventory is not None:
        if not isinstance(input_inventory, dict):
            raise ValueError("Input inventory must be a JSON object")
        ensure_json_value(input_inventory)
        input_inventory = deepcopy(input_inventory)
    if bundle.get("migration") is not None:
        raise ValueError(
            "Migrated OCR artifacts require review; provide a current upload bundle"
        )
    if not isinstance(run_id, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", run_id
    ):
        raise ValueError("Invalid run ID")
    root = Path(artifact_root).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("Artifact root must be a directory")
    pages = sorted(deepcopy(bundle["pages"]), key=lambda p: p["page_index"])
    page_ids = {p["page_id"] for p in pages}
    selected = deepcopy(source_image_ids) if source_image_ids is not None else {}
    hints = deepcopy(orientation_hints) if orientation_hints is not None else {}
    if (
        not isinstance(selected, dict)
        or not isinstance(hints, dict)
        or not set(selected) <= page_ids
        or not set(hints) <= page_ids
    ):
        raise ValueError("Source selections and hints must reference known page IDs")
    if any(not isinstance(image_id, str) for image_id in selected.values()):
        raise ValueError("Selected image IDs must be strings")
    if len({_segment(p["page_id"]) for p in pages}) != len(pages):
        raise ValueError("Page IDs collide in the output namespace")
    for hint in hints.values():
        validate_hint(hint)
    images = {image["image_id"]: image for image in bundle["images"]}
    requests = []
    run = output_path(root, f"outputs/preprocessing/{run_id}")
    for image in images.values():
        source_path = resolve_path(root, image["path"])
        if source_path == run or source_path.is_relative_to(run):
            raise ValueError("Output run would overlap a source artifact")
    for page in pages:
        candidates = [
            image
            for image in images.values()
            if image["page_id"] == page["page_id"]
            and image["role"] in ("original", "edited")
        ]
        if page["page_id"] in selected:
            source = images.get(selected[page["page_id"]])
            if source is None or source not in candidates:
                raise ValueError(
                    "Selected source must be an original/edited image of this page"
                )
        elif len(candidates) == 1:
            source = candidates[0]
        else:
            raise ValueError(
                "Edited images require explicit source_image_ids selection"
            )
        requests.append(
            PageRequest(
                root,
                run,
                run_id,
                page,
                source,
                _chain(source, images),
                hints.get(page["page_id"]),
            )
        )
    run.parent.mkdir(parents=True, exist_ok=True)
    run.mkdir()  # Atomic reservation. Never reuse an existing directory, even after failure.
    try:
        write_json_exclusive(
            run / "started.json",
            {
                "run_id": run_id,
                "module_version": __version__,
                "created_at": datetime.now(timezone.utc).isoformat(),
            },
        )
        write_json_exclusive(run / "input_bundle.json", bundle)
        inventory_hash = (
            write_json_exclusive(run / "scan.json", input_inventory)
            if input_inventory is not None
            else None
        )
        result = deepcopy(bundle)
        result.update(
            run_id=run_id,
            stage="preprocessing",
            pages=pages,
            images=[],
            stage_outcomes=[],
            preprocessing_records=[],
        )
        for field in (
            "formula_regions",
            "formula_predictions",
            "masks",
            "text_lines",
            "text_segments",
            "layouts",
            "revisions",
            "text_regions",
            "region_orders",
        ):
            result[field] = []
        entries = []
        for request in requests:
            processed = process_page(request, config)
            sidecar = processed.sidecar
            result["preprocessing_records"].append(deepcopy(sidecar))
            result["images"].extend(processed.sources)
            if sidecar["output"] is not None:
                result["images"].append(sidecar["output"])
            page = request.page
            page.update(
                status={
                    "success": "ok",
                    "review_required": "review_required",
                    "failed": "failed",
                }[sidecar["status"]],
                issues=sidecar["issues"],
            )
            for stage in STAGES:
                outcome = {
                    "page_id": page["page_id"],
                    "stage": stage,
                    "status": "not_run",
                    "issues": [],
                }
                if stage == "preprocessing":
                    outcome.update(
                        status=sidecar["status"],
                        config_sha256=fingerprint(config),
                        issues=sidecar["issues"],
                    )
                    if sidecar["status"] == "success":
                        outcome["result_count"] = 1
                result["stage_outcomes"].append(outcome)
            path = processed.sidecar_path
            entries.append(
                {
                    "page_id": page["page_id"],
                    "page_index": page["page_index"],
                    "status": sidecar["status"],
                    "sidecar_path": path.relative_to(root).as_posix(),
                    "sidecar_sha256": sha256(path.read_bytes()).hexdigest(),
                    "observed_source_sha256": sidecar["observed_source_sha256"],
                }
            )
        result["input_snapshot_sha256"] = fingerprint(
            {
                "version": 1,
                "exam_id": bundle["exam_id"],
                "submission_id": bundle["submission_id"],
                "config": config,
                "orientation_hints": hints,
                "pages": [[p["page_id"], p["page_index"]] for p in pages],
                "sources": [
                    image
                    for image in result["images"]
                    if image["role"] in ("original", "edited")
                ],
                "observed_sources": [
                    {k: e[k] for k in ("page_id", "observed_source_sha256")}
                    for e in entries
                ],
            }
        )
        validate_bundle(result)
        bundle_hash = write_json_exclusive(run / "bundle.json", result)
        status = (
            "failed"
            if any(e["status"] == "failed" for e in entries)
            else (
                "review_required"
                if any(e["status"] == "review_required" for e in entries)
                else "success"
            )
        )
        report = {
            "artifact_format_version": 1,
            "module_version": __version__,
            "run_id": run_id,
            "status": status,
            "bundle_path": (run / "bundle.json").relative_to(root).as_posix(),
            "bundle_sha256": bundle_hash,
            "config_sha256": fingerprint(config),
            "input_snapshot_sha256": result["input_snapshot_sha256"],
            "pages": entries,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        if inventory_hash is not None:
            report.update(
                scan_path=(run / "scan.json").relative_to(root).as_posix(),
                scan_sha256=inventory_hash,
            )
        # The final manifest is the completion marker. Never consume started-only runs.
        write_json_exclusive(run / "manifest.json", report)
        return report
    except (OSError, ValueError) as error:
        try:
            write_json_exclusive(
                run / "failure.json",
                {"status": "failed", "run_id": run_id, "error": str(error)},
            )
        except OSError:
            LOGGER.error("Could not persist run failure report")
        raise
