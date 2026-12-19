"""Exam-wide submission search, filter, next-item and workflow summary (U16)."""
from fastapi.testclient import TestClient

from src.web_api.app import create_app


def test_workflow_summary_and_next_item_cover_201_submissions_and_two_exams(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        other = client.post(
            "/api/v1/exams",
            json={"title": "Other exam", "subject": "Lý", "maxScore": 10, "passingScore": 5},
            headers={"Idempotency-Key": "other-exam"},
        ).json()
        store = client.app.state.store
        with store.transaction() as db:
            for i in range(201):
                status = "OCR_APPROVED" if i < 150 else "OCR_NEEDS_REVIEW"
                sub = {
                    "id": f"sub-{i:03}",
                    "examId": "exam-demo",
                    "studentId": f"{i:05}",
                    "studentName": f"Sinh viên {i:03}",
                    "status": status,
                    "revision": 1,
                    "active": True,
                }
                if i < 50:
                    sub["currentFinalizationId"] = f"fin-{i:03}"
                    store.save(
                        db,
                        "grade-finalization",
                        {
                            "id": f"fin-{i:03}",
                            "examId": "exam-demo",
                            "submissionId": sub["id"],
                            "finalScore": "8",
                            "aiScore": "8",
                            "maxScore": "10",
                            "isCurrent": True,
                            "isStale": False,
                        },
                    )
                store.save(db, "submission", sub)
            store.save(
                db,
                "submission",
                {
                    "id": "other-sub",
                    "examId": other["id"],
                    "studentId": "00001",
                    "studentName": "Khác kỳ thi",
                    "status": "OCR_NEEDS_REVIEW",
                    "revision": 1,
                    "active": True,
                },
            )

        summary = client.get("/api/v1/exams/exam-demo/workflow-summary").json()
        assert summary["totalSubmissions"] == 201
        assert summary["ocrApproved"] == 150
        assert summary["ocrNeedsReview"] == 51
        assert summary["finalized"] == 50

        # Query past item 100 and resolve nextSubmissionId across the full exam
        res = client.get(
            "/api/v1/exams/exam-demo/submissions",
            params={
                "workflowFilter": "needs_ocr_review",
                "afterSubmissionId": "sub-150",
            },
        ).json()
        assert res["pagination"]["totalItems"] == 51
        assert res["nextSubmissionId"] == "sub-151"

        # Last matching item has no nextSubmissionId (or next wraps cleanly to None)
        last = client.get(
            "/api/v1/exams/exam-demo/submissions",
            params={
                "workflowFilter": "needs_ocr_review",
                "afterSubmissionId": "sub-200",
            },
        ).json()
        assert last["nextSubmissionId"] is None
