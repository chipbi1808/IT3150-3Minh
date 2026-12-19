"""Parse exam & answer sources into structured questions with provenance (U18, U22)."""

from collections import Counter
from decimal import Decimal, InvalidOperation
import re

from .store import fingerprint

_HEADING = re.compile(
    r"^[ \t]*(?:câu|bài|question)[ \t]+(\d+)[ \t]*(?:\(([^)\n]*)\)|\[([^\]\n]*)\])?[ \t]*[.:)]?[ \t]*(.*)$",
    re.IGNORECASE | re.MULTILINE,
)
_SCORE_RE = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:điểm|diem|đ|points?|pts?)\b", re.IGNORECASE)
_ANSWER_SPLIT_RE = re.compile(r"^[ \t]*(?:đáp\s*án|hướng\s*dẫn\s*chấm|lời\s*giải)\s*[:.]?\s*$", re.IGNORECASE | re.MULTILINE)


def _parse_score(meta: str) -> float | None:
    if not meta:
        return None
    m = _SCORE_RE.search(meta)
    if not m:
        return None
    try:
        val = float(Decimal(m.group(1).replace(",", ".")))
        return val if val > 0 else None
    except (InvalidOperation, ValueError):
        return None


def _split_numbered_blocks(text: str) -> tuple[list[dict], list[dict]]:
    matches = list(_HEADING.finditer(text))
    blocks = []
    outside = []
    if not matches:
        if text.strip():
            outside.append({"start": 0, "end": len(text), "excerpt": text[:200]})
        return blocks, outside

    if matches[0].start() > 0 and text[: matches[0].start()].strip():
        outside.append({"start": 0, "end": matches[0].start(), "excerpt": text[: min(200, matches[0].start())]})

    for idx, m in enumerate(matches):
        start = m.start()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(text)
        num = int(m.group(1))
        meta = (m.group(2) or m.group(3) or "").strip()
        first_line_body = (m.group(4) or "").strip()
        rest = text[m.end() : end].strip()
        body = "\n".join(part for part in (first_line_body, rest) if part).strip()
        blocks.append(
            {
                "number": num,
                "score": _parse_score(meta) or _parse_score(first_line_body),
                "body": body,
                "start": start,
                "end": end,
                "excerpt": text[start : min(end, start + 180)],
            }
        )
    return blocks, outside


def _find_page(segments: list[dict], start: int) -> int | None:
    for seg in segments or []:
        if seg.get("charStart", 0) <= start < seg.get("charEnd", 0):
            return seg.get("page")
    return None


def analyze_preparation_sources(sources: list[dict], *, exam_max_score: float = 10.0) -> dict:
    """Analyze exam, answer, or combined sources without fabricating missing scores."""
    exam_blocks = []
    answer_blocks = []
    issues = []

    for src in sources:
        role = src.get("role", "exam")
        text = src.get("text") or ""
        segments = src.get("segments") or []
        if role == "combined":
            split_match = _ANSWER_SPLIT_RE.search(text)
            if split_match:
                e_text = text[: split_match.start()]
                a_text = text[split_match.end() :]
                e_blocks, _ = _split_numbered_blocks(e_text)
                a_blocks, _ = _split_numbered_blocks(a_text)
                for b in e_blocks:
                    exam_blocks.append({**b, "sourceId": src["id"], "filename": src.get("filename"), "page": _find_page(segments, b["start"])})
                for b in a_blocks:
                    answer_blocks.append({**b, "sourceId": src["id"], "filename": src.get("filename"), "page": _find_page(segments, split_match.end() + b["start"])})
            else:
                e_blocks, _ = _split_numbered_blocks(text)
                for b in e_blocks:
                    exam_blocks.append({**b, "sourceId": src["id"], "filename": src.get("filename"), "page": _find_page(segments, b["start"])})
        elif role == "answer":
            a_blocks, _ = _split_numbered_blocks(text)
            for b in a_blocks:
                answer_blocks.append({**b, "sourceId": src["id"], "filename": src.get("filename"), "page": _find_page(segments, b["start"])})
        else:
            e_blocks, e_out = _split_numbered_blocks(text)
            for b in e_blocks:
                exam_blocks.append({**b, "sourceId": src["id"], "filename": src.get("filename"), "page": _find_page(segments, b["start"])})
            if e_out and not e_blocks:
                issues.append({"code": "NO_NUMBERED_QUESTIONS", "questionNumber": None, "detail": "Không nhận diện được các dòng mở đầu kiểu 'Câu N:' trong nguồn đề."})

    num_counts = Counter(b["number"] for b in exam_blocks)
    for num, count in sorted(num_counts.items()):
        if count > 1:
            issues.append({"code": "DUPLICATE_QUESTION_NUMBER", "questionNumber": num, "detail": f"Số thứ tự Câu {num} xuất hiện {count} lần trong đề."})

    answer_by_num = {}
    ans_counts = Counter(b["number"] for b in answer_blocks)
    for b in answer_blocks:
        if ans_counts[b["number"]] == 1:
            answer_by_num[b["number"]] = b
        else:
            issues.append({"code": "AMBIGUOUS_ANSWER_NUMBER", "questionNumber": b["number"], "detail": f"Đáp án cho Câu {b['number']} xuất hiện nhiều hơn 1 lần."})

    questions = []
    seen_numbers = set()
    for idx, block in enumerate(exam_blocks, 1):
        num = block["number"]
        qid = f"q{num}" if num not in seen_numbers else f"q{num}_{idx}"
        seen_numbers.add(num)
        ans_block = answer_by_num.get(num)
        missing_fields = []
        if block["score"] is None:
            missing_fields.append("maxScore")
            issues.append({"code": "MISSING_SCORE", "questionNumber": num, "detail": f"Câu {num} chưa có điểm rõ ràng trong nguồn đề; hãy bổ sung."})
        if not block["body"]:
            missing_fields.append("prompt")
            issues.append({"code": "EMPTY_PROMPT", "questionNumber": num, "detail": f"Câu {num} chưa có nội dung đề."})
        if len(block["body"]) > 4000:
            issues.append({"code": "PROMPT_TOO_LONG", "questionNumber": num, "detail": f"Câu {num} dài {len(block['body'])} ký tự (tối đa 4000)."})
        if ans_block and len(ans_block["body"]) > 4000:
            issues.append({"code": "ANSWER_TOO_LONG", "questionNumber": num, "detail": f"Đáp án Câu {num} vượt 4000 ký tự."})

        questions.append(
            {
                "id": qid,
                "number": num,
                "prompt": block["body"],
                "maxScore": block["score"],
                "answer": ans_block["body"] if ans_block else "",
                "answerSource": "teacher_source" if ans_block else "",
                "missingFields": missing_fields,
                "provenance": {
                    "exam": {
                        "sourceId": block["sourceId"],
                        "filename": block["filename"],
                        "page": block["page"],
                        "start": block["start"],
                        "end": block["end"],
                        "excerpt": block["excerpt"],
                    },
                    "answer": {
                        "sourceId": ans_block["sourceId"],
                        "filename": ans_block["filename"],
                        "page": ans_block["page"],
                        "start": ans_block["start"],
                        "end": ans_block["end"],
                        "excerpt": ans_block["excerpt"],
                    }
                    if ans_block
                    else None,
                },
            }
        )

    if questions and all(q["maxScore"] is not None for q in questions):
        total = sum(Decimal(str(q["maxScore"])) for q in questions)
        expected = Decimal(str(exam_max_score))
        if total != expected:
            issues.append(
                {
                    "code": "SCORE_SUM_MISMATCH",
                    "questionNumber": None,
                    "detail": f"Tổng điểm các câu ({total.normalize()}) khác thang điểm kỳ thi ({expected.normalize()}).",
                }
            )
    elif not questions:
        issues.append({"code": "NO_QUESTIONS", "questionNumber": None, "detail": "Chưa tách được câu hỏi nào từ nguồn đã nhập."})

    return {
        "questions": questions,
        "issues": issues,
        "analysisHash": fingerprint({"questions": questions, "examMaxScore": exam_max_score}),
    }
