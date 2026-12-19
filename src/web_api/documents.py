"""Human review and immutable approved Markdown snapshots."""

from datetime import datetime, timezone
import json
from fastapi import APIRouter
from fastapi.responses import Response
from src.contracts.io import write_bytes_exclusive
from src.llm_correction.restoration import validate_restoration
from .drafts import mark_drafts_clean_for_publish
from .dto import ReviewInput, AnswerMapInput
from .exams import read_exam
from .store import WebError, digest, uid


def documents_router(store, jobs):
    router = APIRouter()

    def snapshot(db, identity):
        value = store.get(db, identity, "document")
        raw = store.path(value["path"]).read_bytes()
        if digest(raw) != value["contentHash"]:
            raise WebError("DOCUMENT_HASH_MISMATCH", 409)
        return {**value, "markdown": raw.decode("utf-8")}

    @router.get("/api/v1/documents/{identity}")
    def document(identity: str):
        with store.transaction() as db:
            value = snapshot(db, identity)
            return {
                **value,
                "answerMaps": [
                    mapping
                    for mapping in store.list(db, "answer-map")
                    if mapping["documentSnapshotId"] == identity
                ],
            }

    @router.put("/api/v1/ocr-runs/{identity}/document-review")
    def review(identity: str, body: ReviewInput):
        if not body.markdown.strip():
            raise WebError("EMPTY_DOCUMENT", 422)
        with store.transaction() as db:
            run = store.get(db, identity, "run")
            restoration = run["restoration"]
            if (
                restoration["status"] != "complete"
                or jobs.sources(run) != run["sourceFingerprint"]
            ):
                raise WebError("SOURCE_NOT_READY", 409)
            raw = store.path(restoration["path"]).read_bytes()
            if (
                digest(raw) != restoration["sha256"]
                or body.sourceHash != restoration["sha256"]
            ):
                raise WebError("SOURCE_HASH_MISMATCH", 409)
            validate_restoration(json.loads(raw))
            previous = run.get("review")
            revision = previous["revision"] if previous else 0
            if body.revision != revision:
                raise WebError("STALE_REVISION", 409)
            revision += 1
            now = datetime.now(timezone.utc).isoformat()
            reviewed = {
                "revision": revision,
                "markdown": body.markdown,
                "sourceHash": body.sourceHash,
                "approved": body.approved,
                "savedAt": now,
                "actor": "local-user",
            }
            sub = store.get(db, run["submissionId"], "submission")
            exam = read_exam(store, db, sub["examId"])
            published = None
            if body.approved:
                identity_doc = uid()
                path = store.path(f"runs/{identity}/published/{identity_doc}.md")
                path.parent.mkdir(parents=True, exist_ok=True)
                content = body.markdown.encode("utf-8")
                write_bytes_exclusive(path, content)
                published = {
                    "id": identity_doc,
                    "schemaVersion": 1,
                    "submissionId": sub["id"],
                    "runId": identity,
                    "sourceKind": "reviewed_restoration",
                    "reviewRevision": revision,
                    "contentHash": digest(content),
                    "sourceHash": body.sourceHash,
                    "sourceFingerprint": run["sourceFingerprint"],
                    "approvedAt": now,
                    "approvedBy": "local-user",
                    "examRevisionId": exam["revision"],
                    "path": str(path.relative_to(store.root)),
                    "downloadUrl": f"/api/v1/ocr-runs/{identity}/exports/{revision}/document.md",
                }
                write_bytes_exclusive(
                    path.with_suffix(".json"),
                    json.dumps(published, ensure_ascii=False, indent=2).encode(),
                )
                store.save(db, "document", published)
                sub.update(
                    currentDocumentSnapshotId=identity_doc,
                    currentAnswerSetRevisionId=None,
                    answerMap=None,
                    status="OCR_APPROVED",
                )
                mark_drafts_clean_for_publish(
                    store,
                    db,
                    sub["id"],
                    content_hash=published["contentHash"],
                    snapshot_id=identity_doc,
                )
            else:
                sub["status"] = "OCR_NEEDS_REVIEW"
            sub.update(
                revision=sub["revision"] + 1, hasUnpublishedChanges=not body.approved
            )
            run["review"] = reviewed
            store.save(db, "submission", sub)
            store.save(db, "run", run)
            return {"review": reviewed, "snapshot": published}

    @router.get("/api/v1/ocr-runs/{identity}/exports/{revision}/document.md")
    def export(identity: str, revision: int):
        with store.transaction() as db:
            found = next(
                (
                    d
                    for d in store.list(db, "document")
                    if d["runId"] == identity and d["reviewRevision"] == revision
                ),
                None,
            )
            if not found:
                raise WebError("NOT_FOUND", 404)
            value = snapshot(db, found["id"])
        return Response(
            value["markdown"].encode("utf-8"),
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="document.md"'},
        )

    @router.put("/api/v1/submissions/{identity}/answer-map")
    def answer_map(identity: str, body: AnswerMapInput):
        with store.transaction() as db:
            sub = store.get(db, identity, "submission")
            if (
                sub["revision"] != body.revision
                or sub["currentDocumentSnapshotId"] != body.documentSnapshotId
            ):
                raise WebError("STALE_REVISION", 409)
            value = snapshot(db, body.documentSnapshotId)
            if (
                value["submissionId"] != identity
                or value["contentHash"] != body.contentHash
            ):
                raise WebError("DOCUMENT_HASH_MISMATCH", 409)
            exam = read_exam(store, db, sub["examId"])
            if body.questionId not in {q["id"] for q in exam["questions"]}:
                raise WebError("QUESTION_NOT_IN_EXAM", 422)
            sub["answerMap"] = {
                "id": uid(),
                "documentSnapshotId": value["id"],
                "contentHash": value["contentHash"],
                "questionId": body.questionId,
                "examRevisionId": exam["revision"],
                "selectorKind": "whole_document",
            }
            sub["answerMap"].update(
                revision=sub["revision"] + 1,
                savedAt=datetime.now(timezone.utc).isoformat(),
            )
            # A legacy whole-document mapping supersedes the current span-based answer set;
            # the immutable answer-set revision remains in history.
            sub["currentAnswerSetRevisionId"] = None
            store.save(db, "answer-map", sub["answerMap"])
            sub["revision"] += 1
            store.save(db, "submission", sub)
            return sub

    return router
