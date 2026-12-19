"""Exam gradebook aggregation and CSV export from non-stale finalizations (U25)."""

import csv
from decimal import Decimal, InvalidOperation
import io

from fastapi import APIRouter, Query
from fastapi.responses import Response

from .exams import read_exam
from .grading_freshness import is_stale as _run_is_stale, result_fingerprint
from .store import WebError

FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _safe_csv_cell(value: object) -> str:
    text = "" if value is None else str(value)
    if text and text[0] in FORMULA_PREFIXES:
        return "'" + text
    return text


def _latest_by_submission(rows: list[dict]) -> dict[str, dict]:
    result: dict[str, dict] = {}
    for row in rows:
        sid = row.get("submissionId")
        if sid and sid not in result:
            result[sid] = row
    return result


def _latest_ai_score(gr: dict | None) -> str | None:
    if not gr or gr.get("status") not in ("complete", "partial"):
        return None
    total = Decimal("0")
    any_score = False
    for q in gr.get("questions", []):
        res = q.get("result") or {}
        score_text = res.get("totalScore")
        if score_text is None:
            continue
        try:
            total += Decimal(str(score_text))
            any_score = True
        except (InvalidOperation, ValueError):
            continue
    return format(total.normalize(), "f") if any_score else None


def build_gradebook(
    store,
    db,
    exam_id: str,
    *,
    search: str = "",
    workflow_filter: str = "all",
    page: int = 1,
    page_size: int = 100,
) -> dict:
    exam = read_exam(store, db, exam_id)
    passing_score = Decimal(str(exam.get("passingScore", 0)))
    max_score = exam.get("maxScore", 10)
    subs = [
        row for row in store.list(db, "submission")
        if row.get("examId") == exam_id and row.get("active", True)
    ]
    subs.sort(key=lambda r: (r.get("studentId", ""), r.get("id", "")))

    fins_by_id = {
        fin["id"]: fin
        for fin in store.list(db, "grade-finalization")
        if fin.get("examId") == exam_id
    }
    runs_by_id = {
        gr["id"]: gr
        for gr in store.list(db, "grading-run")
        if gr.get("examId") == exam_id
    }
    latest_gr_by_sub = _latest_by_submission(
        [gr for gr in store.list(db, "grading-run") if gr.get("examId") == exam_id]
    )

    all_entries: list[dict] = []
    finalized_scores: list[Decimal] = []
    pass_count = 0
    stale_count = 0

    for sub in subs:
        sid = sub["id"]
        fin_id = sub.get("currentFinalizationId")
        fin = fins_by_id.get(fin_id) if fin_id else None
        fin_stale = False
        if fin is not None:
            gr = runs_by_id.get(fin.get("gradingRunId"))
            if (
                gr is None
                or result_fingerprint(gr) != fin.get("runOutputFingerprint")
                or _run_is_stale(store, db, gr)
            ):
                fin_stale = True

        latest_gr = latest_gr_by_sub.get(sid)
        latest_gr_stale = bool(latest_gr and _run_is_stale(store, db, latest_gr))

        if fin is not None and not fin_stale:
            final_score = fin.get("finalScore")
            ai_score = fin.get("aiScore")
            status = "finalized"
            stale = False
            finalized_at = fin.get("createdAt")
            if final_score is not None:
                dec = Decimal(str(final_score))
                finalized_scores.append(dec)
                passed = dec >= passing_score
                if passed:
                    pass_count += 1
            else:
                passed = None
        else:
            final_score = None
            ai_score = _latest_ai_score(latest_gr) if not latest_gr_stale else None
            stale = bool(fin_stale or (fin is None and latest_gr_stale))
            if stale:
                stale_count += 1
                status = "stale"
            elif latest_gr and latest_gr.get("status") in ("complete", "partial"):
                status = "ready_to_finalize"
            else:
                status = "pending"
            finalized_at = None
            passed = None

        all_entries.append(
            {
                "submissionId": sid,
                "studentId": sub.get("studentId", ""),
                "studentName": sub.get("studentName", ""),
                "submissionStatus": sub.get("status", "UPLOADED"),
                "gradeStatus": status,
                "aiScore": ai_score,
                "finalScore": final_score,
                "maxScore": max_score,
                "passed": passed,
                "stale": stale,
                "finalizedAt": finalized_at,
                "finalizationId": fin["id"] if (fin is not None and not fin_stale) else None,
            }
        )

    term = search.strip().casefold()
    filtered = [
        row
        for row in all_entries
        if (
            not term
            or term in row["studentId"].casefold()
            or term in row["studentName"].casefold()
        )
        and (
            workflow_filter in ("", "all")
            or (workflow_filter == "finalized" and row["gradeStatus"] == "finalized")
            or (workflow_filter == "needs_action" and row["gradeStatus"] != "finalized")
            or (workflow_filter == "needs_ocr_review" and row["submissionStatus"] in ("UPLOADED", "OCR_PROCESSING", "OCR_PARTIAL", "OCR_NEEDS_REVIEW"))
            or (workflow_filter == "ready_to_grade" and row["submissionStatus"] == "OCR_APPROVED" and row["gradeStatus"] != "finalized")
            or (workflow_filter == "needs_finalization" and row["gradeStatus"] == "ready_to_finalize")
            or (workflow_filter == "needs_attention" and (row["stale"] or row["submissionStatus"] == "OCR_PARTIAL"))
        )
    ]

    finalized_count = len(finalized_scores)
    avg_score = (
        format((sum(finalized_scores) / Decimal(finalized_count)).quantize(Decimal("0.01")), "f")
        if finalized_count > 0
        else None
    )
    pass_rate = round(pass_count / finalized_count, 4) if finalized_count > 0 else None

    start = (page - 1) * page_size
    return {
        "examId": exam_id,
        "examTitle": exam.get("title", ""),
        "maxScore": max_score,
        "passingScore": exam.get("passingScore", 0),
        "summary": {
            "totalSubmissions": len(subs),
            "finalizedCount": finalized_count,
            "pendingCount": len(subs) - finalized_count,
            "staleCount": stale_count,
            "passCount": pass_count,
            "passRate": pass_rate,
            "averageFinalScore": avg_score,
        },
        "data": filtered[start : start + page_size],
        "pagination": {"page": page, "pageSize": page_size, "totalItems": len(filtered)},
    }


def render_gradebook_csv(gradebook_payload: dict) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow(
        [
            "MSSV",
            "Họ tên",
            "Trạng thái",
            "Điểm AI",
            "Điểm cuối",
            "Thang điểm",
            "Đạt",
            "Cần chấm lại",
            "Chốt lúc",
        ]
    )
    status_labels = {
        "finalized": "Đã chốt điểm",
        "stale": "Cần chấm lại",
        "ready_to_finalize": "Chờ chốt điểm",
        "pending": "Chưa có điểm",
    }
    for row in gradebook_payload["data"]:
        passed_label = "" if row["passed"] is None else ("Đạt" if row["passed"] else "Chưa đạt")
        writer.writerow(
            [
                _safe_csv_cell(row["studentId"]),
                _safe_csv_cell(row["studentName"]),
                _safe_csv_cell(status_labels.get(row["gradeStatus"], row["gradeStatus"])),
                _safe_csv_cell(row["aiScore"] if row["aiScore"] is not None else ""),
                _safe_csv_cell(row["finalScore"] if row["finalScore"] is not None else ""),
                _safe_csv_cell(row["maxScore"]),
                _safe_csv_cell(passed_label),
                _safe_csv_cell("Có" if row["stale"] else "Không"),
                _safe_csv_cell(row["finalizedAt"] or ""),
            ]
        )
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def gradebook_router(store):
    router = APIRouter()

    @router.get("/api/v1/exams/{exam_id}/gradebook")
    def get_gradebook(
        exam_id: str,
        page: int = Query(1, ge=1),
        pageSize: int = Query(100, ge=1, le=500),
        search: str = Query("", max_length=160),
        workflowFilter: str = Query("all", max_length=80),
    ):
        with store.transaction() as db:
            return build_gradebook(
                store,
                db,
                exam_id,
                search=search,
                workflow_filter=workflowFilter,
                page=page,
                page_size=pageSize,
            )

    @router.get("/api/v1/exams/{exam_id}/gradebook.csv")
    def export_gradebook_csv(
        exam_id: str,
        search: str = Query("", max_length=160),
        workflowFilter: str = Query("all", max_length=80),
    ):
        with store.transaction() as db:
            total = sum(
                1
                for row in store.list(db, "submission")
                if row.get("examId") == exam_id and row.get("active", True)
            )
            payload = build_gradebook(
                store,
                db,
                exam_id,
                search=search,
                workflow_filter=workflowFilter,
                page=1,
                page_size=max(1, total),
            )
        csv_bytes = render_gradebook_csv(payload)
        safe_id = "".join(ch for ch in exam_id if ch.isalnum() or ch in ("-", "_")) or "exam"
        return Response(
            content=csv_bytes,
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="gradebook-{safe_id}.csv"',
                "Cache-Control": "no-store",
            },
        )

    return router
