#!/usr/bin/env python3
"""Compare a candidate restoration prompt using OCR artifacts already on disk."""

import argparse
import json
from pathlib import Path
import sys

from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.llm_correction.client import CorrectionError
from src.llm_correction.evaluation import run_evaluation


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--dry-run", action="store_true", help="Validate inputs and print the capped request plan")
    args = parser.parse_args(argv)
    root = Path.cwd().resolve()
    if not args.dry_run:
        load_dotenv(root / ".env", override=False, interpolate=False)
    try:
        result = run_evaluation(args.config, project_root=root, dry_run=args.dry_run)
        print(json.dumps({key: value for key, value in result.items()
                          if key not in {"trials", "sources"}}, ensure_ascii=False))
        return 0 if result["status"] in {"complete", "dry_run"} else 2
    except (CorrectionError, OSError, ValueError) as error:
        code = error.code if isinstance(error, CorrectionError) else type(error).__name__
        print(json.dumps({"error": {"code": code,
                                    "message": "Check the local configuration and a new output directory"}},
                         ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
