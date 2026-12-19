"""Export one Markdown file for every page of a corrected exam JSON."""

import argparse
import json
from pathlib import Path
import sys

from .renderer import export_document


def main(argv=None):
    parser = argparse.ArgumentParser(description="Assemble all exam pages into document.md")
    parser.add_argument("--input", type=Path, required=True, help="corrected.json")
    parser.add_argument("--output", type=Path, required=True, help="New document.md (no overwrite)")
    args = parser.parse_args(argv)
    try:
        report = export_document(args.input, args.output)
        print(json.dumps(report, ensure_ascii=False))
        return 2 if report["status"] == "review_required" else 0
    except (ValueError, OSError):
        print(json.dumps({"error": {"code": "DOCUMENT_EXPORT_FAILED",
                                     "message": "Check correction JSON and output path"}}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
