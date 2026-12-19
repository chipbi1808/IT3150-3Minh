"""Run delimiter-based classification offline on a completed HunyuanOCR run."""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from .pipeline import run_classification


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ocr-manifest", type=Path, required=True)
    parser.add_argument("--artifact-root", type=Path, default=Path("."))
    parser.add_argument("--run-id")
    args = parser.parse_args(argv)
    run_id = (
        args.run_id
        if args.run_id is not None
        else "classification-"
        + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        + "-"
        + uuid4().hex[:8]
    )
    try:
        report = run_classification(args.ocr_manifest, args.artifact_root, run_id)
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
