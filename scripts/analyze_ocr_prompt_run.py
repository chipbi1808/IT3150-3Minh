#!/usr/bin/env python3
"""Recompute saved prompt trial metrics offline, without making LLM calls."""

import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.llm_correction.evaluation import reanalyze_saved_run


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        result = reanalyze_saved_run(args.config, project_root=Path.cwd())
        print(json.dumps({key: value for key, value in result.items() if key != "trials"}, ensure_ascii=False))
        return 0 if result["status"] == "complete" else 2
    except (OSError, ValueError) as error:
        print(json.dumps({"error": {"code": type(error).__name__,
                                    "message": "Saved trials could not be verified"}}, ensure_ascii=False),
              file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
