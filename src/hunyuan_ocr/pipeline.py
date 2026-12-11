"""HunyuanOCR stage consuming an immutable, completed preprocessing run."""

import re
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic

from src.contracts.io import output_path, write_json_exclusive

from . import __version__
from .adapter import adapt_lines, parse_response
from .artifacts import (
    aggregate_status,
    load_page,
    load_preprocessing,
    render_lines,
    save_bytes,
)
from .client import OCRClient
from .errors import OCRError
from .images import add_source_geometry


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def run_preprocessed(
    manifest_path: Path, artifact_root: Path, client: OCRClient, run_id: str
) -> dict:
    """Keep page failures isolated, and publish completion only after all sidecars."""
    if not isinstance(run_id, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", run_id
    ):
        raise ValueError("Invalid run ID")
    root = Path(artifact_root).resolve(strict=True)
    manifest, bundle, manifest_bytes = load_preprocessing(root, Path(manifest_path))
    run = output_path(root, f"outputs/hunyuan_ocr/{run_id}")
    run.parent.mkdir(parents=True, exist_ok=True)
    run.mkdir()
    try:
        write_json_exclusive(
            run / "started.json", {"run_id": run_id, "created_at": _now()}
        )
        input_hash = save_bytes(run / "preprocessing_manifest.json", manifest_bytes)
        entries = []
        for entry in manifest["pages"]:
            # Generated path never contains the externally supplied page ID.
            directory = run / f"page_{entry['page_index']:04d}"
            directory.mkdir()
            result = _process_page(root, directory, entry, bundle, client, run_id)
            path = directory / "ocr.json"
            digest = write_json_exclusive(path, result)
            entries.append(
                {
                    "page_id": entry["page_id"],
                    "page_index": entry["page_index"],
                    "status": result["status"],
                    "content_status": result["content_status"],
                    "line_count": len(result["lines"]),
                    "sidecar_path": path.relative_to(root).as_posix(),
                    "sidecar_sha256": digest,
                }
            )
        report = {
            "artifact_format_version": 1,
            "module_version": __version__,
            "run_id": run_id,
            "stage": "hunyuan_ocr",
            "created_at": _now(),
            "status": aggregate_status([e["status"] for e in entries]),
            "transport": client.describe(),
            "preprocessing_run_id": bundle["run_id"],
            "preprocessing_manifest_path": (run / "preprocessing_manifest.json")
            .relative_to(root)
            .as_posix(),
            "preprocessing_manifest_sha256": input_hash,
            "preprocessing_bundle_path": manifest["bundle_path"],
            "preprocessing_bundle_sha256": manifest["bundle_sha256"],
            "pages": entries,
        }
        write_json_exclusive(run / "manifest.json", report)
        return report
    except (OSError, ValueError) as error:
        write_json_exclusive(
            run / "failure.json", {"status": "failed", "error": str(error)}
        )
        raise


def _process_page(root, directory, entry, bundle, client, run_id):
    result = {
        "artifact_format_version": 1,
        "module_version": __version__,
        "run_id": run_id,
        "page_id": entry["page_id"],
        "page_index": entry["page_index"],
        "created_at": _now(),
        "status": "failed",
        "content_status": "not_run",
        "transport": client.describe(),
        "preprocessing": {
            "sidecar_path": entry["sidecar_path"],
            "sidecar_sha256": entry["sidecar_sha256"],
            "status": entry["status"],
        },
        "coordinate_system": {
            "frame": "preprocessed_image",
            "format": "xyxy",
            "units": "pixel_edges",
            "normalized_scale": 1000,
            "rounding": "floor_min_ceil_max",
        },
        "input_image": None,
        "original_to_normalized": None,
        "normalized_to_source": None,
        "raw_response": None,
        "raw_output": None,
        "overlay": None,
        "lines": [],
        "issues": [],
    }
    attempt = {"status": "not_sent", "elapsed_seconds": None, "http_status": None}
    started = None
    try:
        sidecar, data, image = load_page(root, entry, bundle)
        result["preprocessing"]["issues"] = sidecar["issues"]
        if data is None:
            raise OCRError(
                "PREPROCESSING_FAILED", "No usable normalized image from preprocessing"
            )
        result.update(
            input_image=sidecar["output"],
            original_to_normalized=sidecar["original_to_normalized"],
            normalized_to_source=sidecar["normalized_to_source"],
        )
        write_json_exclusive(
            directory / "request.json",
            {
                "created_at": _now(),
                "page_id": entry["page_id"],
                "transport": client.describe(),
                "input_image": sidecar["output"],
                "preprocessing_sidecar_sha256": entry["sidecar_sha256"],
            },
        )
        started = monotonic()
        response = client.recognize(data)
        attempt.update(
            status="received",
            http_status=response.status_code,
            elapsed_seconds=response.elapsed_seconds,
        )
        raw_path = directory / "raw_response.bin"
        result["raw_response"] = {
            "path": raw_path.relative_to(root).as_posix(),
            "sha256": save_bytes(raw_path, response.body),
            "http_status": response.status_code,
        }
        if not 200 <= response.status_code < 300:
            raise OCRError(
                "API_HTTP_ERROR", f"HunyuanOCR returned HTTP {response.status_code}"
            )
        payload = parse_response(response.body)
        result["raw_output"] = payload["raw_output"]
        for key in ("fixed_output", "generation", "repair_events", "parser_mode"):
            if key in payload:
                result[key] = payload[key]
        lines = adapt_lines(payload, image.size, entry["page_id"])
        add_source_geometry(lines, sidecar["normalized_to_source"])
        result["overlay"] = render_lines(root, directory, image, lines)
        result["lines"] = lines
        result["content_status"] = "detected" if lines else "no_content"
        review = entry["status"] == "review_required" or any(
            line["warnings"] for line in lines
        )
        result["status"] = (
            "review_required" if review else ("success" if lines else "no_content")
        )
    except (ValueError, OSError) as error:
        code = error.code if isinstance(error, OCRError) else "PAGE_INPUT_OR_IO_ERROR"
        result["issues"].append({"code": code, "message": str(error)})
        result["status"] = "failed"
        result["content_status"] = "failed"
        if started is not None and attempt["status"] != "received":
            attempt.update(status="failed", elapsed_seconds=monotonic() - started)
    write_json_exclusive(directory / "response.json", attempt)
    return result
