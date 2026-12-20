"""Durable admission and controls for submission-processing workflows (U04, U07)."""
from datetime import datetime, timezone
import os
from typing import Literal

from fastapi import APIRouter, Header, Query
from pydantic import BaseModel, ConfigDict, Field

from .store import WebError, fingerprint, uid
from .workflow_processing import (
    MAX_ACTIVE_WORKFLOWS,
    check_workflow_admission,
    submission_input_fingerprint,
)
from .workflow_recovery import WorkflowRetryInput, retry_workflow


class WorkflowInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    revision: int = Field(ge=1)
    stages: list[Literal["ocr", "restoration", "mapping_proposal"]] | None = None


def admit_processing_workflow(store, db, submission_id, body: WorkflowInput, idempotency_key: str, *, batch_id: str | None = None):
    scope = f"processing-workflow:{submission_id}"
    signature = fingerprint(body.model_dump())
    sub = store.get(db, submission_id, "submission")
    prior = store.replay(db, scope, idempotency_key, signature)
    if prior:
        return store.get(db, prior, "processing-workflow"), True
    if os.environ.get("WORKFLOW_AUTOMATION_ENABLED") != "1":
        raise WebError("WORKFLOW_DISABLED", 503)
    if sub["revision"] != body.revision:
        raise WebError("STALE_REVISION", 409)
    if not sub.get("active", True):
        raise WebError("SUBMISSION_NOT_ACTIVE", 409)
    check_workflow_admission(store, db, submission_id)

    identity = uid()
    now = datetime.now(timezone.utc).isoformat()
    workflow = {
        "id": identity,
        "examId": sub["examId"],
        "submissionId": submission_id,
        "submissionRevision": body.revision,
        "batchId": batch_id,
        "stages": body.stages or ["ocr", "restoration"],
        "currentStage": "queued",
        "status": "queued",
        "revision": 0,
        "runId": None,
        "inputFingerprint": submission_input_fingerprint(sub),
        "errorCode": None,
        "attemptLog": [],
        "createdAt": now,
        "updatedAt": now,
    }
    store.save(db, "processing-workflow", workflow)
    store.claim(db, scope, idempotency_key, signature, identity)
    return workflow, False


def workflows_router(store):
    router = APIRouter()

    @router.post("/api/v1/submissions/{submission_id}/processing-workflows", status_code=202)
    def start(
        submission_id: str,
        body: WorkflowInput,
        idempotency_key: str = Header("", alias="Idempotency-Key"),
    ):
        with store.transaction() as db:
            workflow, _ = admit_processing_workflow(store, db, submission_id, body, idempotency_key)
        return {"workflowId": workflow["id"], "pollUrl": f"/api/v1/workflows/{workflow['id']}"}

    @router.get("/api/v1/submissions/{submission_id}/processing-workflows")
    def list_for_submission(
        submission_id: str,
        page: int = Query(1, ge=1),
        page_size: int = Query(20, ge=1, le=100, alias="pageSize"),
    ):
        with store.transaction() as db:
            store.get(db, submission_id, "submission")
            rows = [
                item for item in store.list(db, "processing-workflow")
                if item.get("submissionId") == submission_id
            ]
        start = (page - 1) * page_size
        return {
            "data": rows[start : start + page_size],
            "latest": rows[0] if rows else None,
            "pagination": {"page": page, "pageSize": page_size, "totalItems": len(rows)},
        }

    @router.get("/api/v1/workflows/{identity}")
    def get(identity: str):
        with store.transaction() as db:
            return store.get(db, identity, "processing-workflow")

    @router.post("/api/v1/workflows/{identity}/retry")
    def retry(
        identity: str,
        body: WorkflowRetryInput,
        idempotency_key: str = Header("", alias="Idempotency-Key"),
    ):
        workflow = retry_workflow(store, identity, body, idempotency_key)
        dispatcher = getattr(store, "_dispatcher", None)
        if dispatcher is not None:
            dispatcher.clear_paused_stage("ocr")
            dispatcher.clear_paused_stage("restoration")
        return workflow

    @router.post("/api/v1/workflows/{identity}/{action}")
    def control(identity: str, action: str):
        transitions = {
            "pause": ("queued", "paused"),
            "resume": ("paused", "queued"),
            "cancel": (("queued", "paused", "failed", "unknown_outcome"), "cancelled"),
        }
        if action not in transitions:
            raise WebError("NOT_FOUND", 404)
        source, target = transitions[action]
        allowed = (source,) if isinstance(source, str) else source
        with store.transaction() as db:
            item = store.get(db, identity, "processing-workflow")
            if item["status"] == target:
                return item
            if item["status"] not in allowed:
                raise WebError("WORKFLOW_STATE_CONFLICT", 409)
            item["status"] = target
            item["revision"] = item.get("revision", 0) + 1
            item["updatedAt"] = datetime.now(timezone.utc).isoformat()
            store.save(db, "processing-workflow", item)
            return item

    return router
