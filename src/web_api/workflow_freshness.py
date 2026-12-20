"""Centralized invalidation rules across drafts, proposals, workflows, and grading (U24)."""

from .grading_freshness import is_stale as _grading_run_is_stale
from .store import WebError, fingerprint


def submission_pages_fingerprint(submission: dict) -> str:
    """Compute canonical fingerprint over exam, submission, and ordered page hashes."""
    return fingerprint(
        {
            "examId": submission["examId"],
            "submissionId": submission["id"],
            "pages": [
                {"id": page["id"], "sha256": page["sha256"]}
                for page in submission.get("pages", [])
            ],
        }
    )


def proposal_stale_reasons(
    proposal: dict,
    exam: dict,
    *,
    current_text_hash: str | None = None,
) -> list[str]:
    """Return ordered invalidation reason codes for a saved mapping proposal."""
    reasons: list[str] = []
    if current_text_hash is not None and proposal.get("sourceHash") != current_text_hash:
        reasons.append("DOCUMENT_CHANGED")
    if (
        proposal.get("rubricRevisionId") != exam.get("rubricRevision")
        or proposal.get("rubricRevisionHash") != exam.get("rubricRevisionHash")
    ):
        reasons.append("RUBRIC_CHANGED")
    return reasons


def processing_workflow_stale_reason(store, db, workflow: dict) -> str | None:
    """Check before dispatch or commit whether a processing workflow is still valid."""
    if workflow.get("status") == "cancelled":
        return "WORKFLOW_CANCELLED"
    try:
        sub = store.get(db, workflow["submissionId"], "submission")
    except WebError:
        if workflow.get("inputFingerprint") or workflow.get("examId"):
            return "SUBMISSION_DELETED"
        return None
    if not sub.get("active", True):
        return "SUBMISSION_INACTIVE"
    if sub.get("examId") != workflow.get("examId"):
        return "EXAM_MISMATCH"
    expected_fp = workflow.get("inputFingerprint")
    if expected_fp and submission_pages_fingerprint(sub) != expected_fp:
        return "SUBMISSION_INPUT_CHANGED"
    return None


def is_rubric_only_unaffected_by_reference(store, db, grading_run: dict) -> bool:
    """Confirm that rubric_only grading runs ignore reference-material changes."""
    if grading_run.get("gradingMode") != "rubric_only":
        return False
    return not _grading_run_is_stale(store, db, grading_run)


def expire_stale_queued_grading_workflows(store, db, exam_id: str, check_pins_fn, now: str) -> list[str]:
    """Mark queued grading workflows as stale when pinned exam/submission inputs drift."""
    expired: list[str] = []
    for gw in store.list(db, "grading-workflow"):
        if gw.get("examId") != exam_id or gw.get("status") != "queued":
            continue
        try:
            check_pins_fn(store, db, gw)
        except WebError as exc:
            if exc.code in ("GRADING_INPUT_STALE", "KNOWLEDGE_SNAPSHOT_STALE", "SOURCE_VERSION_UNAVAILABLE"):
                gw.update(status="stale", errorCode=exc.code, updatedAt=now)
                store.save(db, "grading-workflow", gw)
                expired.append(gw["id"])
    return expired
