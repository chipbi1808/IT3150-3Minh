"""Processing workflow stage progression and artifact reuse (U06)."""

from datetime import datetime, timezone

from .dto import RunInput
from .mapping_proposals import MappingProposalInput, create_mapping_proposal
from .store import WebError, fingerprint

MAX_ACTIVE_WORKFLOWS = 200
ACTIVE_WORKFLOW_STATUSES = ("queued", "running", "paused")


def check_workflow_admission(store, db, submission_id, *, exclude_workflow_id=None):
    """Enforce per-submission uniqueness and bounded active queue capacity."""
    active = [
        item
        for item in store.list(db, "processing-workflow")
        if item.get("status") in ACTIVE_WORKFLOW_STATUSES
        and item.get("id") != exclude_workflow_id
    ]
    if any(item.get("submissionId") == submission_id for item in active):
        raise WebError("WORKFLOW_ALREADY_ACTIVE", 409)
    if len(active) >= MAX_ACTIVE_WORKFLOWS:
        raise WebError("WORKFLOW_QUEUE_FULL", 409)


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def submission_input_fingerprint(submission):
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


def find_reusable_run(store, db, submission, input_fp):
    candidate_ids = []
    if submission.get("currentRunId"):
        candidate_ids.append(submission["currentRunId"])
    for run in store.list(db, "run"):
        if run.get("submissionId") == submission["id"] and run["id"] not in candidate_ids:
            candidate_ids.append(run["id"])
    for run_id in candidate_ids:
        try:
            run = store.get(db, run_id, "run")
        except WebError:
            continue
        if run.get("captureStatus") != "complete":
            continue
        if (run.get("restoration") or {}).get("status") != "complete":
            continue
        # Ensure current submission pages still match this completed run.
        if run.get("_inputFingerprint") == input_fp or submission_input_fingerprint(submission) == input_fp:
            if run.get("_inputFingerprint") in (None, input_fp):
                return run["id"]
    return None


def record_attempt(workflow, *, stage, status, error_code=None, run_id=None):
    log = list(workflow.get("attemptLog") or [])
    log.append(
        {
            "attempt": len(log) + 1,
            "stage": stage,
            "status": status,
            "errorCode": error_code,
            "runId": run_id,
            "recordedAt": now_iso(),
        }
    )
    workflow["attemptLog"] = log


def advance_processing_workflow(store, jobs, workflow_id):
    with store.transaction() as db:
        item = store.get(db, workflow_id, "processing-workflow")
        if item["status"] in ("paused", "cancelled", "needs_review", "failed", "unknown_outcome"):
            return None
        try:
            sub = store.get(db, item["submissionId"], "submission")
        except WebError:
            sub = None
        input_fp = item.get("inputFingerprint") or (submission_input_fingerprint(sub) if sub else None)
        run_id = item.get("runId")
        run = store.get(db, run_id, "run") if run_id else None

        if run is None and sub is not None and input_fp is not None:
            reusable = find_reusable_run(store, db, sub, input_fp)
            if reusable:
                item["runId"] = reusable
                item["currentStage"] = "complete"
                item["status"] = "needs_review"
                item["errorCode"] = None
                item["updatedAt"] = now_iso()
                record_attempt(item, stage="reuse", status="complete", run_id=reusable)
                store.save(db, "processing-workflow", item)
                return None

        attempt_num = len(item.get("attemptLog") or []) + 1
        sub_revision = sub["revision"] if sub is not None else item["submissionRevision"]

    try:
        if run is None:
            run_id = jobs.start(
                item["submissionId"],
                RunInput(revision=sub_revision, autoRestore=True),
                f"workflow:{workflow_id}:attempt:{attempt_num}:start",
            )
            with store.transaction() as db:
                current = store.get(db, workflow_id, "processing-workflow")
                current["runId"] = run_id
                current["currentStage"] = "ocr"
                current["updatedAt"] = now_iso()
                run_obj = store.get(db, run_id, "run")
                run_obj["_inputFingerprint"] = input_fp
                store.save(db, "run", run_obj)
                store.save(db, "processing-workflow", current)
        elif run["job"]["status"] != "running":
            if run["captureStatus"] != "complete":
                jobs.continue_run(
                    run_id,
                    RunInput(revision=run["revision"], retryFailed=True),
                    f"workflow:{workflow_id}:attempt:{attempt_num}:ocr",
                    "ocr",
                )
            elif (run.get("restoration") or {}).get("status") in ("not_started", "failed", "unknown_outcome"):
                jobs.continue_run(
                    run_id,
                    RunInput(revision=run["revision"], retryInterrupted=True),
                    f"workflow:{workflow_id}:attempt:{attempt_num}:restore",
                    "restoration",
                )

        with store.transaction() as db:
            run = store.get(db, run_id, "run")
            if run["job"]["status"] == "running":
                return None
            if run["restoration"]["status"] == "complete":
                state, error, stage = "needs_review", None, "complete"
            elif run["restoration"]["status"] == "unknown_outcome" or run["job"]["status"] == "interrupted":
                state, error, stage = "unknown_outcome", run["job"].get("errorCode"), run["job"].get("type", "restoration")
            else:
                state, error, stage = "failed", run["job"].get("errorCode") or "OCR_PARTIAL", run["job"].get("type", "ocr")
    except (WebError, ValueError) as cause:
        if isinstance(cause, WebError) and cause.code == "JOB_BUSY":
            with store.transaction() as db:
                current = store.get(db, workflow_id, "processing-workflow")
                current["status"] = "queued"
                current["errorCode"] = None
                current["updatedAt"] = now_iso()
                store.save(db, "processing-workflow", current)
            return None
        state = "failed"
        error = cause.code if isinstance(cause, WebError) else "OCR_NOT_CONFIGURED"
        stage = (
            "restoration"
            if error in ("CORRECTION_NOT_CONFIGURED", "LLM_NOT_CONFIGURED")
            or (run is not None and run.get("captureStatus") == "complete")
            else "ocr"
        )

    with store.transaction() as db:
        try:
            current = store.get(db, workflow_id, "processing-workflow")
        except WebError:
            return None
        current["status"] = state
        current["errorCode"] = error
        current["currentStage"] = stage
        current["updatedAt"] = now_iso()
        record_attempt(current, stage=stage, status=state, error_code=error, run_id=run_id)
        store.save(db, "processing-workflow", current)
        want_proposal = state == "needs_review" and "mapping_proposal" in (current.get("stages") or [])
        sub_id_for_prop = current["submissionId"]

    if want_proposal:
        try:
            create_mapping_proposal(
                store,
                sub_id_for_prop,
                MappingProposalInput(runId=run_id, useLlm=False),
                f"workflow-map:{workflow_id}:{run_id}",
            )
        except WebError:
            # Missing rubric or disabled proposal feature must never block review readiness.
            pass
    return error
