"""JSON-only recognition checks, shared by producer and offline consumers."""

from math import isfinite

IDENTITY = ("page_id", "line_id", "reading_order", "bbox", "crop_path", "crop_sha256", "label")
PREDICTION = ("text", "confidence", "status", "issues", "elapsed_seconds", "preprocessing", "model_input")
COUNTERS = ("recognized", "empty", "uncertain", "skipped", "failed")
STATUS_COUNTS = {"ok": "recognized", "empty_prediction": "empty", "uncertain": "uncertain",
                 "skipped": "skipped", "failed": "failed"}


def validate_prediction(record):
    if not isinstance(record, dict) or not set(IDENTITY + PREDICTION) <= set(record):
        raise ValueError("Incomplete MFR prediction")
    status = record["status"]
    if not isinstance(status, str) or status not in STATUS_COUNTS or record["confidence"] is not None:
        raise ValueError("Invalid MFR status/confidence")
    elapsed = record["elapsed_seconds"]
    if type(elapsed) not in (int, float) or not isfinite(elapsed) or elapsed < 0:
        raise ValueError("Invalid MFR elapsed time")
    if record["text"] is not None and not isinstance(record["text"], str):
        raise ValueError("Invalid MFR text")
    if not isinstance(record["issues"], list) or any(
        not isinstance(item, dict) or any(not isinstance(item.get(k), str) or not item[k] for k in ("code", "message"))
        for item in record["issues"]
    ):
        raise ValueError("Invalid MFR issues")
    if any(record[k] is not None and not isinstance(record[k], dict) for k in ("preprocessing", "model_input")):
        raise ValueError("Invalid MFR input metadata")
    if record["label"] != "formula":
        if (status != "skipped" or record.get("skip_reason") != "LABEL_NOT_FORMULA"
                or any(record[k] is not None for k in ("text", "preprocessing", "model_input"))
                or record["issues"] or elapsed != 0):
            raise ValueError("Non-formula MFR prediction must be skipped")
    elif status == "skipped":
        raise ValueError("Formula MFR prediction cannot be skipped")
    if status in ("ok", "uncertain") and (not isinstance(record["text"], str) or not record["text"].strip()):
        raise ValueError("Visible MFR output is required")
    if status == "ok" and record["issues"]:
        raise ValueError("Successful MFR prediction has issues")
    if status == "empty_prediction" and (not isinstance(record["text"], str) or record["text"].strip()):
        raise ValueError("Empty MFR prediction contains visible text")
    if status in ("empty_prediction", "uncertain", "failed") and not record["issues"]:
        raise ValueError("Unsuccessful MFR prediction needs issues")


def counts(lines):
    result = dict.fromkeys(COUNTERS, 0)
    for line in lines:
        validate_prediction(line)
        result[STATUS_COUNTS[line["status"]]] += 1
    return result


def page_status(source_status, summary):
    if summary["failed"]:
        return "failed"
    if (summary["empty"] or summary["uncertain"]) and source_status != "failed":
        return "review_required"
    return source_status
