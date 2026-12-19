"""Tests for gradebook aggregation, CSV export, formula safety, and 201-submission stats (U25)."""
import json
import time

from fastapi.testclient import TestClient

from rag_tests.support import FakeLLM, default_response
from src.grading.adapter import GradingAdapter
from src.grading.config import GradingConfig
from src.grading.grader import Grader
from src.grading.llm import StructuredLLM
from src.web_api.app import create_app
from tests.test_web_documents import services
from tests.test_web_ocr_jobs import settled
from tests.test_web_submissions import png


def _setup_finalized_submission(client: TestClient, exam_id: str, sid: str, name: str, rubric_id: str, score: str):
    saved = client.post(
        "/api/v1/submissions",
        data={"metadata": json.dumps({"examId": exam_id, "studentId": sid, "studentName": name})},
        files=[("images", ("p1.png", png(), "image/png"))],
        headers={"Idempotency-Key": f"sub-{exam_id}-{sid}"},
    ).json()
    reply = client.post(
        f"/api/v1/submissions/{saved['id']}/ocr-runs",
        json={"revision": 1},
        headers={"Idempotency-Key": f"ocr-{saved['id']}"},
    ).json()
    run = settled(client, reply["runId"])
    assert client.post(
        f"/api/v1/ocr-runs/{run['id']}/restorations",
        json={"revision": run["revision"]},
        headers={"Idempotency-Key": f"res-{saved['id']}"},
    ).status_code == 202
    restored = None
    for _ in range(100):
        cur = client.get(f"/api/v1/ocr-runs/{run['id']}").json()
        if cur["restoration"]["status"] == "complete":
            restored = cur
            break
        time.sleep(0.02)
    assert restored is not None
    sub = client.get(f"/api/v1/submissions/{saved['id']}").json()
    text = "Câu 1: x = 2"
    cmd = client.post(
        f"/api/v1/submissions/{sub['id']}/review-and-grade",
        json={
            "submissionRevision": sub["revision"],
            "runId": run["id"],
            "reviewRevision": 0,
            "sourceHash": restored["restoration"]["sha256"],
            "markdown": text,
            "rubricRevisionId": rubric_id,
            "questions": [{"questionId": "q1", "spans": [{"start": 0, "end": len(text)}], "noAnswer": False, "overlapConfirmed": False}],
            "startGrading": True,
        },
        headers={"Idempotency-Key": f"cmd-{saved['id']}"},
    )
    assert cmd.status_code == 202, cmd.text
    gw_id = cmd.json()["gradingWorkflow"]["id"]
    for _ in range(150):
        gw = client.get(f"/api/v1/grading-workflows/{gw_id}").json()
        if gw["status"] == "complete":
            break
        time.sleep(0.02)
    assert gw["status"] == "complete"
    sub_now = client.get(f"/api/v1/submissions/{sub['id']}").json()
    gr = client.get(f"/api/v1/submissions/{sub['id']}/grading-runs/{gw['gradingRunId']}").json()
    rev = client.put(
        f"/api/v1/submissions/{sub['id']}/grading-runs/{gr['id']}/reviews",
        json={
            "submissionRevision": sub_now["revision"],
            "reviewRevision": 0,
            "runOutputFingerprint": gr["resultFingerprint"],
            "questions": [{"questionId": "q1", "criteria": [{"criterionId": "c1", "score": score, "rationale": "Chốt kiểm thử"}]}],
            "issues": [],
        },
        headers={"Idempotency-Key": f"rev-{saved['id']}"},
    )
    assert rev.status_code == 201, rev.text
    fin = client.post(
        f"/api/v1/submissions/{sub['id']}/grading-runs/{gr['id']}/finalizations",
        json={
            "submissionRevision": sub_now["revision"],
            "runOutputFingerprint": gr["resultFingerprint"],
            "reviewId": rev.json()["reviewId"],
            "reviewRevision": rev.json()["revisionNumber"],
        },
        headers={"Idempotency-Key": f"fin-{saved['id']}"},
    )
    assert fin.status_code == 201, fin.text
    return sub["id"]


def test_gradebook_stats_csv_formula_protection_and_two_exams_isolation(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKFLOW_AUTOMATION_ENABLED", "1")
    capture, restore, _provider = services(monkeypatch)
    cfg = GradingConfig(api_key=None, model="fake-grader", max_retries=0, llm_cache_dir=tmp_path / "llm-cache")
    adapter = GradingAdapter(Grader(StructuredLLM(cfg, llm=FakeLLM(default_response))))
    with TestClient(create_app(tmp_path, capture=capture, restore=restore, grading_adapter_factory=lambda: adapter)) as client:
        ex1 = client.post(
            "/api/v1/exams",
            json={"title": "Toán A1", "subject": "Toán", "maxScore": 10, "passingScore": 5},
            headers={"Idempotency-Key": "gb-ex1"},
        ).json()
        ex2 = client.post(
            "/api/v1/exams",
            json={"title": "Toán A2", "subject": "Toán", "maxScore": 10, "passingScore": 5},
            headers={"Idempotency-Key": "gb-ex2"},
        ).json()
        client.put(f"/api/v1/exams/{ex1['id']}/grading-mode", json={"revisionNumber": ex1["revisionNumber"], "gradingMode": "rubric_only"})
        client.put(f"/api/v1/exams/{ex2['id']}/grading-mode", json={"revisionNumber": ex2["revisionNumber"], "gradingMode": "rubric_only"})

        rub = {"questions": [{"id": "q1", "number": 1, "prompt": "Câu 1", "maxScore": 10, "criteria": [{"id": "c1", "description": "Đ", "maxScore": 10}]}]}
        client.post(f"/api/v1/exams/{ex1['id']}/materials?kind=rubric", headers={"Idempotency-Key": "r1"}, files={"file": ("r.json", json.dumps(rub).encode(), "application/json")})
        client.post(f"/api/v1/exams/{ex2['id']}/materials?kind=rubric", headers={"Idempotency-Key": "r2"}, files={"file": ("r.json", json.dumps(rub).encode(), "application/json")})
        rub1_id = client.get(f"/api/v1/exams/{ex1['id']}").json()["rubricRevision"]
        rub2_id = client.get(f"/api/v1/exams/{ex2['id']}").json()["rubricRevision"]

        # Leading-zero student ID + formula-like name
        _setup_finalized_submission(client, ex1["id"], "0012345", "=SUM(1,2)", rub1_id, "8.5")
        # Pending ungraded student MUST NOT count as 0 or failing
        client.post(
            "/api/v1/submissions",
            data={"metadata": json.dumps({"examId": ex1["id"], "studentId": "0012346", "studentName": "Nguyễn Văn B"})},
            files=[("images", ("p1.png", png(), "image/png"))],
            headers={"Idempotency-Key": "sub-pending"},
        )
        # Student in Exam 2 MUST NOT leak into Exam 1
        _setup_finalized_submission(client, ex2["id"], "9999999", "Khác kỳ thi", rub2_id, "2")

        gb = client.get(f"/api/v1/exams/{ex1['id']}/gradebook").json()
        assert gb["summary"]["totalSubmissions"] == 2
        assert gb["summary"]["finalizedCount"] == 1
        assert gb["summary"]["pendingCount"] == 1
        assert gb["summary"]["passCount"] == 1
        assert gb["summary"]["passRate"] == 1.0
        assert gb["summary"]["averageFinalScore"] == "8.50"

        by_sid = {r["studentId"]: r for r in gb["data"]}
        assert "9999999" not in by_sid
        assert by_sid["0012345"]["finalScore"] == "8.5"
        assert by_sid["0012345"]["aiScore"] is not None
        assert by_sid["0012346"]["finalScore"] is None

        csv_res = client.get(f"/api/v1/exams/{ex1['id']}/gradebook.csv")
        assert csv_res.status_code == 200
        text = csv_res.content.decode("utf-8-sig")
        assert "0012345" in text
        assert "'=SUM(1,2)" in text
        assert "9999999" not in text

        # New rubric on Exam 1 -> finalized entry becomes stale and excluded from official score
        rub_v2 = {"questions": [{"id": "q1", "number": 1, "prompt": "Câu 1 mới", "maxScore": 10, "criteria": [{"id": "c1", "description": "Đ", "maxScore": 10}]}]}
        client.post(f"/api/v1/exams/{ex1['id']}/materials?kind=rubric", headers={"Idempotency-Key": "r1-v2"}, files={"file": ("r2.json", json.dumps(rub_v2).encode(), "application/json")})
        gb_stale = client.get(f"/api/v1/exams/{ex1['id']}/gradebook").json()
        assert gb_stale["summary"]["finalizedCount"] == 0
        assert gb_stale["summary"]["staleCount"] == 1
        assert gb_stale["data"][0]["finalScore"] is None
        assert gb_stale["data"][0]["stale"] is True


def test_gradebook_scales_to_201_submissions(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        ex = client.post(
            "/api/v1/exams",
            json={"title": "201 SV", "subject": "Tin", "maxScore": 10, "passingScore": 5},
            headers={"Idempotency-Key": "gb-201"},
        ).json()
        img = png()
        for i in range(1, 202):
            res = client.post(
                "/api/v1/submissions",
                data={"metadata": json.dumps({"examId": ex["id"], "studentId": f"2026{i:04d}", "studentName": f"SV {i}"})},
                files=[("images", ("p1.png", img, "image/png"))],
                headers={"Idempotency-Key": f"sub201-{i}"},
            )
            assert res.status_code == 201

        gb = client.get(f"/api/v1/exams/{ex['id']}/gradebook", params={"page": 3, "pageSize": 100}).json()
        assert gb["summary"]["totalSubmissions"] == 201
        assert len(gb["data"]) == 1
        assert gb["data"][0]["studentId"] == "20260201"

        csv_text = client.get(f"/api/v1/exams/{ex['id']}/gradebook.csv").content.decode("utf-8-sig")
        assert "20260001" in csv_text
        assert "20260201" in csv_text
