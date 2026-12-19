"""Immutable per-submission mappings from approved text to rubric questions."""

from datetime import datetime, timezone

from fastapi import APIRouter, Header, Query

from .drafts import mark_drafts_clean_for_publish
from .dto import AnswerSetInput, AnswerSetRevision
from .exams import read_exam
from .store import WebError, digest, fingerprint, uid


def validate_and_build_answer_set(
    store,
    db,
    *,
    submission_id: str,
    sub: dict,
    exam: dict,
    rubric: dict,
    document_snapshot_id: str,
    content_hash: str,
    markdown: str,
    based_on_submission_revision: int,
    question_inputs: list,
):
    rubric_questions = rubric["questions"]
    expected_ids = [question["id"] for question in rubric_questions]
    supplied_ids = [question.questionId for question in question_inputs]
    if len(set(supplied_ids)) != len(supplied_ids):
        raise WebError("DUPLICATE_QUESTION_MAPPING", 422)
    if set(supplied_ids) != set(expected_ids):
        raise WebError("ANSWER_SET_INCOMPLETE", 422)
    supplied = {question.questionId: question for question in question_inputs}

    normalized = []
    overlapping_questions = set()
    spans_for_overlap = []
    whole_document_allowed = len(rubric_questions) == 1
    for rubric_question in rubric_questions:
        selected = supplied[rubric_question["id"]]
        if selected.selectorKind == "whole_document":
            if not whole_document_allowed:
                raise WebError("WHOLE_DOCUMENT_REQUIRES_SINGLE_QUESTION", 422)
            raw_spans = [(0, len(markdown))]
            selector_kind = "whole_document"
        else:
            raw_spans = sorted((span.start, span.end) for span in selected.spans)
            selector_kind = "no_answer" if selected.noAnswer else "spans"

        normalized_spans = []
        previous_end = -1
        for start, end in raw_spans:
            if start < 0 or end <= start or end > len(markdown):
                raise WebError("INVALID_ANSWER_SPAN", 422)
            if start < previous_end:
                raise WebError("OVERLAPPING_SPANS_WITHIN_QUESTION", 422)
            previous_end = end
            excerpt = markdown[start:end]
            normalized_spans.append(
                {"start": start, "end": end, "text": excerpt, "textHash": digest(excerpt.encode("utf-8"))}
            )
            spans_for_overlap.append((rubric_question["id"], start, end, selected.overlapConfirmed))

        if selected.noAnswer and (raw_spans or selected.selectorKind != "spans"):
            raise WebError("INVALID_NO_ANSWER_MAPPING", 422)
        normalized.append(
            {
                "questionId": rubric_question["id"],
                "selectorKind": selector_kind,
                "spans": normalized_spans,
                "noAnswer": selected.noAnswer,
                "overlapConfirmed": selected.overlapConfirmed,
                "noAnswerConfirmedBy": "local-user" if selected.noAnswer else None,
                "noAnswerConfirmedAt": datetime.now(timezone.utc).isoformat() if selected.noAnswer else None,
            }
        )

    for index, (left_id, left_start, left_end, left_confirmed) in enumerate(spans_for_overlap):
        for right_id, right_start, right_end, right_confirmed in spans_for_overlap[index + 1 :]:
            if left_id == right_id or left_start >= right_end or right_start >= left_end:
                continue
            if not (left_confirmed and right_confirmed):
                raise WebError("ANSWER_SPANS_OVERLAP", 422)
            overlapping_questions.update((left_id, right_id))
    for answer in normalized:
        if answer["questionId"] not in overlapping_questions:
            answer["overlapConfirmed"] = False

    core = {
        "schemaVersion": 1,
        "examId": exam["id"],
        "submissionId": submission_id,
        "basedOnSubmissionRevision": based_on_submission_revision,
        "documentSnapshotId": document_snapshot_id,
        "documentContentHash": content_hash,
        "rubricRevisionId": rubric["id"],
        "rubricRevisionHash": rubric["hash"],
        "questions": normalized,
    }
    hash_content = {
        **core,
        "questions": [
            {
                key: value
                for key, value in question.items()
                if key not in {"noAnswerConfirmedBy", "noAnswerConfirmedAt"}
            }
            for question in normalized
        ],
    }
    revision_number = 1 + max(
        (
            value["revisionNumber"]
            for value in store.list(db, "answer-set-revision")
            if value["submissionId"] == submission_id
        ),
        default=0,
    )
    now = datetime.now(timezone.utc).isoformat()
    return AnswerSetRevision.model_validate(
        {
            **core,
            "id": uid(),
            "revisionNumber": revision_number,
            "hash": fingerprint(hash_content),
            "createdAt": now,
        }
    ).model_dump(mode="json")


def answer_sets_router(store):
    router = APIRouter()

    def read_markdown(db, snapshot_id, submission_id, expected_hash):
        snapshot = store.get(db, snapshot_id, "document")
        if snapshot["submissionId"] != submission_id:
            raise WebError("DOCUMENT_OWNERSHIP_MISMATCH", 409)
        raw = store.path(snapshot["path"]).read_bytes()
        actual_hash = digest(raw)
        if actual_hash != snapshot["contentHash"] or actual_hash != expected_hash:
            raise WebError("DOCUMENT_HASH_MISMATCH", 409)
        try:
            markdown = raw.decode("utf-8", errors="strict")
        except UnicodeDecodeError:
            raise WebError("DOCUMENT_ENCODING_INVALID", 409) from None
        return snapshot, markdown

    def read_revision(db, submission_id, revision_id):
        revision = store.get(db, revision_id, "answer-set-revision")
        if revision["submissionId"] != submission_id:
            raise WebError("NOT_FOUND", 404)
        return revision

    @router.get("/api/v1/submissions/{submission_id}/answer-sets")
    def list_answer_sets(
        submission_id: str,
        page: int = Query(1, ge=1),
        page_size: int = Query(20, ge=1, le=100, alias="pageSize"),
    ):
        with store.transaction() as db:
            sub = store.get(db, submission_id, "submission")
            revisions = [
                value
                for value in store.list(db, "answer-set-revision")
                if value["submissionId"] == submission_id
            ]
            revisions.sort(key=lambda value: value["revisionNumber"], reverse=True)
            current_id = sub.get("currentAnswerSetRevisionId")
            exam = read_exam(store, db, sub["examId"])
            if current_id:
                current = read_revision(db, submission_id, current_id)
                if (
                    current["documentSnapshotId"] != sub.get("currentDocumentSnapshotId")
                    or current["rubricRevisionId"] != exam.get("rubricRevision")
                    or current["rubricRevisionHash"] != exam.get("rubricRevisionHash")
                ):
                    current_id = None
            legacy = None
            if not current_id and sub.get("answerMap"):
                questions = exam.get("questions", [])
                mapping = sub["answerMap"]
                if (
                    len(questions) == 1
                    and mapping.get("selectorKind") == "whole_document"
                    and mapping.get("questionId") == questions[0]["id"]
                    and mapping.get("documentSnapshotId") == sub.get("currentDocumentSnapshotId")
                    and mapping.get("examRevisionId") == exam.get("revision")
                ):
                    legacy = mapping
        start = (page - 1) * page_size
        return {
            "data": revisions[start : start + page_size],
            "currentRevisionId": current_id,
            "legacyWholeDocument": legacy,
            "pagination": {"page": page, "pageSize": page_size, "totalItems": len(revisions)},
        }

    @router.get("/api/v1/submissions/{submission_id}/answer-sets/{revision_id}")
    def get_answer_set(submission_id: str, revision_id: str):
        with store.transaction() as db:
            store.get(db, submission_id, "submission")
            return read_revision(db, submission_id, revision_id)

    @router.put("/api/v1/submissions/{submission_id}/answer-sets", status_code=201)
    def save_answer_set(
        submission_id: str,
        body: AnswerSetInput,
        idempotency_key: str = Header("", alias="Idempotency-Key"),
    ):
        signature = fingerprint({"submissionId": submission_id, "answerSet": body.model_dump()})
        with store.transaction() as db:
            previous = store.replay(db, f"answer-set:{submission_id}", idempotency_key, signature)
            if previous:
                return read_revision(db, submission_id, previous)

            sub = store.get(db, submission_id, "submission")
            if (
                sub["revision"] != body.revision
                or sub.get("currentDocumentSnapshotId") != body.documentSnapshotId
            ):
                raise WebError("STALE_REVISION", 409)
            exam = read_exam(store, db, sub["examId"])
            rubric_id = exam.get("rubricRevision")
            if not rubric_id or body.rubricRevisionId != rubric_id:
                raise WebError("STALE_RUBRIC_REVISION", 409)
            rubric = store.get(db, rubric_id, "rubric-revision")
            if rubric["examId"] != exam["id"] or rubric["hash"] != exam.get("rubricRevisionHash"):
                raise WebError("RUBRIC_NOT_READY", 409)

            _snapshot, markdown = read_markdown(
                db, body.documentSnapshotId, submission_id, body.contentHash
            )
            revision = validate_and_build_answer_set(
                store,
                db,
                submission_id=submission_id,
                sub=sub,
                exam=exam,
                rubric=rubric,
                document_snapshot_id=body.documentSnapshotId,
                content_hash=body.contentHash,
                markdown=markdown,
                based_on_submission_revision=body.revision,
                question_inputs=body.questions,
            )
            now = revision["createdAt"]
            store.save(db, "answer-set-revision", revision)
            sub["currentAnswerSetRevisionId"] = revision["id"]
            sub["answerMap"] = None
            sub["revision"] += 1
            sub["updatedAt"] = now
            store.save(db, "submission", sub)
            mark_drafts_clean_for_publish(
                store,
                db,
                submission_id,
                snapshot_id=body.documentSnapshotId,
                answer_set_revision_id=revision["id"],
            )
            store.claim(db, f"answer-set:{submission_id}", idempotency_key, signature, revision["id"])
            return revision

    return router
