"""Tests for centralized invalidation, mid-flight races, and backup/restore/delete lifecycle (U24)."""
import json
import shutil
import threading
import time

from fastapi.testclient import TestClient

from rag_tests.support import FakeLLM, default_response
from src.grading.adapter import GradingAdapter
from src.grading.config import GradingConfig
from src.grading.grader import Grader
from src.grading.llm import StructuredLLM
from src.web_api.app import create_app
from src.web_api.store import Store
from tests.test_web_documents import services
from tests.test_web_ocr_jobs import settled
from tests.test_web_submissions import png


def _upload_rubric(client: TestClient, exam_id: str, prompt_suffix: str, key: str):
    rubric = {
        "questions": [
            {
                "id": "q1",
                "number": 1,
                "prompt": f"Giải phương trình {prompt_suffix}",
                "maxScore": 10,
                "criteria": [{"id": "c1", "description": "Đúng", "maxScore": 10}],
            }
        ]
    }
    res = client.post(
        f"/api/v1/exams/{exam_id}/materials?kind=rubric",
        headers={"Idempotency-Key": key},
        files={"file": (f"rubric-{key}.json", json.dumps(rubric).encode("utf-8"), "application/json")},
    )
    assert res.status_code == 201
    return res.json()


def _start_ocr_for_exam(client: TestClient, exam_id: str, sid: str = "SV001"):
    saved = client.post(
        "/api/v1/submissions",
        data={"metadata": json.dumps({"examId": exam_id, "studentId": sid, "studentName": f"Sinh viên {sid}"})},
        files=[("images", ("p1.png", png(), "image/png"))],
        headers={"Idempotency-Key": f"sub-{exam_id}-{sid}"},
    ).json()
    reply = client.post(
        f"/api/v1/submissions/{saved['id']}/ocr-runs",
        json={"revision": 1},
        headers={"Idempotency-Key": f"ocr-{saved['id']}"},
    ).json()
    return saved, settled(client, reply["runId"])


def _prepare_restored_submission(client: TestClient, exam_id: str = "exam-demo"):
    sub, run = _start_ocr_for_exam(client, exam_id)
    assert client.post(
        f"/api/v1/ocr-runs/{run['id']}/restorations",
        json={"revision": run["revision"]},
        headers={"Idempotency-Key": f"restore-{sub['id']}"},
    ).status_code == 202
    restored = None
    for _ in range(100):
        cur = client.get(f"/api/v1/ocr-runs/{run['id']}").json()
        if cur["restoration"]["status"] == "complete":
            restored = cur
            break
        time.sleep(0.02)
    assert restored is not None
    sub = client.get(f"/api/v1/submissions/{sub['id']}").json()
    return sub, restored


def test_invalidation_proposals_and_rubric_only_ignores_reference_changes(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKFLOW_AUTOMATION_ENABLED", "1")
    capture, restore, _provider = services(monkeypatch)
    cfg = GradingConfig(api_key=None, model="fake-grader", max_retries=0, llm_cache_dir=tmp_path / "llm-cache")
    adapter = GradingAdapter(Grader(StructuredLLM(cfg, llm=FakeLLM(default_response))))
    with TestClient(create_app(tmp_path, capture=capture, restore=restore, grading_adapter_factory=lambda: adapter)) as client:
        exam = client.post(
            "/api/v1/exams",
            json={"title": "Kỳ thi U24", "subject": "Toán", "maxScore": 10, "passingScore": 5},
            headers={"Idempotency-Key": "ex-u24"},
        ).json()
        exam_id = exam["id"]
        mode_res = client.put(
            f"/api/v1/exams/{exam_id}/grading-mode",
            json={"revisionNumber": exam["revisionNumber"], "gradingMode": "rubric_only"},
        )
        assert mode_res.status_code == 200
        _upload_rubric(client, exam_id, "v1", "rubric-v1")
        sub, run = _prepare_restored_submission(client, exam_id)

        prop = client.post(
            f"/api/v1/submissions/{sub['id']}/mapping-proposals",
            json={"markdown": "Câu 1: x = 2"},
            headers={"Idempotency-Key": "prop-1"},
        )
        assert prop.status_code == 201
        listed = client.get(
            f"/api/v1/submissions/{sub['id']}/mapping-proposals",
            params={"textHash": "changed-text-hash"},
        ).json()["data"]
        assert listed[0]["stale"] is True
        assert "DOCUMENT_CHANGED" in listed[0]["staleReasons"]

        text = "Câu 1: x = 2"
        cmd = client.post(
            f"/api/v1/submissions/{sub['id']}/review-and-grade",
            json={
                "submissionRevision": sub["revision"],
                "runId": run["id"],
                "reviewRevision": 0,
                "sourceHash": run["restoration"]["sha256"],
                "markdown": text,
                "rubricRevisionId": client.get(f"/api/v1/exams/{exam_id}").json()["rubricRevision"],
                "questions": [
                    {"questionId": "q1", "spans": [{"start": 0, "end": len(text)}], "noAnswer": False, "overlapConfirmed": False}
                ],
                "startGrading": True,
            },
            headers={"Idempotency-Key": "cmd-u24-1"},
        )
        assert cmd.status_code == 202, cmd.text
        gw_id = cmd.json()["gradingWorkflow"]["id"]
        gr_id = None
        for _ in range(200):
            gw = client.get(f"/api/v1/grading-workflows/{gw_id}").json()
            if gw["status"] == "complete":
                gr_id = gw["gradingRunId"]
                break
            time.sleep(0.02)
        assert gr_id

        # Upload reference material in rubric_only mode -> MUST NOT stale rubric_only run
        ref = client.post(
            f"/api/v1/exams/{exam_id}/materials?kind=reference",
            headers={"Idempotency-Key": "ref-u24"},
            files={"file": ("ref.md", b"# Reference material\nx = 2", "text/markdown")},
        )
        assert ref.status_code == 201
        gr_after_ref = client.get(f"/api/v1/submissions/{sub['id']}/grading-runs/{gr_id}").json()
        assert gr_after_ref["isStale"] is False

        # Uploading a new rubric revision MUST mark the proposal and prior grading-run stale
        _upload_rubric(client, exam_id, "v2", "rubric-v2")
        listed_after_rubric = client.get(f"/api/v1/submissions/{sub['id']}/mapping-proposals").json()["data"]
        assert "RUBRIC_CHANGED" in listed_after_rubric[0]["staleReasons"]
        gr_after_rubric = client.get(f"/api/v1/submissions/{sub['id']}/grading-runs/{gr_id}").json()
        assert gr_after_rubric["isStale"] is True


def test_rubric_change_midflight_does_not_promote_stale_grading_or_erase_finalization(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKFLOW_AUTOMATION_ENABLED", "1")
    capture, restore, _provider = services(monkeypatch)
    entered = threading.Event()
    release = threading.Event()
    cfg = GradingConfig(api_key=None, model="fake-grader", max_retries=0, llm_cache_dir=tmp_path / "llm-cache")
    inner_adapter = GradingAdapter(Grader(StructuredLLM(cfg, llm=FakeLLM(default_response))))
    gate = {"block": False}

    class BlockingAdapter:
        def __init__(self, wrapped):
            self.grader = wrapped.grader
            self.config = wrapped.grader.llm.config

        def grade(self, question_input, retry_unknown=False):
            if gate["block"]:
                entered.set()
                release.wait(timeout=5)
            return inner_adapter.grade(question_input, retry_unknown=retry_unknown)

    with TestClient(
        create_app(
            tmp_path,
            capture=capture,
            restore=restore,
            grading_adapter_factory=lambda: BlockingAdapter(inner_adapter),
        )
    ) as client:
        exam = client.post(
            "/api/v1/exams",
            json={"title": "Race exam", "subject": "Toán", "maxScore": 10, "passingScore": 5},
            headers={"Idempotency-Key": "ex-race"},
        ).json()
        exam_id = exam["id"]
        mode_res = client.put(
            f"/api/v1/exams/{exam_id}/grading-mode",
            json={"revisionNumber": exam["revisionNumber"], "gradingMode": "rubric_only"},
        )
        assert mode_res.status_code == 200
        _upload_rubric(client, exam_id, "v1", "rubric-race-1")
        sub, run = _prepare_restored_submission(client, exam_id)

        text = "Câu 1: x = 2"
        cmd1 = client.post(
            f"/api/v1/submissions/{sub['id']}/review-and-grade",
            json={
                "submissionRevision": sub["revision"],
                "runId": run["id"],
                "reviewRevision": 0,
                "sourceHash": run["restoration"]["sha256"],
                "markdown": text,
                "rubricRevisionId": client.get(f"/api/v1/exams/{exam_id}").json()["rubricRevision"],
                "questions": [{"questionId": "q1", "spans": [{"start": 0, "end": len(text)}], "noAnswer": False, "overlapConfirmed": False}],
                "startGrading": True,
            },
            headers={"Idempotency-Key": "race-cmd-1"},
        ).json()
        gw1_id = cmd1["gradingWorkflow"]["id"]
        for _ in range(100):
            gw1 = client.get(f"/api/v1/grading-workflows/{gw1_id}").json()
            if gw1["status"] == "complete":
                break
            time.sleep(0.02)
        sub_after_g1 = client.get(f"/api/v1/submissions/{sub['id']}").json()
        gr1 = client.get(f"/api/v1/submissions/{sub['id']}/grading-runs/{gw1['gradingRunId']}").json()
        rev = client.put(
            f"/api/v1/submissions/{sub['id']}/grading-runs/{gr1['id']}/reviews",
            json={
                "submissionRevision": sub_after_g1["revision"],
                "reviewRevision": 0,
                "runOutputFingerprint": gr1["resultFingerprint"],
                "questions": [
                    {"questionId": "q1", "criteria": [{"criterionId": "c1", "score": "10", "rationale": "Chốt kiểm thử U24"}]}
                ],
                "issues": [],
            },
            headers={"Idempotency-Key": "rev-1"},
        )
        assert rev.status_code == 201, rev.text
        fin = client.post(
            f"/api/v1/submissions/{sub['id']}/grading-runs/{gr1['id']}/finalizations",
            json={
                "submissionRevision": sub_after_g1["revision"],
                "runOutputFingerprint": gr1["resultFingerprint"],
                "reviewId": rev.json()["reviewId"],
                "reviewRevision": rev.json()["revisionNumber"],
            },
            headers={"Idempotency-Key": "fin-1"},
        )
        assert fin.status_code == 201, fin.text
        fin_id = fin.json()["finalizationId"]

        # Trigger second workflow cleanly with updated rubric v2, then change rubric to v3 mid-flight!
        _upload_rubric(client, exam_id, "v2", "rubric-race-2")
        sub_now = client.get(f"/api/v1/submissions/{sub['id']}").json()
        gate["block"] = True
        cmd2 = client.post(
            f"/api/v1/submissions/{sub['id']}/review-and-grade",
            json={
                "submissionRevision": sub_now["revision"],
                "runId": run["id"],
                "reviewRevision": 1,
                "sourceHash": run["restoration"]["sha256"],
                "markdown": text,
                "rubricRevisionId": client.get(f"/api/v1/exams/{exam_id}").json()["rubricRevision"],
                "questions": [{"questionId": "q1", "spans": [{"start": 0, "end": len(text)}], "noAnswer": False, "overlapConfirmed": False}],
                "startGrading": True,
            },
            headers={"Idempotency-Key": "race-cmd-2"},
        )
        assert cmd2.status_code == 202, cmd2.text
        gw2_id = cmd2.json()["gradingWorkflow"]["id"]

        assert entered.wait(timeout=5)
        _upload_rubric(client, exam_id, "v3", "rubric-race-3")
        release.set()

        for _ in range(150):
            gw2 = client.get(f"/api/v1/grading-workflows/{gw2_id}").json()
            if gw2["status"] in ("stale", "complete", "approved_grading_failed"):
                break
            time.sleep(0.02)

        assert gw2["status"] == "stale", gw2
        assert gw2["errorCode"] == "GRADING_INPUT_STALE"
        cur2 = client.get(f"/api/v1/submissions/{sub['id']}/grading-runs/{gw2['gradingRunId']}").json()
        assert cur2["isStale"] is True
        sub_final = client.get(f"/api/v1/submissions/{sub['id']}").json()
        # Prior finalized score id must NOT be erased
        assert sub_final["currentFinalizationId"] == fin_id


def test_delete_cancel_and_backup_restore_never_resurrects_work(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKFLOW_AUTOMATION_ENABLED", "1")
    capture, restore, _provider = services(monkeypatch)
    data_dir = tmp_path / "live"
    backup_dir = tmp_path / "backup"

    with TestClient(create_app(data_dir, capture=capture, restore=restore)) as client:
        exam = client.post(
            "/api/v1/exams",
            json={"title": "Backup exam", "subject": "Lý", "maxScore": 10, "passingScore": 5},
            headers={"Idempotency-Key": "ex-bak"},
        ).json()
        sub = client.post(
            "/api/v1/submissions",
            data={"metadata": json.dumps({"examId": exam["id"], "studentId": "SV001", "studentName": "Sinh viên SV001"})},
            files=[("images", ("p1.png", png(), "image/png"))],
            headers={"Idempotency-Key": "sub-bak-1"},
        ).json()
        wf = client.post(
            f"/api/v1/submissions/{sub['id']}/processing-workflows",
            json={"revision": sub["revision"]},
            headers={"Idempotency-Key": "wf-cancel-bak"},
        )
        assert wf.status_code == 202
        wf_id = wf.json()["workflowId"]
        client.post(f"/api/v1/workflows/{wf_id}/cancel")

        # Backup while cancelled workflow sits cleanly in SQLite
        shutil.copytree(data_dir, backup_dir)

        # Delete exam and verify zero leftover resources or intents
        del_res = client.delete(f"/api/v1/exams/{exam['id']}")
        assert del_res.status_code == 200

    # Restart on original data_dir: exam stays gone and nothing runs
    with TestClient(create_app(data_dir, capture=capture, restore=restore)) as client2:
        assert client2.get(f"/api/v1/exams/{exam['id']}").status_code == 404
        store = Store(data_dir)
        with store.transaction() as db:
            assert all(w.get("examId") != exam["id"] for w in store.list(db, "processing-workflow"))

    # Restore backup and verify cancelled workflow remains cancelled
    with TestClient(create_app(backup_dir, capture=capture, restore=restore)) as restored_client:
        wf_after = restored_client.get(f"/api/v1/workflows/{wf_id}").json()
        assert wf_after["status"] == "cancelled"
