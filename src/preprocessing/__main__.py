"""CLI for the same local preprocessing service used by Python callers."""

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from src.contracts.io import read_json
from src.contracts.validators import validate_bundle


def _run_id(label: str) -> str:
    prefix = (
        re.sub(r"[^A-Za-z0-9._-]+", "-", label).strip("._-")[:40] or "preprocessing"
    )
    return (
        prefix
        + "-"
        + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        + "-"
        + uuid4().hex[:8]
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Normalize page images into a new immutable OCR preprocessing run"
    )
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--input-bundle", type=Path)
    inputs.add_argument(
        "--input-dir",
        type=Path,
        help="Scan PNG/JPEG/TIFF files in natural filename order; no input JSON needed",
    )
    parser.add_argument("--artifact-root", type=Path, default=Path("."))
    parser.add_argument(
        "--config",
        type=Path,
        default=Path(__file__).resolve().parents[2]
        / "examples/preprocessing_config.json",
    )
    parser.add_argument(
        "--run-id", help="Default: input name + UTC timestamp + unique suffix"
    )
    parser.add_argument(
        "--orientation-hints",
        type=Path,
        help="JSON page_id → {rotation_ccw, actor, reason}; after EXIF",
    )
    parser.add_argument(
        "--source-images",
        type=Path,
        help="JSON page_id → current original/edited image_id",
    )
    args = parser.parse_args(argv)
    try:
        from .metadata import process_bundle

        config = read_json(args.config)
        inventory = None
        if args.input_dir is not None:
            from .discovery import scan_directory

            if args.source_images is not None:
                raise ValueError(
                    "--source-images is only supported with --input-bundle"
                )
            run_id = (
                args.run_id if args.run_id is not None else _run_id(args.input_dir.name)
            )
            scanned = scan_directory(args.input_dir, args.artifact_root, config, run_id)
            bundle, inventory = scanned.bundle, scanned.inventory
        else:
            bundle = read_json(args.input_bundle)
            validate_bundle(bundle)
            run_id = (
                args.run_id
                if args.run_id is not None
                else _run_id(bundle["submission_id"])
            )
        report = process_bundle(
            bundle,
            args.artifact_root,
            config,
            run_id,
            orientation_hints=read_json(args.orientation_hints)
            if args.orientation_hints
            else None,
            source_image_ids=read_json(args.source_images)
            if args.source_images
            else None,
            input_inventory=inventory,
        )
    except (ValueError, OSError, ImportError) as error:
        print(
            json.dumps({"status": "failed", "error": str(error)}, ensure_ascii=False),
            file=sys.stderr,
        )
        return 1
    print(json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2))
    return {"success": 0, "review_required": 2, "failed": 1}[report["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
