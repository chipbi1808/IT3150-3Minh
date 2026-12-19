"""Local JSON-to-JSON spelling correction; credentials come from .env or the shell."""

import argparse
import json
from pathlib import Path
import sys

from dotenv import load_dotenv

from .client import DeepSeekClient
from .pipeline import run_correction


def main(argv=None):
    parser = argparse.ArgumentParser(description="Correct spelling in a multi-page OCR exam")
    parser.add_argument("--input", type=Path, required=True, help="Explicit exam manifest JSON")
    parser.add_argument("--output", type=Path, required=True, help="New corrected.json (no overwrite)")
    parser.add_argument("--model", help="DeepSeek model; defaults to DEEPSEEK_MODEL or deepseek-flash")
    parser.add_argument("--connect-timeout", type=float, default=10)
    parser.add_argument("--read-timeout", type=float, default=90)
    parser.add_argument("--max-tokens", type=int, default=4096)
    parser.add_argument("--max-batch-chars", type=int, default=12000)
    parser.add_argument("--max-batch-lines", type=int, default=20)
    args = parser.parse_args(argv)
    client = None
    try:
        load_dotenv(Path.cwd() / ".env", override=False, interpolate=False)
        client = DeepSeekClient(model=args.model, timeout=(args.connect_timeout, args.read_timeout),
                                max_tokens=args.max_tokens)
        document = run_correction(args.input, args.output, client=client,
                                  max_batch_chars=args.max_batch_chars, max_batch_lines=args.max_batch_lines)
        print(json.dumps({"document_id": document["document_id"], "status": document["status"],
                          "output": str(args.output)}, ensure_ascii=False))
        return 2 if document["warnings"] else 0
    except (ValueError, OSError):
        print(json.dumps({"error": {"code": "CORRECTION_FAILED",
                                     "message": "Check input JSON, configuration and output path"}}), file=sys.stderr)
        return 1
    finally:
        if client is not None:
            client.close()


if __name__ == "__main__":
    raise SystemExit(main())
