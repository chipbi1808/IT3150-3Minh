"""Batch admission, live summary and controls across submissions in an exam (U08)."""
from datetime import datetime, timezone
import os
from typing import Literal

from fastapi import APIRouter, Header, Query
from pydantic import BaseModel, ConfigDict, Field

from .exams import read_exam
from .store import WebError, fingerprint, uid
from .workflows import WorkflowInput, admit_processing_workflow


class BatchInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    submissionIds: list[str] = Field(default_factory=list, max_length=500)
    selectAllEligible: bool = False
    stages: list[Literal["ocr", "restoration", "mapping_proposal"]] | None = None
    skipApproved: bool = True


def _hydrate_batch(store, db, batch):
    items = []
    counts = {
        "total": len(batch["items"]),
        "queued": 0,
        "running": 0,
        "paused": 0,
        "needsReview": 0,
        "failed": 0,
        "unknownOutcome": 0,
        "cancelled": 0,
        "skipped": 0,
        "rejected": 0,
    }
    status_map = {
        "queued": "queued",
        "running": "running",
        "paused": "paused",
        "needs_review": "needsReview",
        "failed": "failed",
        "unknown_outcome": "unknownOutcome",
        "cancelled": "cancelled",
    }
    for entry in batch["items"]:
        enriched = dict(entry)
        wf_id = entry.get("workflowId")
        if wf_id:
            try:
                wf = store.get(db, wf_id, "processing-workflow")
                enriched["workflowStatus"] = wf["status"]
                enriched["errorCode"] = wf.get("errorCode")
                enriched["runId"] = wf.get("runId")
                bucket = status_map.get(wf["status"])
                if bucket:
                    counts[bucket] += 1
            except WebError:
                enriched["workflowStatus"] = "missing"
        elif entry["outcome"] == "skipped":
            counts["skipped"] += 1
        elif entry["outcome"] == "rejected":
            counts["rejected"] += 1
        items.append(enriched)
    return {**batch, "items": items, "summary": counts}


def workflow_batches_router(store):
    router = APIRouter()

    @router.post("/api/v1/exams/{exam_id}/processing-batches", status_code=202)
    def create_batch(
        exam_id: str,
        body: BatchInput,
        idempotency_key: str = Header("", alias="Idempotency-Key"),
    ):
        scope = f"batch:{exam_id}"
        signature = fingerprint({"examId": exam_id, **body.model_dump()})
        with store.transaction() as db:
            read_exam(store, db, exam_id)
            prior = store.replay(db, scope, idempotency_key, signature)
            if prior:
                batch = store.get(db, prior, "processing-batch")
                return {"batch": _hydrate_batch(store, db, batch), "pollUrl": f"/api/v1/processing-batches/{batch['id']}"}
            if os.environ.get("WORKFLOW_AUTOMATION_ENABLED") != "1" or os.environ.get("WORKFLOW_BATCH_ENABLED", "1") != "1":
                raise WebError("WORKFLOW_DISABLED", 503)

            target_ids = list(dict.fromkeys(body.submissionIds))
            if body.selectAllEligible and not target_ids:
                target_ids = [
                    sub["id"]
                    for sub in reversed(store.list(db, "submission"))
                    if sub.get("examId") == exam_id and sub.get("active", True)
                ][:500]

            if not target_ids:
                raise WebError("BATCH_EMPTY", 422)

            batch_id = uid()
            items = []
            admitted_count = 0
            queue_full_hit = False
            for sub_id in target_ids:
                try:
                    sub = store.get(db, sub_id, "submission")
                except WebError:
                    items.append({"submissionId": sub_id, "outcome": "rejected", "reasonCode": "NOT_FOUND", "workflowId": None})
                    continue
                if sub.get("examId") != exam_id:
                    items.append({"submissionId": sub_id, "outcome": "rejected", "reasonCode": "NOT_IN_EXAM", "workflowId": None})
                    continue
                if not sub.get("active", True):
                    items.append({"submissionId": sub_id, "outcome": "rejected", "reasonCode": "SUBMISSION_NOT_ACTIVE", "workflowId": None})
                    continue
                if body.skipApproved and sub.get("status") == "OCR_APPROVED" and not sub.get("hasUnpublishedChanges"):
                    items.append({"submissionId": sub_id, "outcome": "skipped", "reasonCode": "ALREADY_APPROVED", "workflowId": None})
                    continue

                active_existing = next(
                    (
                        item for item in store.list(db, "processing-workflow")
                        if item.get("submissionId") == sub_id and item["status"] in ("queued", "running", "paused")
                    ),
                    None,
                )
                if active_existing is not None:
                    items.append({"submissionId": sub_id, "outcome": "reused", "reasonCode": None, "workflowId": active_existing["id"]})
                    admitted_count += 1
                    continue

                try:
                    wf, _ = admit_processing_workflow(
                        store,
                        db,
                        sub_id,
                        WorkflowInput(revision=sub["revision"], stages=body.stages),
                        f"batch:{batch_id}:{sub_id}",
                        batch_id=batch_id,
                    )
                    items.append({"submissionId": sub_id, "outcome": "admitted", "reasonCode": None, "workflowId": wf["id"]})
                    admitted_count += 1
                except WebError as exc:
                    if exc.code == "WORKFLOW_QUEUE_FULL":
                        queue_full_hit = True
                    items.append({"submissionId": sub_id, "outcome": "rejected", "reasonCode": exc.code, "workflowId": None})

            if admitted_count == 0 and queue_full_hit:
                raise WebError("WORKFLOW_QUEUE_FULL", 409)

            now = datetime.now(timezone.utc).isoformat()
            batch = {
                "id": batch_id,
                "examId": exam_id,
                "submissionIds": target_ids,
                "stages": body.stages or ["ocr", "restoration"],
                "skipApproved": body.skipApproved,
                "items": items,
                "createdAt": now,
                "updatedAt": now,
            }
            store.save(db, "processing-batch", batch)
            store.claim(db, scope, idempotency_key, signature, batch_id)
            return {"batch": _hydrate_batch(store, db, batch), "pollUrl": f"/api/v1/processing-batches/{batch_id}"}

    @router.get("/api/v1/exams/{exam_id}/processing-batches")
    def list_batches(
        exam_id: str,
        page: int = Query(1, ge=1),
        page_size: int = Query(20, ge=1, le=100, alias="pageSize"),
    ):
        with store.transaction() as db:
            read_exam(store, db, exam_id)
            rows = [
                _hydrate_batch(store, db, item)
                for item in store.list(db, "processing-batch")
                if item.get("examId") == exam_id
            ]
        start = (page - 1) * page_size
        return {
            "data": rows[start : start + page_size],
            "pagination": {"page": page, "pageSize": page_size, "totalItems": len(rows)},
        }

    @router.get("/api/v1/processing-batches/{batch_id}")
    def get_batch(batch_id: str):
        with store.transaction() as db:
            batch = store.get(db, batch_id, "processing-batch")
            return _hydrate_batch(store, db, batch)

    @router.post("/api/v1/processing-batches/{batch_id}/{action}")
    def control_batch(batch_id: str, action: str):
        transitions = {
            "pause": (("queued",), "paused"),
            "resume": (("paused",), "queued"),
            "cancel": (("queued", "paused", "failed", "unknown_outcome"), "cancelled"),
        }
        if action not in transitions:
            raise WebError("NOT_FOUND", 404)
        allowed, target = transitions[action]
        now = datetime.now(timezone.utc).isoformat()
        with store.transaction() as db:
            batch = store.get(db, batch_id, "processing-batch")
            for entry in batch["items"]:
                wf_id = entry.get("workflowId")
                if not wf_id:
                    continue
                try:
                    wf = store.get(db, wf_id, "processing-workflow")
                except WebError:
                    continue
                if wf["status"] in allowed:
                    wf["status"] = target
                    wf["revision"] = wf.get("revision", 0) + 1
                    wf["updatedAt"] = now
                    store.save(db, "processing-workflow", wf)
            batch["updatedAt"] = now
            store.save(db, "processing-batch", batch)
            return _hydrate_batch(store, db, batch)

    return router
