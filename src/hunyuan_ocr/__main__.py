"""Run remote OCR or offline replay, optionally invoking unchanged preprocessing."""

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from src.contracts.io import read_json

from .client import HunyuanOCRClient, MockHunyuanOCRClient
from .config import APIConfig
from .pipeline import run_preprocessed
from .recording import RecordedHunyuanOCRClient


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="HunyuanOCR remote API / offline fixture replay"
    )
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--preprocessing-manifest", type=Path)
    inputs.add_argument("--input-dir", type=Path)
    parser.add_argument("--artifact-root", type=Path, default=Path("."))
    parser.add_argument("--run-id")
    parser.add_argument("--env-file", type=Path, default=Path(".env"))
    mock = parser.add_mutually_exclusive_group()
    mock.add_argument(
        "--mock-response",
        type=Path,
        help="Offline replay only; does not recognize input pixels",
    )
    mock.add_argument(
        "--mock-recording",
        type=Path,
        help="Offline replay of exact online responses, matched by normalized image SHA-256",
    )
    parser.add_argument(
        "--preprocessing-config",
        type=Path,
        default=Path(__file__).resolve().parents[2]
        / "examples/preprocessing_config.json",
    )
    parser.add_argument("--orientation-hints", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.mock_recording:
            client = RecordedHunyuanOCRClient(args.mock_recording)
        elif args.mock_response:
            client = MockHunyuanOCRClient(args.mock_response)
        else:
            client = HunyuanOCRClient(APIConfig.from_env(args.env_file))
        run_id = (
            args.run_id
            if args.run_id is not None
            else "ocr-"
            + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            + "-"
            + uuid4().hex[:8]
        )
        # Validate before invoking preprocessing, which creates its own immutable run.
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", run_id):
            raise ValueError("Invalid run ID")
        if args.input_dir:
            from src.preprocessing.discovery import scan_directory
            from src.preprocessing.metadata import process_bundle

            config = read_json(args.preprocessing_config)
            scanned = scan_directory(args.input_dir, args.artifact_root, config, run_id)
            process_bundle(
                scanned.bundle,
                args.artifact_root,
                config,
                run_id,
                orientation_hints=read_json(args.orientation_hints)
                if args.orientation_hints
                else None,
                input_inventory=scanned.inventory,
            )
            manifest = Path(f"outputs/preprocessing/{run_id}/manifest.json")
        else:
            if args.orientation_hints is not None:
                raise ValueError(
                    "--orientation-hints is only supported with --input-dir"
                )
            manifest = args.preprocessing_manifest
        report = run_preprocessed(manifest, args.artifact_root, client, run_id)
    except (ValueError, OSError) as error:
        print(
            json.dumps({"status": "failed", "error": str(error)}, ensure_ascii=False),
            file=sys.stderr,
        )
        return 1
    print(json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2))
    return {"success": 0, "review_required": 2, "failed": 1}[report["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
