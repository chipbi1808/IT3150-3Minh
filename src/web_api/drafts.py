"""Versioned, unpublished drafts for exam preparation and submission review."""
from datetime import datetime, timezone
import json
import os

from fastapi import APIRouter, Header
from pydantic import BaseModel, ConfigDict, Field

from .exams import read_exam
from .store import WebError, digest, fingerprint, uid


class DraftInput(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    revision: int = Field(ge=0)
    data: dict
    base: dict


def has_unpublished_review_text(store, db, submission):
    """A saved draft with different text must not be graded as the approved snapshot."""
    for kind in ("review-draft", "review-text-draft"):
        # Draft saves create immutable revisions; only the latest is the current
        # draft, as in the draft GET endpoint. Older revisions are history.
        draft = next((item for item in store.list(db, kind)
                      if item["submissionId"] == submission["id"]), None)
        if draft and _draft_blocks_grading(store, db, submission, draft["data"]):
            return True
    return False


def _draft_blocks_grading(store, db, submission, data):
    snapshot_id = submission.get("currentDocumentSnapshotId")
    if "mapping" in data and data.get("dirty", True):
        mapping_id = submission.get("currentAnswerSetRevisionId")
        if mapping_id is None:
            mapping_id = (submission.get("answerMap") or {}).get("id") or "empty"
        if data.get("snapshotId") == snapshot_id and data.get("answerSetRevision") == mapping_id:
            return True
    if "markdown" not in data:
        return False
    markdown = data["markdown"]
    if not isinstance(markdown, str) or not snapshot_id:
        return True
    try:
        document = store.get(db, snapshot_id, "document")
        return digest(markdown.encode("utf-8")) != document["contentHash"]
    except (WebError, KeyError):
        return True


def mark_drafts_clean_for_publish(store, db, submission_id, *, content_hash=None, snapshot_id=None, answer_set_revision_id=None):
    """Align saved drafts when their content matches an explicit publish."""
    if content_hash is not None:
        for item in store.list(db, "review-text-draft"):
            if item["submissionId"] != submission_id:
                continue
            markdown = (item.get("data") or {}).get("markdown")
            if isinstance(markdown, str) and digest(markdown.encode("utf-8")) == content_hash:
                item["data"] = {**item["data"], "dirty": False, "publishedSnapshotId": snapshot_id}
                store.save(db, "review-text-draft", item)
    if answer_set_revision_id is not None:
        for item in store.list(db, "review-draft"):
            if item["submissionId"] != submission_id:
                continue
            data = item.get("data") or {}
            if data.get("dirty", True) and data.get("snapshotId") == snapshot_id:
                item["data"] = {**data, "dirty": False, "answerSetRevision": answer_set_revision_id}
                store.save(db, "review-draft", item)


def _stale_reasons(store, db, kind, identity, base):
    if not isinstance(base, dict) or not base:
        return []
    reasons = []
    if kind == "preparation-draft":
        exam = read_exam(store, db, identity)
        if base.get("rubricRevisionId") is not None and base.get("rubricRevisionId") != exam.get("rubricRevision"):
            reasons.append("RUBRIC_CHANGED")
        if base.get("rubricRevisionHash") is not None and base.get("rubricRevisionHash") != exam.get("rubricRevisionHash"):
            if "RUBRIC_CHANGED" not in reasons:
                reasons.append("RUBRIC_CHANGED")
        return reasons

    submission = store.get(db, identity, "submission")
    exam = read_exam(store, db, submission["examId"])
    if base.get("runId") is not None and base.get("runId") != submission.get("currentRunId"):
        reasons.append("RUN_CHANGED")
    if base.get("documentSnapshotId") is not None and base.get("documentSnapshotId") != submission.get("currentDocumentSnapshotId"):
        reasons.append("DOCUMENT_SNAPSHOT_CHANGED")
    if base.get("documentContentHash") is not None and submission.get("currentDocumentSnapshotId"):
        try:
            doc = store.get(db, submission["currentDocumentSnapshotId"], "document")
            if doc.get("contentHash") != base.get("documentContentHash"):
                reasons.append("DOCUMENT_HASH_CHANGED")
        except WebError:
            reasons.append("DOCUMENT_HASH_CHANGED")
    if base.get("rubricRevisionId") is not None and base.get("rubricRevisionId") != exam.get("rubricRevision"):
        reasons.append("RUBRIC_CHANGED")
    if base.get("rubricRevisionHash") is not None and base.get("rubricRevisionHash") != exam.get("rubricRevisionHash"):
        if "RUBRIC_CHANGED" not in reasons:
            reasons.append("RUBRIC_CHANGED")
    if base.get("answerSetRevisionId") is not None and base.get("answerSetRevisionId") != submission.get("currentAnswerSetRevisionId"):
        reasons.append("ANSWER_SET_CHANGED")
    return reasons


def drafts_router(store):
    router = APIRouter()

    def owner(db, kind, identity):
        if kind == 'preparation-draft':
            read_exam(store, db, identity)
            return {'examId': identity}
        submission = store.get(db, identity, 'submission')
        return {'examId': submission['examId'], 'submissionId': identity}

    def latest(db, kind, identity):
        field = 'examId' if kind == 'preparation-draft' else 'submissionId'
        return next((item for item in store.list(db, kind) if item[field] == identity), None)

    def get(kind, identity):
        with store.transaction() as db:
            scope = owner(db, kind, identity)
            item = latest(db, kind, identity) or {**scope, 'revision': 0, 'data': {}, 'base': {}}
            reasons = _stale_reasons(store, db, kind, identity, item.get('base') or {})
            return {**item, 'baseStale': bool(reasons), 'staleReasons': reasons}

    def put(kind, identity, body, key):
        payload = body.model_dump()
        if len(json.dumps(payload, ensure_ascii=False).encode('utf-8')) > 512 * 1024:
            raise WebError('DRAFT_TOO_LARGE', 413)
        signature = fingerprint(payload)
        intent_scope = f'{kind}:{identity}'
        with store.transaction() as db:
            scope = owner(db, kind, identity)
            existing_id = store.replay(db, intent_scope, key, signature)
            if existing_id:
                item = store.get(db, existing_id, kind)
                reasons = _stale_reasons(store, db, kind, identity, item.get('base') or {})
                return {**item, 'baseStale': bool(reasons), 'staleReasons': reasons}
            if os.environ.get('WORKFLOW_DRAFTS_ENABLED', '1') != '1':
                raise WebError('FEATURE_DISABLED', 503)
            current = latest(db, kind, identity)
            if body.revision != (current['revision'] if current else 0):
                raise WebError('DRAFT_REVISION_STALE', 409)
            item = {
                'id': uid(), **scope, 'revision': body.revision + 1,
                'data': body.data, 'base': body.base,
                'updatedAt': datetime.now(timezone.utc).isoformat(),
            }
            store.save(db, kind, item)
            store.claim(db, intent_scope, key, signature, item['id'])
            reasons = _stale_reasons(store, db, kind, identity, item.get('base') or {})
            return {**item, 'baseStale': bool(reasons), 'staleReasons': reasons}

    def remove(kind, identity):
        field = 'examId' if kind == 'preparation-draft' else 'submissionId'
        with store.transaction() as db:
            owner(db, kind, identity)
            items = [item for item in store.list(db, kind) if item[field] == identity]
            for item in items:
                store.delete(db, item['id'], kind)
            store.delete_intents_for_scopes(db, [f'{kind}:{identity}'])
            return {'deleted': True}

    @router.get('/api/v1/exams/{identity}/preparation-draft')
    def get_preparation(identity: str):
        return get('preparation-draft', identity)

    @router.put('/api/v1/exams/{identity}/preparation-draft')
    def put_preparation(identity: str, body: DraftInput, idempotency_key: str = Header('', alias='Idempotency-Key')):
        return put('preparation-draft', identity, body, idempotency_key)

    @router.delete('/api/v1/exams/{identity}/preparation-draft')
    def delete_preparation(identity: str):
        return remove('preparation-draft', identity)

    @router.get('/api/v1/submissions/{identity}/review-draft')
    def get_review(identity: str):
        return get('review-draft', identity)

    @router.put('/api/v1/submissions/{identity}/review-draft')
    def put_review(identity: str, body: DraftInput, idempotency_key: str = Header('', alias='Idempotency-Key')):
        return put('review-draft', identity, body, idempotency_key)

    @router.delete('/api/v1/submissions/{identity}/review-draft')
    def delete_review(identity: str):
        return remove('review-draft', identity)

    @router.get('/api/v1/submissions/{identity}/review-text-draft')
    def get_review_text(identity: str):
        return get('review-text-draft', identity)

    @router.put('/api/v1/submissions/{identity}/review-text-draft')
    def put_review_text(identity: str, body: DraftInput, idempotency_key: str = Header('', alias='Idempotency-Key')):
        return put('review-text-draft', identity, body, idempotency_key)

    @router.delete('/api/v1/submissions/{identity}/review-text-draft')
    def delete_review_text(identity: str):
        return remove('review-text-draft', identity)

    return router
