"""Select literal content; only low-confidence SVTR disagreement requests review."""

import math
import unicodedata

from src.line_classification.rules import classify_content

DEFAULT_REVIEW_THRESHOLD = 0.95
CONFIRMED = ("agreement", "reviewed")


def check_threshold(value):
    if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 1:
        raise ValueError("SVTR review threshold must be a finite number in [0, 1]")


def issue(code, message, severity="warning", **refs):
    return {"code": code, "message": message, "severity": severity, **refs}


def resolve_content(line, *, svtr_review_threshold=DEFAULT_REVIEW_THRESHOLD, selection_policy="legacy"):
    check_threshold(svtr_review_threshold)
    issues = []
    if selection_policy not in ("legacy", "preserve_predictions"):
        raise ValueError("Unknown selection policy")
    if selection_policy == "preserve_predictions":
        prediction = line.get("svtr")
        if isinstance(prediction, dict) and prediction.get("status") == "failed":
            issues.append(issue("SVTR_UNAVAILABLE", "Countercheck failed; Hunyuan retained"))
        delimiter = classify_content(line["hunyuan_content"])["classification"]
        if delimiter["delimiter_status"] == "invalid":
            issues.append(issue("MALFORMED_LATEX_DELIMITERS", "Malformed source math delimiters retained"))
        return {"selected_content": line["hunyuan_content"], "selected_source": "hunyuan",
                "verification_status": "unverified", "is_provisional": True,
                "reason": "PRESERVE_PREDICTIONS", "issues": issues}
    finals = [line[key] for key in ("final_text", "final_content") if key in line]
    invalid_final = any(value is not None and not isinstance(value, str) for value in finals)
    strings = [value for value in finals if isinstance(value, str)]
    conflict = len(strings) == 2 and strings[0] != strings[1]
    if invalid_final or conflict:
        issues.append(issue("INVALID_FINAL_CONTENT", "Final content is invalid or conflicting"))
    confirmed = line.get("status") in CONFIRMED
    if confirmed and strings and not invalid_final and not conflict:
        selected, source, status, reason = (
            strings[0], line.get("final_source") or "final", line["status"], "CONFIRMED_FINAL",
        )
        if not isinstance(source, str):
            source = "final"
            issues.append(issue("INVALID_FINAL_SOURCE", "Final source must be a string"))
    else:
        if confirmed:
            issues.append(issue("CONFIRMATION_WITHOUT_CONTENT", "Confirmation requires valid final content"))
        selected, source, status, reason = line["hunyuan_content"], "hunyuan", "unverified", "HUNYUAN_LINE"
        label = line.get("label")
        prediction = line.get("svtr")
        if label == "text":
            if (isinstance(prediction, dict) and prediction.get("status") == "ok"
                    and isinstance(prediction.get("text"), str) and prediction["text"].strip()):
                selected, source, reason = prediction["text"], "svtr", "SVTR_TEXT"
                confidence = prediction.get("confidence")
                valid_confidence = (type(confidence) in (int, float)
                                    and math.isfinite(confidence) and 0 <= confidence <= 1)
                if not valid_confidence:
                    issues.append(issue("SVTR_CONFIDENCE_UNAVAILABLE", "No valid confidence for review routing"))
                elif (confidence < svtr_review_threshold
                      and unicodedata.normalize("NFC", selected)
                      != unicodedata.normalize("NFC", line["hunyuan_content"])):
                    status = "pending_review"
                    issues.append(issue("SVTR_LOW_CONFIDENCE_DISAGREEMENT", "Low-confidence SVTR differs from Hunyuan"))
            else:
                reason = "HUNYUAN_FALLBACK"
                issues.append(issue("SVTR_UNAVAILABLE", "SVTR is missing, unsuccessful or empty; using Hunyuan"))
        elif label not in ("formula", "mixed"):
            issues.append(issue("UNKNOWN_LABEL", "Unknown or absent label; preserving the Hunyuan line"))
        if not selected.strip():
            issues.append(issue("EMPTY_SELECTED_CONTENT", "No visible model content; line retained"))
    # Delimiter diagnostics never rewrite content or create review requests.
    delimiter = classify_content(selected)["classification"]
    if delimiter["delimiter_status"] == "invalid":
        issues.append(issue("MALFORMED_LATEX_DELIMITERS", ", ".join(delimiter["warnings"])))
    return {
        "selected_content": selected, "selected_source": source,
        "verification_status": status, "is_provisional": status not in CONFIRMED,
        "reason": reason, "issues": issues,
    }
