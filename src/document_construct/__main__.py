"""Construct offline from OCR/classification/SVTR, optionally merging MFR metadata."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from uuid import uuid4

from .pipeline import run_construct
from .resolver import DEFAULT_REVIEW_THRESHOLD


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-manifest", type=Path, required=True)
    parser.add_argument("--mfr-manifest", type=Path)
    parser.add_argument("--artifact-root", type=Path, default=Path("."))
    parser.add_argument("--run-id")
    parser.add_argument("--svtr-review-threshold", type=float, default=DEFAULT_REVIEW_THRESHOLD)
    args = parser.parse_args(argv)
    run_id = args.run_id if args.run_id is not None else (
        "construct-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:8]
    )
    try:
        report = run_construct(args.input_manifest, args.artifact_root, run_id,
                               svtr_review_threshold=args.svtr_review_threshold, mfr_manifest=args.mfr_manifest)
    except (ValueError, OSError) as error:
        print(json.dumps({"status": "failed", "export_completed": False, "error": str(error)}, ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2))
    return report["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
