"""Shared freshness checks for grading reviews and final scores."""

from .drafts import has_unpublished_review_text
from .exams import read_exam
from .knowledge_index import _config_manifest, _manifest, _source_rows
from .store import WebError, digest, fingerprint


def result_fingerprint(run):
    return fingerprint(
        {
            "questions": [
                {
                    "questionId": item["questionId"],
                    "status": item["status"],
                    "errorCode": item.get("errorCode"),
                    "result": item.get("result"),
                    "attempts": [
                        {
                            "number": attempt.get("number"),
                            "status": attempt.get("status"),
                            "errorCode": attempt.get("errorCode"),
                        }
                        for attempt in item.get("attempts", [])
                    ],
                }
                for item in run.get("questions", [])
            ]
        }
    )


def is_stale(store, db, run, *, current_grading_config=None, current_prompt_hash=None, knowledge_base=None):
    """Compare a durable run's complete source pins with current records and bytes."""
    try:
        sub = store.get(db, run["submissionId"], "submission")
        exam = read_exam(store, db, run["examId"])
        use_rag = run.get("gradingMode", "rag") == "rag"
        if exam["gradingMode"] != run.get("gradingMode", "rag") or exam["gradingModeRevision"] != run.get("gradingModeRevision", 0):
            return True
        rubric = store.get(db, run["rubricRevisionId"], "rubric-revision")
        document = store.get(db, run["documentSnapshotId"], "document")
        knowledge_changed = False
        if use_rag:
            knowledge = store.get(db, run["knowledgeSnapshotId"], "knowledge-snapshot")
            sources = _source_rows(store, db, run["examId"])
            if any(digest(store.path(item["path"]).read_bytes()) != item["sha256"] for item in sources):
                return True
            current_manifest_hash = fingerprint(_manifest(run["examId"], sources, knowledge["manifest"]["config"]))
            knowledge_changed = (
                not exam.get("retrievalReady")
                or exam.get("currentKnowledgeSnapshotId") != run["knowledgeSnapshotId"]
                or knowledge.get("manifestHash") != run["knowledgeManifestHash"]
                or knowledge.get("status") != "ready"
                or current_manifest_hash != run["knowledgeManifestHash"]
                or (knowledge_base is not None and (
                    knowledge["manifest"]["config"] != _config_manifest(knowledge_base)
                    or (knowledge_base._get(knowledge["_collectionName"]).metadata or {}).get("generation_id") != knowledge["generationId"]
                ))
            )
        if run.get("answerSetRevisionId"):
            answer_set = store.get(db, run["answerSetRevisionId"], "answer-set-revision")
            answer_set_changed = answer_set.get("hash") != run.get("answerSetHash")
            mapping_changed = sub.get("currentAnswerSetRevisionId") != run["answerSetRevisionId"]
        else:
            answer_set_changed = False
            mapping_changed = (
                sub.get("currentAnswerSetRevisionId") is not None
                or fingerprint(sub.get("answerMap")) != run.get("answerMapHash")
            )
        return bool(
            not sub.get("active", True)
            or sub.get("status") != "OCR_APPROVED"
            or sub.get("hasUnpublishedChanges")
            or has_unpublished_review_text(store, db, sub)
            or sub["revision"] != run["revision"]
            or sub.get("currentDocumentSnapshotId") != run["documentSnapshotId"]
            or mapping_changed
            or answer_set_changed
            or document.get("submissionId") != run["submissionId"]
            or document.get("contentHash") != run.get("documentContentHash")
            or digest(store.path(document["path"]).read_bytes()) != document["contentHash"]
            or (use_rag and exam.get("revision") != run.get("examRevision"))
            or exam.get("rubricRevision") != run["rubricRevisionId"]
            or exam.get("rubricRevisionHash") != run["rubricRevisionHash"]
            or rubric.get("hash") != run["rubricRevisionHash"]
            or knowledge_changed
            or (
                current_grading_config is not None
                and run.get("gradingConfig") != current_grading_config
            )
            or (
                current_prompt_hash is not None
                and run.get("promptHash") != current_prompt_hash
            )
        )
    except (WebError, LookupError, OSError, TypeError, ValueError):
        return True


def require_reviewable(store, db, submission_id, run_id, submission_revision, *, current_grading_config=None, current_prompt_hash=None, knowledge_base=None):
    sub = store.get(db, submission_id, "submission")
    run = store.get(db, run_id, "grading-run")
    if run.get("submissionId") != submission_id or run.get("examId") != sub.get("examId"):
        raise WebError("NOT_FOUND", 404)
    if sub.get("revision") != submission_revision or run.get("revision") != submission_revision:
        raise WebError("STALE_REVISION", 409)
    if not sub.get("active", True):
        raise WebError("SUBMISSION_NOT_ACTIVE", 409)
    if sub.get("status") != "OCR_APPROVED" or sub.get("hasUnpublishedChanges") or has_unpublished_review_text(store, db, sub):
        raise WebError("APPROVED_DOCUMENT_REQUIRED", 409)
    if run.get("job", {}).get("status") == "running":
        raise WebError("GRADING_RUN_STILL_RUNNING", 409)
    if is_stale(
        store,
        db,
        run,
        current_grading_config=current_grading_config,
        current_prompt_hash=current_prompt_hash,
        knowledge_base=knowledge_base,
    ):
        raise WebError("GRADING_INPUT_STALE", 409)
    return sub, run
