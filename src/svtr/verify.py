"""Recheck exported tensor fixtures on the selected device, without PaddleOCR."""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

from src.contracts.io import write_json_exclusive

from .model import DEFAULT_MODEL, SVTRRecognizer, decode_probabilities
from .pipeline import now


def verify_model(model_dir=DEFAULT_MODEL, *, device="cpu"):
    recognizer = SVTRRecognizer(model_dir, device=device)
    return verify_recognizer(recognizer)


def verify_recognizer(recognizer):
    """Same retained parity checks, also usable in the persistent worker."""
    root = recognizer.directory
    manifest = recognizer.manifest
    validation = manifest["validation"]
    if (validation["inputs"] != "validation_inputs.npz"
            or validation["dynamic_outputs"] != "dynamic_outputs.npz"):
        raise ValueError("Unexpected validation fixture references")
    cases = []
    with (np.load(root / "validation_inputs.npz", allow_pickle=False) as inputs,
          np.load(root / "dynamic_outputs.npz", allow_pickle=False) as references):
        if (not inputs.files or len(inputs.files) != len(set(inputs.files))
                or len(references.files) != len(set(references.files))
                or set(inputs.files) != set(references.files)
                or set(inputs.files) != set(validation["cases"])):
            raise ValueError("Missing/duplicate validation cases")
        for key in inputs.files:
            actual = recognizer.forward(inputs[key])
            expected = references[key]
            expected_text = [item[0] for item in decode_probabilities(expected, recognizer.vocabulary)]
            actual_text = [item[0] for item in decode_probabilities(actual, recognizer.vocabulary)]
            numeric = expected.shape == actual.shape and bool(np.allclose(actual, expected, rtol=1e-4, atol=1e-5))
            decoded = actual_text == expected_text
            cases.append({
                "case": key, "input_shape": list(inputs[key].shape),
                "numeric_match": numeric, "decoded_equal": decoded,
                "max_abs": float(np.abs(actual - expected).max()) if expected.shape == actual.shape else None,
                "status": "passed" if numeric and decoded else "failed",
            })
    if any(name == "ppocr" or name.startswith("ppocr.") for name in sys.modules):
        raise RuntimeError("PaddleOCR unexpectedly imported by inference runtime")
    return {
        "created_at": now(), "status": "passed" if all(c["status"] == "passed" for c in cases) else "failed",
        "model": recognizer.describe(), "rtol": 1e-4, "atol": 1e-5,
        "ppocr_imported": False, "cases": cases,
        "limitation": "Synthetic tensor parity only; does not measure crop preprocessing or OCR accuracy.",
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, default=DEFAULT_MODEL)
    parser.add_argument("--report", type=Path)
    parser.add_argument("--device", default="cpu", help="cpu, gpu or gpu:<index>")
    args = parser.parse_args(argv)
    try:
        report = verify_model(args.model_dir, device=args.device)
        path = args.report if args.report is not None else args.model_dir / "verification_local.json"
        write_json_exclusive(path, report)
    except (OSError, ValueError, RuntimeError, ImportError, KeyError) as error:
        print(json.dumps({"status": "failed", "error": str(error)}), file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
