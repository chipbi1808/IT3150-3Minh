"""Classify delimiter structure without rewriting or interpreting OCR content."""

RULES_VERSION = "2"
LABELS = ("text", "formula", "mixed")
_CLOSE = {"$": "$", "$$": "$$", r"\(": r"\)", r"\[": r"\]"}


def _tokens(content):
    """Yield unescaped delimiters, consuming escape pairs from left to right."""
    index = 0
    while index < len(content):
        char = content[index]
        if char == "\\":
            pair = content[index : index + 2]
            if pair in (r"\\", r"\$"):
                index += 2
                continue
            if pair in (r"\(", r"\)", r"\[", r"\]"):
                yield index, pair
                index += 2
                continue
        elif char == "$":
            token = "$$" if content.startswith("$$", index) else "$"
            yield index, token
            index += len(token)
            continue
        index += 1


def _result(label, status, reason):
    return {
        "label": label,
        "classification": {
            "method": "rule_based",
            "rules_version": RULES_VERSION,
            "delimiter_status": status,
            "reason_codes": [reason],
            "warnings": [reason] if status == "invalid" else [],
        },
    }


def classify_content(content: str) -> dict:
    """Return a label and reasons; malformed delimiters always mean mixed.

    Valid math is formula-only when no Unicode letters occur outside its
    delimiters; surrounding digits, punctuation and symbols are allowed.
    Empty or undelimited content is text. The first delimiter error is
    sufficient to classify the whole line.
    """
    if not isinstance(content, str):
        raise ValueError("Line content must be a string")
    active = None
    cursor = 0
    found_math = False
    outside_letters = False
    for index, token in _tokens(content):
        if active is None:
            if token not in _CLOSE:
                return _result("mixed", "invalid", "UNEXPECTED_CLOSING_DELIMITER")
            outside_letters |= any(char.isalpha() for char in content[cursor:index])
            active = (token, index + len(token))
        else:
            opener, start = active
            if token != _CLOSE[opener]:
                reason = (
                    "NESTED_DELIMITER" if token in _CLOSE else "MISMATCHED_DELIMITER"
                )
                return _result("mixed", "invalid", reason)
            if not content[start:index].strip():
                return _result("mixed", "invalid", "EMPTY_MATH_REGION")
            found_math = True
            active = None
            cursor = index + len(token)
    if active is not None:
        return _result("mixed", "invalid", "UNCLOSED_DELIMITER")
    if not found_math:
        return _result(
            "text", "absent", "NO_MATH_DELIMITERS" if content.strip() else "EMPTY_CONTENT"
        )
    outside_letters |= any(char.isalpha() for char in content[cursor:])
    if outside_letters:
        return _result("mixed", "valid", "MATH_WITH_SURROUNDING_CONTENT")
    return _result("formula", "valid", "MATH_ONLY")
