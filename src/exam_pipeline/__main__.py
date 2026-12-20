"""One local command for ordered Colab OCR, correction and Markdown export."""

import argparse
import json
import os
from pathlib import Path
import sys

from dotenv import load_dotenv

from .pipeline import run_exam
from .state import CorrectionRetryRequired
from src.llm_correction.client import CorrectionError


def main(argv=None):
    parser = argparse.ArgumentParser(description="Send ordered local exam images to Colab and export document.md")
    parser.add_argument("--images", nargs="+", type=Path, required=True, help="PNG/JPEG paths in page order")
    parser.add_argument("--document-id", required=True)
    parser.add_argument("--output-dir", type=Path, required=True, help="New run directory")
    parser.add_argument("--ocr-url", help="OCR endpoint; defaults to HUNYUAN_OCR_API_URL")
    parser.add_argument("--ocr-timeout", type=float, default=600, help="OCR read timeout in seconds")
    parser.add_argument("--wait-timeout", type=float, default=600, help="Bounded OCR readiness wait in seconds")
    parser.add_argument("--model", help="Correction model; defaults to DEEPSEEK_MODEL")
    parser.add_argument("--correction-mode", choices=("full-document", "spans"),
                        help="New runs default to full-document; resume keeps the saved mode")
    parser.add_argument("--resume", action="store_true", help="Validate and continue an existing run")
    parser.add_argument("--retry-failed", action="store_true", help="Explicitly retry failed/unknown OCR on resume")
    parser.add_argument("--retry-correction", action="store_true", help="Explicitly repeat an interrupted correction attempt")
    args = parser.parse_args(argv)
    try:
        load_dotenv(Path.cwd() / ".env", override=False, interpolate=False)
        report = run_exam(args.images, document_id=args.document_id, output_dir=args.output_dir,
            ocr_url=args.ocr_url or os.environ.get("HUNYUAN_OCR_API_URL", ""),
            api_key=os.environ.get("HUNYUAN_OCR_API_TOKEN", ""), model=args.model,
            read_timeout=args.ocr_timeout, wait_timeout=args.wait_timeout,
            resume=args.resume, retry_failed=args.retry_failed, retry_correction=args.retry_correction,
            correction_mode=args.correction_mode)
        print(json.dumps(report, ensure_ascii=False))
        return report["exit_code"]
    except CorrectionRetryRequired:
        print(json.dumps({"error": {"code": "CORRECTION_RETRY_REQUIRED",
            "message": "An earlier correction was interrupted. Use --resume --retry-correction to call it again."},
            "output_dir": str(args.output_dir)}, ensure_ascii=False), file=sys.stderr)
        return 1
    except (ValueError, OSError, RuntimeError, CorrectionError):
        print(json.dumps({"error": {"code": "EXAM_PIPELINE_FAILED",
            "message": "Check configuration, inputs and saved run progress"},
            "output_dir": str(args.output_dir)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
