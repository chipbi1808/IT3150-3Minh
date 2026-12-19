"""Retrieve verified reference chunks per question for optional rubric-generation grounding."""

from src.grading.prompts import ANSWER_TAG, REFERENCE_TAG, _neutralize_tag
from .knowledge_index import _manifest, _source_rows
from .retrieval import select_supported_chunks
from .store import WebError, digest, fingerprint

REF_TOP_K = 4
REF_MAX_CHARS_PER_QUESTION = 3_000
REF_MAX_TOTAL_CHARS = 24_000
REF_SNIPPET_CHARS = 400


def load_reference_snapshot(store, db, exam):
    """Validate that the exam has a current, ready knowledge snapshot and return (snapshot, source_records)."""
    snapshot_id = exam.get("currentKnowledgeSnapshotId")
    if not snapshot_id or not exam.get("retrievalReady"):
        raise WebError("KNOWLEDGE_SNAPSHOT_STALE", 409)
    snapshot = store.get(db, snapshot_id, "knowledge-snapshot")
    if snapshot["examId"] != exam["id"]:
        raise WebError("NOT_FOUND", 404)
    if (
        snapshot["status"] != "ready"
        or exam.get("currentKnowledgeManifestHash") != snapshot["manifestHash"]
    ):
        raise WebError("KNOWLEDGE_SNAPSHOT_STALE", 409)
    current_sources = _source_rows(store, db, exam["id"])
    if fingerprint(_manifest(exam["id"], current_sources, snapshot["manifest"]["config"])) != snapshot["manifestHash"]:
        raise WebError("KNOWLEDGE_SNAPSHOT_STALE", 409)
    source_records = []
    for source in snapshot["manifest"]["sources"]:
        material = store.get(db, source["materialId"], "exam-material")
        if (
            material["examId"] != exam["id"]
            or material["kind"] != "reference"
            or material["sha256"] != source["sha256"]
        ):
            raise WebError("SOURCE_VERSION_UNAVAILABLE", 409)
        source_records.append((source, material))
    return snapshot, source_records


def verify_source_bytes(store, source_records):
    """Verify reference material bytes on disk before embedding/retrieval outside DB lock."""
    for source, material in source_records:
        path = store.path(material["path"])
        if digest(path.read_bytes()) != source["sha256"]:
            raise WebError("SOURCE_VERSION_UNAVAILABLE", 409)


def _format_locator(locator):
    if locator.get("kind") == "pdfPage":
        base = f"tr.{locator['page']}"
        return f"{base} | {locator['section']}" if locator.get("section") else base
    return locator.get("section") or ""


def _safe_text(text):
    return _neutralize_tag(_neutralize_tag(text.strip(), REFERENCE_TAG), ANSWER_TAG)


def _snippet(text):
    clean = " ".join(text.split())
    return clean if len(clean) <= REF_SNIPPET_CHARS else f"{clean[:REF_SNIPPET_CHARS - 1]}…"


def build_question_references(
    kb,
    snapshot,
    source_records,
    questions,
    *,
    top_k=None,
    max_chars_per_question=None,
    max_total_chars=None,
):
    """Retrieve and budget reference chunks per question without modifying rubric contracts."""
    if top_k is None:
        top_k = REF_TOP_K
    if max_chars_per_question is None:
        max_chars_per_question = REF_MAX_CHARS_PER_QUESTION
    if max_total_chars is None:
        max_total_chars = REF_MAX_TOTAL_CHARS
    per_question = {}
    notes = []
    truncated_questions = set()

    for q in questions:
        query = "\n".join(part for part in (q["prompt"], q.get("answer", "")) if part and part.strip()).strip()
        selected, _candidates, _rejected, truncated = select_supported_chunks(
            kb,
            snapshot,
            source_records,
            query,
            top_k=top_k,
            max_chars=max_chars_per_question,
        )
        per_question[q["id"]] = selected
        if truncated > 0:
            truncated_questions.add(q["id"])
            notes.append({
                "code": "REFERENCE_BUDGET_TRUNCATED",
                "questionId": q["id"],
                "detail": f"Câu {q['number']}: đã cắt bớt {truncated} đoạn tài liệu để giữ trong giới hạn {max_chars_per_question} ký tự/câu.",
            })
        elif not selected:
            notes.append({
                "code": "NO_REFERENCE_MATCH",
                "questionId": q["id"],
                "detail": f"Câu {q['number']}: không tìm thấy đoạn tài liệu nào đạt ngưỡng tương đồng và hỗ trợ từ khóa.",
            })

    total_chars = sum(item["charCount"] for items in per_question.values() for item in items)
    if total_chars > max_total_chars:
        ranked = [
            (item["score"], q["id"], idx, item["charCount"])
            for q in questions
            for idx, item in enumerate(per_question[q["id"]])
        ]
        ranked.sort(key=lambda row: row[0])
        to_drop = {}
        for _score, qid, idx, chars in ranked:
            if total_chars <= max_total_chars:
                break
            to_drop.setdefault(qid, set()).add(idx)
            total_chars -= chars
            if qid not in truncated_questions:
                truncated_questions.add(qid)
                q_num = next(item["number"] for item in questions if item["id"] == qid)
                notes.append({
                    "code": "REFERENCE_BUDGET_TRUNCATED",
                    "questionId": qid,
                    "detail": f"Câu {q_num}: đã cắt bớt đoạn có điểm tương đồng thấp nhất để giữ tổng ngữ cảnh ≤ {max_total_chars} ký tự.",
                })
        for qid, dropped in to_drop.items():
            per_question[qid] = [item for idx, item in enumerate(per_question[qid]) if idx not in dropped]

    by_question = {}
    prompt_blocks = []
    for q in questions:
        qid = q["id"]
        items = per_question[qid]
        entries = []
        chunk_lines = []
        for item in items:
            chunk = item["chunk"]
            text = chunk["text"]
            quote_hash = digest(text.encode("utf-8"))
            loc_str = _format_locator(item["locator"])
            source_name = item["material"]["filename"]
            entries.append({
                "chunkId": chunk["chunk_id"],
                "materialId": item["materialId"],
                "sourceName": source_name,
                "sourceHash": item["sourceHash"],
                "locator": item["locator"],
                "quoteHash": quote_hash,
                "score": item["score"],
                "snippet": _snippet(text),
                "downloadUrl": item["material"]["downloadUrl"],
                "text": text,
            })
            meta = f"{source_name} | {loc_str}" if loc_str else source_name
            chunk_lines.append(f"[{chunk['chunk_id']}] ({meta})\n{_safe_text(text)}")
        by_question[qid] = entries
        body = "\n\n".join(chunk_lines) if chunk_lines else "(không có đoạn tài liệu phù hợp cho câu này)"
        prompt_blocks.append(f"<{REFERENCE_TAG} cau=\"{qid}\">\n{body}\n</{REFERENCE_TAG}>")

    references_hash = fingerprint({
        "snapshotId": snapshot["id"],
        "manifestHash": snapshot["manifestHash"],
        "questions": {
            q["id"]: [
                {"chunkId": entry["chunkId"], "quoteHash": entry["quoteHash"]}
                for entry in by_question[q["id"]]
            ]
            for q in questions
        },
    })
    return {
        "byQuestion": by_question,
        "notes": notes,
        "referencesHash": references_hash,
        "promptText": "\n\n".join(prompt_blocks),
    }
