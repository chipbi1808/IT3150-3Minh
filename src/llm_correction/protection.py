"""Reconstruct from literal source spans; the LLM never owns document text."""

from dataclasses import dataclass
import re
import unicodedata

from src.line_classification.rules import _tokens, classify_content


PROTECTED_WORDS = frozenset("""sin cos tan cot log ln lim max min exp det gcd lcm mod pi cm mm km dm kg mg ml
ms hz khz mhz pa kpa mpa mol rad không một mốt hai ba bốn tư năm lăm sáu bảy
tám chín mười mươi trăm nghìn ngàn triệu tỷ tỉ âm dương
""".split())
AMBIGUOUS_MATH = re.compile(
    r"[=<>≤≥+*^_{}\\∑∫√×÷±]|(?<!\w)[A-Za-z]+\s*[/−-]|[/−-]\s*[A-Za-z]+(?!\w)"
)


@dataclass(frozen=True)
class WordSpan:
    span_id: str
    line_id: str
    start: int
    end: int
    word: str


@dataclass
class ProtectedPage:
    originals: dict[str, str]
    spans: dict[str, WordSpan]
    warnings: list[dict]


def word_ranges(text):
    """Include attached combining marks without altering their representation."""
    index = 0
    while index < len(text):
        if text[index].isalpha():
            start = index
            index += 1
            while index < len(text) and (text[index].isalpha()
                                         or unicodedata.category(text[index]).startswith("M")):
                index += 1
            yield start, index
        else:
            index += 1


def letters_only(text):
    return (isinstance(text, str) and bool(text) and text[0].isalpha()
            and all((c.isalpha() and unicodedata.name(c, "").startswith("LATIN")
                     and "SUBSCRIPT" not in unicodedata.name(c, "")
                     and "SUPERSCRIPT" not in unicodedata.name(c, ""))
                    or unicodedata.category(c).startswith("M") for c in text))


def _editable_word(text, start, end):
    word = unicodedata.normalize("NFC", text[start:end])
    base_letters = [c for c in word if c.isalpha()]
    # Unknown scripts, short variable names, units, Roman numerals and number
    # words are kept conservatively. This is not a general math recognizer.
    if (not letters_only(word) or word.casefold() in PROTECTED_WORDS
            or (len(base_letters) == 1 and base_letters[0].isascii())
            or (word.isupper() and len(word) <= 4)
            or re.fullmatch(r"[ivxlcdmIVXLCDM]+", word)):
        return False
    return not ((start > 0 and (text[start - 1].isnumeric() or text[start - 1] == "_"))
                or (end < len(text) and (text[end].isnumeric() or text[end] == "_")))


def protect_page(page):
    """Find editable words after scanning formulas across the whole source page."""
    lines = sorted(page["lines"], key=lambda l: l["reading_order"])
    originals = {l["line_id"]: l["original"] for l in lines}
    protected = ProtectedPage(originals, {}, [])
    text = "\n".join(originals.values())
    if classify_content(text)["classification"]["delimiter_status"] == "invalid":
        protected.warnings.append({"code": "MALFORMED_MATH_PAGE", "page_index": page["page_index"]})
        return protected
    blocked = bytearray(len(text))
    # Share escape/delimiter tokenization with Classification, including \$.
    tokens = list(_tokens(text))
    for (start, _), (end, closer) in zip(tokens[::2], tokens[1::2]):
        blocked[start:end + len(closer)] = b"\1" * (end + len(closer) - start)
    offset = 0
    for line in lines:
        original = line["original"]
        mask = blocked[offset:offset + len(original)]
        offset += len(original) + 1
        outside = "".join(" " if mask[i] else c for i, c in enumerate(original))
        if line["label"] == "formula":
            continue
        if line["label"] == "unknown" or AMBIGUOUS_MATH.search(outside):
            protected.warnings.append({"code": "UNKNOWN_LABEL" if line["label"] == "unknown"
                                       else "AMBIGUOUS_MATH_LINE",
                                       "page_index": page["page_index"], "line_id": line["line_id"]})
            continue
        for number, (start, end) in enumerate(word_ranges(original), 1):
            if any(mask[start:end]) or not _editable_word(original, start, end):
                continue
            span_id = f"p{page['page_index']}-l{line['reading_order']}-w{number}"
            protected.spans[span_id] = WordSpan(span_id, line["line_id"], start, end, original[start:end])
    return protected


def validate_edits(edits, allowed_ids):
    """Validate the provider's only writable fields against the current batch."""
    if not isinstance(edits, list):
        raise ValueError("Edits must be a list")
    seen = set()
    for edit in edits:
        if (not isinstance(edit, dict) or set(edit) != {"span_id", "replacement"}
                or not isinstance(edit["span_id"], str)
                or edit["span_id"] not in allowed_ids
                or edit["span_id"] in seen or not letters_only(edit["replacement"])
                or not _editable_word(edit["replacement"], 0, len(edit["replacement"]))):
            raise ValueError("Invalid spelling edit")
        seen.add(edit["span_id"])


def apply_edits(protected, edits, *, allowed_ids=None):
    """All-or-nothing validation; splice letters into untouched source strings."""
    allowed = set(protected.spans) if allowed_ids is None else set(allowed_ids) & set(protected.spans)
    validate_edits(edits, allowed)
    replacements = {}
    for edit in edits:
        span = protected.spans[edit["span_id"]]
        replacements.setdefault(span.line_id, []).append((span, edit["replacement"]))
    content = dict(protected.originals)
    for line_id, changes in replacements.items():
        for span, replacement in sorted(changes, key=lambda item: item[0].start, reverse=True):
            content[line_id] = content[line_id][:span.start] + replacement + content[line_id][span.end:]
    return content


def validate_changes(page):
    """Offline check that exported content can be reconstructed by permitted edits."""
    protected = protect_page(page)
    spans = {(s.line_id, s.start): s for s in protected.spans.values()}
    edits = []
    for line in page["lines"]:
        original, candidate = line["original"], line["content"]
        if original == candidate:
            continue
        source_words, candidate_words = list(word_ranges(original)), list(word_ranges(candidate))
        if len(source_words) != len(candidate_words):
            raise ValueError("Word count changed")
        for (start, end), (cstart, cend) in zip(source_words, candidate_words):
            if original[start:end] != candidate[cstart:cend]:
                span = spans.get((line["line_id"], start))
                if span is None:
                    raise ValueError("Protected word changed")
                edits.append({"span_id": span.span_id, "replacement": candidate[cstart:cend]})
    reconstructed = apply_edits(protected, edits)
    if any(reconstructed[l["line_id"]] != l["content"] for l in page["lines"]):
        raise ValueError("Protected formula, number, symbol or layout changed")
