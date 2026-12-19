"""Crash reconciliation, explicit retry and attempt history for workflows (U07)."""

from datetime import datetime, timezone
from pydantic import BaseModel, ConfigDict, Field

from .store import WebError, fingerprint
from .workflow_processing import check_workflow_admission


class WorkflowRetryInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    revision: int | None = Field(default=None, ge=0)
    retryUnknown: bool = False


def reconcile_workflows_on_startup(store, db):
    """Mark any workflow left in running state across a crash as unknown_outcome."""
    now = datetime.now(timezone.utc).isoformat()
    for item in store.list(db, "processing-workflow"):
        if item.get("status") != "running":
            continue
        run_id = item.get("runId")
        error_code = "PROCESS_INTERRUPTED"
        if run_id:
            try:
                run = store.get(db, run_id, "run")
                if run.get("restoration", {}).get("status") == "complete":
                    item["status"] = "needs_review"
                    item["errorCode"] = None
                    item["currentStage"] = "complete"
                    item["updatedAt"] = now
                    store.save(db, "processing-workflow", item)
                    continue
                error_code = run.get("job", {}).get("errorCode") or "PROCESS_INTERRUPTED"
            except WebError:
                pass
        item["status"] = "unknown_outcome"
        item["errorCode"] = error_code
        item["updatedAt"] = now
        log = list(item.get("attemptLog") or [])
        log.append(
            {
                "attempt": len(log) + 1,
                "stage": item.get("currentStage") or "dispatch",
                "status": "unknown_outcome",
                "errorCode": error_code,
                "runId": run_id,
                "recordedAt": now,
            }
        )
        item["attemptLog"] = log
        store.save(db, "processing-workflow", item)


def retry_workflow(store, workflow_id, body: WorkflowRetryInput, idempotency_key: str):
    scope = f"workflow-retry:{workflow_id}"
    signature = fingerprint({"workflowId": workflow_id, "body": body.model_dump()})
    with store.transaction() as db:
        prior = store.replay(db, scope, idempotency_key, signature)
        if prior:
            return store.get(db, prior, "processing-workflow")
        item = store.get(db, workflow_id, "processing-workflow")
        if body.revision is not None and item.get("revision", 0) != body.revision:
            raise WebError("STALE_REVISION", 409)
        if item["status"] not in ("failed", "unknown_outcome", "cancelled"):
            raise WebError("WORKFLOW_STATE_CONFLICT", 409)
        if item["status"] == "unknown_outcome" and not body.retryUnknown:
            raise WebError("EXPLICIT_RETRY_REQUIRED", 409)
        check_workflow_admission(store, db, item["submissionId"], exclude_workflow_id=workflow_id)
        now = datetime.now(timezone.utc).isoformat()
        log = list(item.get("attemptLog") or [])
        log.append(
            {
                "attempt": len(log) + 1,
                "stage": "explicit_retry",
                "status": "queued",
                "previousStatus": item["status"],
                "previousErrorCode": item.get("errorCode"),
                "runId": item.get("runId"),
                "recordedAt": now,
            }
        )
        item["status"] = "queued"
        item["errorCode"] = None
        item["attemptLog"] = log
        item["revision"] = item.get("revision", 0) + 1
        item["updatedAt"] = now
        store.save(db, "processing-workflow", item)
        store.claim(db, scope, idempotency_key, signature, workflow_id)
        return item
