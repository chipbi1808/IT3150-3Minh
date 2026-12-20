"""Local JSON-to-JSON spelling correction; credentials come from .env or the shell."""

import argparse
import json
from pathlib import Path
import sys

from dotenv import load_dotenv

from .client import CorrectionError, DeepSeekClient
from .pipeline import run_correction
from .full_document import run_full_correction


def main(argv=None):
    parser = argparse.ArgumentParser(description="Restore a multi-page OCR exam using both full OCR sources")
    parser.add_argument("--input", type=Path, required=True, help="Explicit exam manifest JSON")
    parser.add_argument("--output", type=Path, required=True, help="New corrected.json (no overwrite)")
    parser.add_argument("--mode", choices=("full-document", "spans"), default="full-document",
                        help="Default: full-document; spans selects legacy word correction")
    parser.add_argument("--model", help="DeepSeek model; defaults to DEEPSEEK_MODEL or deepseek-flash")
    parser.add_argument("--connect-timeout", type=float, default=10)
    parser.add_argument("--read-timeout", type=float)
    parser.add_argument("--max-tokens", type=int)
    parser.add_argument("--max-input-chars", type=int, default=120000, help="Full-document input limit")
    parser.add_argument("--max-batch-chars", type=int, help="spans mode only; default 12000")
    parser.add_argument("--max-batch-lines", type=int, help="spans mode only; default 20")
    args = parser.parse_args(argv)
    client = None
    try:
        load_dotenv(Path.cwd() / ".env", override=False, interpolate=False)
        whole = args.mode == "full-document"
        if whole and (args.max_batch_chars is not None or args.max_batch_lines is not None):
            raise ValueError("Batch options require --mode spans")
        client = DeepSeekClient(model=args.model,
            timeout=(args.connect_timeout, args.read_timeout if args.read_timeout is not None else (180 if whole else 90)),
            max_tokens=args.max_tokens if args.max_tokens is not None else (8192 if whole else 4096))
        if whole:
            document = run_full_correction(args.input, args.output, client=client, max_input_chars=args.max_input_chars)
        else:
            document = run_correction(args.input, args.output, client=client,
                max_batch_chars=args.max_batch_chars if args.max_batch_chars is not None else 12000,
                max_batch_lines=args.max_batch_lines if args.max_batch_lines is not None else 20)
        print(json.dumps({"document_id": document["document_id"], "status": document["status"],
                          "output": str(args.output)}, ensure_ascii=False))
        return 2 if document["status"] == "review_required" else 0
    except CorrectionError as error:
        print(json.dumps({"error": {"code": error.code, "message": "Provider failed; no automatic retry"}}), file=sys.stderr)
        return 1
    except (ValueError, OSError):
        print(json.dumps({"error": {"code": "CORRECTION_FAILED",
                                     "message": "Check input JSON, configuration and output path"}}), file=sys.stderr)
        return 1
    finally:
        if client is not None:
            client.close()


if __name__ == "__main__":
    raise SystemExit(main())
