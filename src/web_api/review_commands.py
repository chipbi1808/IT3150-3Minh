"""Atomic domain command: approve OCR text + publish AnswerSet + enqueue grading (U13)."""

from datetime import datetime, timezone
import json
from fastapi import APIRouter, Header
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from src.contracts.io import write_bytes_exclusive
from src.llm_correction.restoration import validate_restoration
from .answer_sets import validate_and_build_answer_set
from .drafts import mark_drafts_clean_for_publish
from .dto import AnswerQuestionInput
from .exams import read_exam
from .knowledge_index import _manifest, _source_rows
from .store import WebError, digest, fingerprint, uid


class ReviewAndGradeInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    submissionRevision: int = Field(ge=1)
    runId: str = Field(min_length=1, max_length=80)
    reviewRevision: int = Field(ge=0)
    sourceHash: str = Field(pattern=r"^[a-f0-9]{64}$")
    markdown: str = Field(min_length=1, max_length=200000)
    rubricRevisionId: str = Field(min_length=1, max_length=80)
    questions: list[AnswerQuestionInput] = Field(min_length=1, max_length=100)
    startGrading: bool = True


def review_commands_router(store, jobs):
    router = APIRouter()

    @router.post("/api/v1/submissions/{submission_id}/review-and-grade")
    def review_and_grade(
        submission_id: str,
        body: ReviewAndGradeInput,
        idempotency_key: str = Header("", alias="Idempotency-Key"),
    ):
        if not body.markdown.strip():
            raise WebError("EMPTY_DOCUMENT", 422)
        scope = f"review-command:{submission_id}"
        signature = fingerprint({"submissionId": submission_id, **body.model_dump(mode="json")})
        content_bytes = body.markdown.encode("utf-8")
        content_hash = digest(content_bytes)
        staged_files = []

        try:
            with store.transaction() as db:
                prior = store.replay(db, scope, idempotency_key, signature)
                if prior:
                    cmd = store.get(db, prior, "review-command")
                    return JSONResponse(cmd["response"], status_code=202 if cmd["startGrading"] else 200)

                sub = store.get(db, submission_id, "submission")
                if sub["revision"] != body.submissionRevision:
                    raise WebError("STALE_REVISION", 409)
                if not sub.get("active", True):
                    raise WebError("SUBMISSION_NOT_ACTIVE", 409)
                exam = read_exam(store, db, sub["examId"])
                rubric_id = exam.get("rubricRevision")
                if not rubric_id or body.rubricRevisionId != rubric_id:
                    raise WebError("STALE_RUBRIC_REVISION", 409)
                rubric = store.get(db, rubric_id, "rubric-revision")
                if rubric["examId"] != exam["id"] or rubric["hash"] != exam.get("rubricRevisionHash"):
                    raise WebError("RUBRIC_NOT_READY", 409)

                run = store.get(db, body.runId, "run")
                if run["submissionId"] != submission_id:
                    raise WebError("NOT_FOUND", 404)
                restoration = run["restoration"]
                if restoration["status"] != "complete" or jobs.sources(run) != run["sourceFingerprint"]:
                    raise WebError("SOURCE_NOT_READY", 409)
                raw = store.path(restoration["path"]).read_bytes()
                if digest(raw) != restoration["sha256"] or body.sourceHash != restoration["sha256"]:
                    raise WebError("SOURCE_HASH_MISMATCH", 409)
                validate_restoration(json.loads(raw))
                previous_review = run.get("review")
                current_review_rev = previous_review["revision"] if previous_review else 0
                if body.reviewRevision != current_review_rev:
                    raise WebError("STALE_REVISION", 409)

                knowledge_id = None
                knowledge_hash = None
                if body.startGrading and exam["gradingMode"] == "rag":
                    knowledge_id = exam.get("currentKnowledgeSnapshotId")
                    if not exam.get("retrievalReady") or not knowledge_id:
                        raise WebError("KNOWLEDGE_SNAPSHOT_NOT_READY", 409)
                    knowledge = store.get(db, knowledge_id, "knowledge-snapshot")
                    sources = _source_rows(store, db, exam["id"])
                    if (
                        knowledge["examId"] != exam["id"]
                        or knowledge["status"] != "ready"
                        or knowledge["manifestHash"] != exam.get("currentKnowledgeManifestHash")
                        or fingerprint(_manifest(exam["id"], sources, knowledge["manifest"]["config"])) != knowledge["manifestHash"]
                    ):
                        raise WebError("KNOWLEDGE_SNAPSHOT_STALE", 409)
                    knowledge_hash = knowledge["manifestHash"]

                # Reuse current approved snapshot if content is unchanged, otherwise stage atomically.
                reused_snapshot = None
                if sub.get("currentDocumentSnapshotId") and (previous_review or {}).get("approved"):
                    try:
                        existing_doc = store.get(db, sub["currentDocumentSnapshotId"], "document")
                        if (
                            existing_doc.get("submissionId") == submission_id
                            and existing_doc.get("contentHash") == content_hash
                            and digest(store.path(existing_doc["path"]).read_bytes()) == content_hash
                        ):
                            reused_snapshot = existing_doc
                    except WebError:
                        reused_snapshot = None

                now = datetime.now(timezone.utc).isoformat()
                if reused_snapshot is not None:
                    published_snapshot = reused_snapshot
                else:
                    next_review_rev = current_review_rev + 1
                    identity_doc = uid()
                    path = store.path(f"runs/{body.runId}/published/{identity_doc}.md")
                    path.parent.mkdir(parents=True, exist_ok=True)
                    write_bytes_exclusive(path, content_bytes)
                    staged_files.append(path)
                    published_snapshot = {
                        "id": identity_doc,
                        "schemaVersion": 1,
                        "submissionId": submission_id,
                        "runId": body.runId,
                        "sourceKind": "reviewed_restoration",
                        "reviewRevision": next_review_rev,
                        "contentHash": content_hash,
                        "sourceHash": body.sourceHash,
                        "sourceFingerprint": run["sourceFingerprint"],
                        "approvedAt": now,
                        "approvedBy": "local-user",
                        "examRevisionId": exam["revision"],
                        "path": str(path.relative_to(store.root)),
                        "downloadUrl": f"/api/v1/ocr-runs/{body.runId}/exports/{next_review_rev}/document.md",
                    }
                    meta_path = path.with_suffix(".json")
                    write_bytes_exclusive(
                        meta_path,
                        json.dumps(published_snapshot, ensure_ascii=False, indent=2).encode("utf-8"),
                    )
                    staged_files.append(meta_path)
                    store.save(db, "document", published_snapshot)
                    run["review"] = {
                        "revision": next_review_rev,
                        "markdown": body.markdown,
                        "sourceHash": body.sourceHash,
                        "approved": True,
                        "savedAt": now,
                        "actor": "local-user",
                    }
                    store.save(db, "run", run)

                new_revision_number = sub["revision"] + 1
                candidate_answer_set = validate_and_build_answer_set(
                    store,
                    db,
                    submission_id=submission_id,
                    sub=sub,
                    exam=exam,
                    rubric=rubric,
                    document_snapshot_id=published_snapshot["id"],
                    content_hash=content_hash,
                    markdown=body.markdown,
                    based_on_submission_revision=new_revision_number,
                    question_inputs=body.questions,
                )

                answer_set = None
                if sub.get("currentAnswerSetRevisionId"):
                    try:
                        existing_as = store.get(db, sub["currentAnswerSetRevisionId"], "answer-set-revision")
                        if (
                            existing_as["documentSnapshotId"] == published_snapshot["id"]
                            and existing_as["rubricRevisionId"] == rubric["id"]
                            and existing_as["rubricRevisionHash"] == rubric["hash"]
                            and [
                                {"questionId": q["questionId"], "selectorKind": q["selectorKind"], "spans": q["spans"], "noAnswer": q["noAnswer"], "overlapConfirmed": q["overlapConfirmed"]}
                                for q in existing_as["questions"]
                            ]
                            == [
                                {"questionId": q["questionId"], "selectorKind": q["selectorKind"], "spans": q["spans"], "noAnswer": q["noAnswer"], "overlapConfirmed": q["overlapConfirmed"]}
                                for q in candidate_answer_set["questions"]
                            ]
                        ):
                            answer_set = existing_as
                    except WebError:
                        answer_set = None

                if answer_set is None:
                    answer_set = candidate_answer_set
                    store.save(db, "answer-set-revision", answer_set)

                sub.update(
                    currentDocumentSnapshotId=published_snapshot["id"],
                    currentAnswerSetRevisionId=answer_set["id"],
                    answerMap=None,
                    status="OCR_APPROVED",
                    hasUnpublishedChanges=False,
                    revision=new_revision_number,
                    updatedAt=now,
                )
                store.save(db, "submission", sub)
                mark_drafts_clean_for_publish(
                    store,
                    db,
                    submission_id,
                    content_hash=content_hash,
                    snapshot_id=published_snapshot["id"],
                    answer_set_revision_id=answer_set["id"],
                )

                grading_workflow = None
                if body.startGrading:
                    gw_id = uid()
                    grading_workflow = {
                        "id": gw_id,
                        "examId": exam["id"],
                        "submissionId": submission_id,
                        "submissionRevision": new_revision_number,
                        "documentSnapshotId": published_snapshot["id"],
                        "documentContentHash": content_hash,
                        "answerSetRevisionId": answer_set["id"],
                        "answerSetHash": answer_set["hash"],
                        "rubricRevisionId": rubric["id"],
                        "rubricRevisionHash": rubric["hash"],
                        "gradingMode": exam["gradingMode"],
                        "gradingModeRevision": exam["gradingModeRevision"],
                        "knowledgeSnapshotId": knowledge_id,
                        "knowledgeManifestHash": knowledge_hash,
                        "retrievalIds": [],
                        "gradingRunId": None,
                        "status": "queued",
                        "errorCode": None,
                        "createdAt": now,
                        "updatedAt": now,
                    }
                    store.save(db, "grading-workflow", grading_workflow)

                response_payload = {
                    "submission": sub,
                    "snapshot": {k: v for k, v in published_snapshot.items() if k != "path"},
                    "answerSetRevision": answer_set,
                    "gradingWorkflow": grading_workflow,
                }
                cmd_id = uid()
                store.save(
                    db,
                    "review-command",
                    {
                        "id": cmd_id,
                        "examId": exam["id"],
                        "submissionId": submission_id,
                        "startGrading": body.startGrading,
                        "response": response_payload,
                        "createdAt": now,
                    },
                )
                store.claim(db, scope, idempotency_key, signature, cmd_id)
                return JSONResponse(response_payload, status_code=202 if body.startGrading else 200)
        except BaseException:
            for path in staged_files:
                path.unlink(missing_ok=True)
            raise

    return router
