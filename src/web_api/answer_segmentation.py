"""Conservative candidate segmentation of explicitly numbered answer headings.

Offsets are Unicode code-point indices into the exact unmodified source. This
module only proposes spans: the teacher must inspect and publish a mapping.
"""
from collections import Counter
import re

_PRIMARY_HEADING = re.compile(
    r"^[ \t]*(?:câu|bài|question)[ \t]+(\d+)(?![ \t]*\([ \t]*tiếp[^)]*\))[ \t]*[.:)]",
    re.IGNORECASE | re.MULTILINE,
)
_CONT_HEADING = re.compile(
    r"^[ \t]*(?:(?:tiếp(?:\s+theo)?|phần\s+tiếp(?:\s+theo)?)\s+(?:câu|bài|question)\s+(\d+)|(?:câu|bài|question)\s+(\d+)\s*\(\s*tiếp(?:\s+theo)?\s*\))[ \t]*[.:)]?",
    re.IGNORECASE | re.MULTILINE,
)
_PAGE_MARKER = re.compile(r"(?:<!--\s*page:(\d+)\s*-->|---\s*Trang\s+(\d+)\s*---)", re.IGNORECASE)


def _page_for_offset(text: str, start: int) -> int | None:
    page = None
    for match in _PAGE_MARKER.finditer(text, 0, start):
        raw = match.group(1) or match.group(2)
        if raw:
            page = int(raw)
    return page


def propose_segments(
    text: str,
    question_ids: list[str],
    question_numbers: list[int] | None = None,
) -> dict:
    if len(set(question_ids)) != len(question_ids):
        raise ValueError("question identifiers must be unique")
    if question_numbers is None:
        number_to_id = {index + 1: qid for index, qid in enumerate(question_ids)}
    else:
        if len(question_numbers) != len(question_ids):
            raise ValueError("question numbers length mismatch")
        number_to_id = dict(zip(question_numbers, question_ids))

    matches = []
    for m in _PRIMARY_HEADING.finditer(text):
        matches.append((m.start(), m.end(), int(m.group(1)), False))
    for m in _CONT_HEADING.finditer(text):
        num = int(m.group(1) or m.group(2))
        matches.append((m.start(), m.end(), num, True))
    matches.sort(key=lambda item: item[0])

    primary_counts = Counter(num for _, _, num, is_cont in matches if not is_cont)
    suggestions = {question_id: [] for question_id in question_ids}
    unassigned = []

    def unassign(start, end):
        if start >= end:
            return
        if unassigned and unassigned[-1]["end"] == start:
            unassigned[-1]["end"] = end
        else:
            unassigned.append({"start": start, "end": end})

    unassign(0, matches[0][0] if matches else len(text))
    for index, (start, _end_head, number, is_cont) in enumerate(matches):
        end = matches[index + 1][0] if index + 1 < len(matches) else len(text)
        qid = number_to_id.get(number)
        if qid is not None and primary_counts[number] == 1:
            span = {"start": start, "end": end, "text": text[start:end]}
            page = _page_for_offset(text, start)
            if page is not None:
                span["page"] = page
            suggestions[qid].append(span)
        elif qid is not None and is_cont and primary_counts[number] == 0:
            # Explicit continuation heading without a primary heading still abstains safely.
            unassign(start, end)
        else:
            unassign(start, end)

    return {
        "questions": [
            {
                "questionId": question_id,
                "status": "proposed" if suggestions[question_id] else "unresolved",
                "method": "rule" if suggestions[question_id] else "abstain",
                "reason": "heading_match" if suggestions[question_id] else "missing_or_ambiguous",
                "spans": suggestions[question_id],
            }
            for question_id in question_ids
        ],
        "unassigned": unassigned,
    }


def evaluate_segmentation_corpus(fixtures: list[dict]) -> dict:
    """Evaluate rule segmentation against an independent expected corpus."""
    correct = 0
    wrong = 0
    abstain = 0
    total_questions = 0
    details = []
    for item in fixtures:
        result = propose_segments(
            item["text"],
            item["question_ids"],
            item.get("question_numbers"),
        )
        expected = item["expected"]
        for row in result["questions"]:
            qid = row["questionId"]
            total_questions += 1
            actual_texts = [span["text"] for span in row["spans"]] if row["spans"] else None
            exp_texts = expected.get(qid)
            if actual_texts is None and exp_texts is None:
                abstain += 1
                outcome = "abstain_correct"
            elif actual_texts == exp_texts:
                correct += 1
                outcome = "correct"
            elif actual_texts is None:
                abstain += 1
                outcome = "abstain_missed"
            else:
                wrong += 1
                outcome = "wrong"
            details.append({"fixture": item["name"], "questionId": qid, "outcome": outcome})
    return {
        "totalQuestions": total_questions,
        "correct": correct,
        "wrong": wrong,
        "abstain": abstain,
        "details": details,
    }
