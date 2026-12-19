"""Exam-wide submission search, filter, stable pagination, next-item and summary (U16)."""

from fastapi import APIRouter, Query

from .exams import read_exam
from .grading_freshness import is_stale as _run_is_stale, result_fingerprint
from .store import WebError


def _latest_by_submission(rows, field="submissionId"):
    result = {}
    for row in rows:
        sid = row.get(field)
        if sid and sid not in result:
            result[sid] = row
    return result


def _current_finalizations_by_submission(store, db, exam_id: str, subs, runs_by_id: dict) -> dict:
    fins_by_id = {
        fin["id"]: fin
        for fin in store.list(db, "grade-finalization")
        if fin.get("examId") == exam_id
    }
    current = {}
    for sub in subs:
        fin_id = sub.get("currentFinalizationId")
        fin = fins_by_id.get(fin_id) if fin_id else None
        if fin is None or fin.get("submissionId") != sub["id"]:
            continue
        gr = runs_by_id.get(fin.get("gradingRunId"))
        if (
            gr is None
            or result_fingerprint(gr) != fin.get("runOutputFingerprint")
            or _run_is_stale(store, db, gr)
        ):
            continue
        current[sub["id"]] = fin
    return current


def _is_submission_finalized(sub, finalizations_by_sub):
    fin_id = sub.get("currentFinalizationId")
    if not fin_id:
        return False
    fin = finalizations_by_sub.get(sub["id"])
    return bool(fin and fin["id"] == fin_id)


def _needs_attention(sub, proc_by_sub, grade_wf_by_sub, grading_by_sub):
    if sub.get("status") == "OCR_PARTIAL":
        return True
    pw = proc_by_sub.get(sub["id"])
    if pw and pw.get("status") in ("failed", "unknown_outcome"):
        return True
    gw = grade_wf_by_sub.get(sub["id"])
    if gw and gw.get("status") in ("approved_grading_failed", "approved_grading_unknown", "stale"):
        return True
    gr = grading_by_sub.get(sub["id"])
    if gr and gr.get("status") in ("partial", "failed", "unknown_outcome", "interrupted"):
        return True
    return False


def _matches_workflow_filter(
    sub,
    workflow_filter: str,
    proc_by_sub: dict,
    grade_wf_by_sub: dict,
    grading_by_sub: dict,
    fin_by_sub: dict,
) -> bool:
    if not workflow_filter or workflow_filter == "all":
        return True
    finalized = _is_submission_finalized(sub, fin_by_sub)
    if workflow_filter == "finalized":
        return finalized
    if workflow_filter == "needs_action":
        return not finalized
    if workflow_filter == "needs_ocr_review":
        return sub.get("status") in ("UPLOADED", "OCR_PROCESSING", "OCR_PARTIAL", "OCR_NEEDS_REVIEW")
    if workflow_filter == "ready_to_grade":
        return sub.get("status") == "OCR_APPROVED" and not finalized
    if workflow_filter == "needs_attention":
        return _needs_attention(sub, proc_by_sub, grade_wf_by_sub, grading_by_sub)
    if workflow_filter == "needs_finalization":
        gr = grading_by_sub.get(sub["id"])
        return bool(gr and gr.get("status") in ("complete", "partial") and not finalized)
    return True


def submission_queries_router(store):
    router = APIRouter()

    @router.get("/api/v1/exams/{exam_id}/submissions")
    def list_submissions(
        exam_id: str,
        page: int = Query(1, ge=1),
        pageSize: int = Query(20, ge=1, le=100),
        search: str = Query("", max_length=160),
        status: str = Query("", max_length=80),
        workflowFilter: str = Query("all", max_length=80),
        afterSubmissionId: str = Query("", max_length=80),
        sort: str = Query("student_asc", max_length=40),
    ):
        with store.transaction() as db:
            read_exam(store, db, exam_id)
            exam_subs = [
                row
                for row in store.list(db, "submission")
                if row.get("examId") == exam_id and row.get("active", True)
            ]
            exam_runs = [
                gr for gr in store.list(db, "grading-run")
                if gr.get("examId") == exam_id
            ]
            runs_by_id = {gr["id"]: gr for gr in exam_runs}
            proc_by_sub = _latest_by_submission(store.list(db, "processing-workflow"))
            grade_wf_by_sub = _latest_by_submission(store.list(db, "grading-workflow"))
            grading_by_sub = _latest_by_submission(exam_runs)
            fin_by_sub = _current_finalizations_by_submission(store, db, exam_id, exam_subs, runs_by_id)

            term = search.strip().casefold()
            rows = [
                row
                for row in exam_subs
                if (
                    not term
                    or term in row.get("studentId", "").casefold()
                    or term in row.get("studentName", "").casefold()
                )
                and (not status or row.get("status") == status)
                and _matches_workflow_filter(
                    row,
                    workflowFilter,
                    proc_by_sub,
                    grade_wf_by_sub,
                    grading_by_sub,
                    fin_by_sub,
                )
            ]

        if sort == "created_desc":
            rows.sort(key=lambda r: (r.get("createdAt", ""), r.get("id", "")), reverse=True)
        else:
            rows.sort(key=lambda r: (r.get("studentId", ""), r.get("id", "")))

        next_id = None
        if afterSubmissionId:
            idx = next((i for i, r in enumerate(rows) if r["id"] == afterSubmissionId), -1)
            if idx >= 0 and idx + 1 < len(rows):
                next_id = rows[idx + 1]["id"]
            elif idx == -1 and rows:
                next_id = rows[0]["id"]

        return {
            "data": rows[(page - 1) * pageSize : page * pageSize],
            "pagination": {"page": page, "pageSize": pageSize, "totalItems": len(rows)},
            "nextSubmissionId": next_id,
        }

    @router.get("/api/v1/exams/{exam_id}/workflow-summary")
    def workflow_summary(exam_id: str):
        with store.transaction() as db:
            read_exam(store, db, exam_id)
            subs = [
                row for row in store.list(db, "submission")
                if row.get("examId") == exam_id and row.get("active", True)
            ]
            subs.sort(key=lambda r: (r.get("studentId", ""), r.get("id", "")))
            exam_runs = [
                gr for gr in store.list(db, "grading-run")
                if gr.get("examId") == exam_id
            ]
            runs_by_id = {gr["id"]: gr for gr in exam_runs}
            proc_by_sub = _latest_by_submission(store.list(db, "processing-workflow"))
            grade_wf_by_sub = _latest_by_submission(store.list(db, "grading-workflow"))
            grading_by_sub = _latest_by_submission(exam_runs)
            fin_by_sub = _current_finalizations_by_submission(store, db, exam_id, subs, runs_by_id)

            active_workflows = sum(
                1 for item in store.list(db, "processing-workflow")
                if item.get("examId") == exam_id and item.get("status") in ("queued", "running", "paused")
            ) + sum(
                1 for item in store.list(db, "grading-workflow")
                if item.get("examId") == exam_id and item.get("status") in ("queued", "running")
            )
            active_batches = 0
            for batch in store.list(db, "processing-batch"):
                if batch.get("examId") != exam_id:
                    continue
                if any(
                    (proc_by_sub.get(entry["submissionId"]) or {}).get("status") in ("queued", "running", "paused")
                    for entry in batch.get("items", [])
                    if entry.get("workflowId")
                ):
                    active_batches += 1

        counts = {
            "examId": exam_id,
            "totalSubmissions": len(subs),
            "uploaded": 0,
            "processing": 0,
            "ocrNeedsReview": 0,
            "ocrApproved": 0,
            "gradingRunning": 0,
            "readyToFinalize": 0,
            "finalized": 0,
            "needsAttention": 0,
            "activeWorkflows": active_workflows,
            "activeBatches": active_batches,
            "nextActionSubmissionId": None,
        }
        for sub in subs:
            st = sub.get("status", "UPLOADED")
            if st == "UPLOADED":
                counts["uploaded"] += 1
            elif st == "OCR_PROCESSING":
                counts["processing"] += 1
            elif st in ("OCR_NEEDS_REVIEW", "OCR_PARTIAL"):
                counts["ocrNeedsReview"] += 1
            elif st == "OCR_APPROVED":
                counts["ocrApproved"] += 1

            gw = grade_wf_by_sub.get(sub["id"])
            gr = grading_by_sub.get(sub["id"])
            if (gw and gw.get("status") in ("queued", "running")) or (gr and gr.get("status") == "running"):
                counts["gradingRunning"] += 1

            finalized = _is_submission_finalized(sub, fin_by_sub)
            if finalized:
                counts["finalized"] += 1
            elif gr and gr.get("status") in ("complete", "partial"):
                counts["readyToFinalize"] += 1

            if _needs_attention(sub, proc_by_sub, grade_wf_by_sub, grading_by_sub):
                counts["needsAttention"] += 1

            if counts["nextActionSubmissionId"] is None and not finalized:
                counts["nextActionSubmissionId"] = sub["id"]
        return counts

    return router
