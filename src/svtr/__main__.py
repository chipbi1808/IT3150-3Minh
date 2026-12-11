"""Recognize one crop or text lines in a completed classification run on CPU."""

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from .model import DEFAULT_MODEL
from .pipeline import run_crop, run_svtr


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--crop", type=Path)
    source.add_argument("--classification-manifest", type=Path)
    parser.add_argument("--artifact-root", type=Path, default=Path("."))
    parser.add_argument("--model-dir", type=Path, default=DEFAULT_MODEL)
    parser.add_argument("--run-id")
    args = parser.parse_args(argv)
    run_id = args.run_id if args.run_id is not None else (
        "svtr-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:8]
    )
    try:
        function = run_crop if args.crop is not None else run_svtr
        report = function(args.crop if args.crop is not None else args.classification_manifest,
                          args.artifact_root, run_id, args.model_dir)
    except (ValueError, OSError, RuntimeError, ImportError) as error:
        print(json.dumps({"status": "failed", "error": str(error)}, ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2))
    return {"success": 0, "review_required": 2, "failed": 1}[report["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
