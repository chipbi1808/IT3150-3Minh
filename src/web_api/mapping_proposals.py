"""Durable candidate mapping proposals with exact source hash and staleness (U10, U11)."""

from datetime import datetime, timezone
import os

from fastapi import APIRouter, Header, Query
from pydantic import BaseModel, ConfigDict

from .answer_segmentation import propose_segments
from .exams import read_exam
from .mapping_suggestions import suggest_unresolved_with_llm
from .store import WebError, digest, fingerprint, uid
from .workflow_freshness import proposal_stale_reasons


class MappingProposalInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    documentSnapshotId: str | None = None
    runId: str | None = None
    markdown: str | None = None
    rubricRevisionId: str | None = None
    useLlm: bool = False


def _resolve_source_text(store, db, submission, body: MappingProposalInput):
    if body.markdown is not None:
        return body.markdown, body.documentSnapshotId, body.runId
    snapshot_id = body.documentSnapshotId or submission.get("currentDocumentSnapshotId")
    if snapshot_id:
        doc = store.get(db, snapshot_id, "document")
        if doc["submissionId"] != submission["id"]:
            raise WebError("DOCUMENT_OWNERSHIP_MISMATCH", 409)
        raw = store.path(doc["path"]).read_bytes()
        if digest(raw) != doc["contentHash"]:
            raise WebError("DOCUMENT_HASH_MISMATCH", 409)
        return raw.decode("utf-8"), snapshot_id, doc.get("runId")
    run_id = body.runId or submission.get("currentRunId")
    if run_id:
        run = store.get(db, run_id, "run")
        if run["submissionId"] != submission["id"]:
            raise WebError("NOT_FOUND", 404)
        text = (run.get("review") or {}).get("markdown") or ((run.get("restoration") or {}).get("result") or {}).get("markdown")
        if isinstance(text, str) and text:
            return text, None, run_id
    raise WebError("SOURCE_NOT_READY", 409)


def _is_proposal_stale(proposal, exam, current_text_hash: str | None = None):
    return bool(proposal_stale_reasons(proposal, exam, current_text_hash=current_text_hash))


def create_mapping_proposal(
    store,
    submission_id: str,
    body: MappingProposalInput,
    idempotency_key: str,
    *,
    llm_factory=None,
):
    scope = f"mapping-proposal:{submission_id}"
    signature = fingerprint({"submissionId": submission_id, **body.model_dump()})
    with store.transaction() as db:
        prior = store.replay(db, scope, idempotency_key, signature)
        if prior:
            return store.get(db, prior, "mapping-proposal")
        if os.environ.get("WORKFLOW_MAPPING_PROPOSAL_ENABLED", "1") != "1":
            raise WebError("FEATURE_DISABLED", 503)
        sub = store.get(db, submission_id, "submission")
        exam = read_exam(store, db, sub["examId"])
        rubric_id = body.rubricRevisionId or exam.get("rubricRevision")
        if not rubric_id:
            raise WebError("RUBRIC_NOT_READY", 409)
        rubric = store.get(db, rubric_id, "rubric-revision")
        if rubric["examId"] != exam["id"]:
            raise WebError("NOT_FOUND", 404)
        text, snapshot_id, run_id = _resolve_source_text(store, db, sub, body)
        source_hash = digest(text.encode("utf-8"))
        rubric_questions = rubric["questions"]
        q_ids = [q["id"] for q in rubric_questions]
        q_numbers = [q["number"] for q in rubric_questions]

    segmented = propose_segments(text, q_ids, question_numbers=q_numbers)
    questions = segmented["questions"]
    provenance = {"rule": {"method": "heading_rule_v1"}, "llm": None}

    unresolved_ids = [row["questionId"] for row in questions if row["status"] == "unresolved"]
    if body.useLlm and unresolved_ids:
        existing_spans = [
            (span["start"], span["end"])
            for row in questions
            for span in row["spans"]
        ]
        llm = llm_factory() if llm_factory else None
        anchored, llm_prov = suggest_unresolved_with_llm(
            text,
            rubric_questions,
            unresolved_ids,
            existing_spans,
            llm=llm,
        )
        provenance["llm"] = llm_prov
        questions = [anchored.get(row["questionId"], row) for row in questions]

    # Recompute unassigned & overlap warnings after any LLM anchoring.
    covered = sorted((span["start"], span["end"]) for row in questions for span in row["spans"])
    overlaps = []
    for i in range(len(questions)):
        for j in range(i + 1, len(questions)):
            for left in questions[i]["spans"]:
                for right in questions[j]["spans"]:
                    if left["start"] < right["end"] and right["start"] < left["end"]:
                        overlaps.append((questions[i]["questionId"], questions[j]["questionId"]))

    unassigned = []
    cursor = 0
    for start, end in covered:
        if start > cursor:
            unassigned.append({"start": cursor, "end": start, "text": text[cursor:start]})
        cursor = max(cursor, end)
    if cursor < len(text):
        unassigned.append({"start": cursor, "end": len(text), "text": text[cursor:]})

    warnings = []
    if any(row["status"] == "unresolved" for row in questions):
        warnings.append("QUESTION_UNRESOLVED")
    if overlaps:
        warnings.append("SPAN_OVERLAP_REQUIRES_CONFIRMATION")
    if (provenance.get("llm") or {}).get("status") == "unknown_outcome":
        warnings.append("LLM_UNKNOWN_OUTCOME")

    proposal = {
        "id": uid(),
        "examId": exam["id"],
        "submissionId": submission_id,
        "documentSnapshotId": snapshot_id,
        "runId": run_id,
        "sourceHash": source_hash,
        "rubricRevisionId": rubric["id"],
        "rubricRevisionHash": rubric["hash"],
        "method": "rule_then_llm" if body.useLlm else "rule",
        "questions": questions,
        "unassigned": unassigned,
        "overlaps": [{"leftQuestionId": l, "rightQuestionId": r} for l, r in overlaps],
        "warnings": warnings,
        "provenance": provenance,
        "stale": False,
        "createdAt": datetime.now(timezone.utc).isoformat(),
    }
    with store.transaction() as db:
        prior = store.replay(db, scope, idempotency_key, signature)
        if prior:
            return store.get(db, prior, "mapping-proposal")
        store.save(db, "mapping-proposal", proposal)
        store.claim(db, scope, idempotency_key, signature, proposal["id"])
    return proposal


def mapping_proposals_router(store, *, llm_factory=None):
    router = APIRouter()

    @router.post("/api/v1/submissions/{submission_id}/mapping-proposals", status_code=201)
    def propose(
        submission_id: str,
        body: MappingProposalInput,
        idempotency_key: str = Header("", alias="Idempotency-Key"),
    ):
        return create_mapping_proposal(
            store,
            submission_id,
            body,
            idempotency_key,
            llm_factory=llm_factory,
        )

    @router.get("/api/v1/submissions/{submission_id}/mapping-proposals")
    def list_proposals(
        submission_id: str,
        textHash: str | None = Query(default=None),
    ):
        with store.transaction() as db:
            sub = store.get(db, submission_id, "submission")
            exam = read_exam(store, db, sub["examId"])
            current_hash = textHash
            if current_hash is None and sub.get("currentDocumentSnapshotId"):
                try:
                    doc = store.get(db, sub["currentDocumentSnapshotId"], "document")
                    current_hash = doc.get("contentHash")
                except WebError:
                    pass
            rows = [
                {
                    **item,
                    "stale": bool(proposal_stale_reasons(item, exam, current_text_hash=current_hash)),
                    "staleReasons": proposal_stale_reasons(item, exam, current_text_hash=current_hash),
                }
                for item in store.list(db, "mapping-proposal")
                if item.get("submissionId") == submission_id
            ]
        return {"data": rows, "latest": rows[0] if rows else None}

    return router
