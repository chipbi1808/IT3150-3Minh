"""End-to-end failure, crash/load, and legacy/RAG/rubric-only regression matrix (U29)."""
import json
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
from tests.test_web_knowledge_index import make_kb
from tests.test_web_ocr_jobs import settled
from tests.test_web_submissions import png


def test_e2e_matrix_double_click_queue_full_batch_partial_missing_artifact_and_legacy_modes(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKFLOW_AUTOMATION_ENABLED", "1")
    from src.exam_pipeline.pipeline import capture_local
    from tests.test_capture_progress import ScriptedSession
    from tests.test_correction_notebooks import ocr_response

    _base_capture, restore, _provider = services(monkeypatch)
    kb = make_kb(tmp_path)
    cfg = GradingConfig(api_key=None, model="fake-grader", max_retries=0, llm_cache_dir=tmp_path / "llm-cache")
    adapter = GradingAdapter(Grader(StructuredLLM(cfg, llm=FakeLLM(default_response))))

    def partial_fail_capture(paths, **kwargs):
        doc_id = kwargs.get("document_id")
        if doc_id and doc_id == fail_target["id"]:
            raise RuntimeError("SIMULATED_EE_OCR_FAILURE")
        session = ScriptedSession([ocr_response(f"Trang {i}.") for i, _ in enumerate(paths, 1)])
        return capture_local(paths, **kwargs, session=session)

    fail_target = {"id": None}

    with TestClient(
        create_app(
            tmp_path,
            capture=partial_fail_capture,
            restore=restore,
            knowledge_base_factory=lambda: kb,
            grading_adapter_factory=lambda: adapter,
        )
    ) as client:
        # 1. Create exam with RAG + legacy rubric/reference setup
        ex = client.post(
            "/api/v1/exams",
            json={"title": "E2E Matrix", "subject": "Toán", "maxScore": 10, "passingScore": 5},
            headers={"Idempotency-Key": "e2e-ex"},
        ).json()
        rub = {"questions": [{"id": "q1", "number": 1, "prompt": "Giải x", "maxScore": 10, "criteria": [{"id": "c1", "description": "Đúng", "maxScore": 10}]}]}
        assert client.post(
            f"/api/v1/exams/{ex['id']}/materials?kind=rubric",
            headers={"Idempotency-Key": "e2e-rub"},
            files={"file": ("r.json", json.dumps(rub).encode(), "application/json")},
        ).status_code == 201
        assert client.post(
            f"/api/v1/exams/{ex['id']}/materials?kind=reference",
            headers={"Idempotency-Key": "e2e-ref"},
            files={"file": ("ref.md", b"# Guide\nx = 2", "text/markdown")},
        ).status_code == 201
        ks = client.post(f"/api/v1/exams/{ex['id']}/knowledge-snapshots", json={}, headers={"Idempotency-Key": "e2e-ks"})
        for _ in range(100):
            if client.get(ks.json()["pollUrl"]).json()["status"] == "ready":
                break
            time.sleep(0.02)

        # 2. Seed 10 submissions; 1 fails OCR, 9 succeed via batch
        subs = []
        img = png()
        for i in range(1, 11):
            r = client.post(
                "/api/v1/submissions",
                data={"metadata": json.dumps({"examId": ex["id"], "studentId": f"E2E{i:02d}", "studentName": f"SV {i}"})},
                files=[("images", ("p1.png", img, "image/png"))],
                headers={"Idempotency-Key": f"e2e-sub-{i}"},
            ).json()
            subs.append(r)
        fail_target["id"] = subs[3]["id"]

        batch_req = client.post(
            f"/api/v1/exams/{ex['id']}/processing-batches",
            json={"selectAllEligible": True, "skipApproved": True},
            headers={"Idempotency-Key": "e2e-batch-1"},
        )
        assert batch_req.status_code == 202
        batch_id = batch_req.json()["batch"]["id"]

        # Double-click idempotent replay returns same batch id
        batch_dup = client.post(
            f"/api/v1/exams/{ex['id']}/processing-batches",
            json={"selectAllEligible": True, "skipApproved": True},
            headers={"Idempotency-Key": "e2e-batch-1"},
        )
        assert batch_dup.json()["batch"]["id"] == batch_id

        for _ in range(400):
            b = client.get(f"/api/v1/processing-batches/{batch_id}").json()
            if b["summary"]["queued"] == 0 and b["summary"]["running"] == 0:
                break
            time.sleep(0.02)
        assert b["summary"]["needsReview"] == 9
        assert b["summary"]["failed"] + b["summary"]["unknownOutcome"] == 1

        # 3. Missing artifact returns clean 409 rather than 500 or silent zero
        ok_sub = client.get(f"/api/v1/submissions/{subs[0]['id']}").json()
        run0 = client.get(f"/api/v1/ocr-runs/{ok_sub['currentRunId']}").json()
        store = Store(tmp_path)
        restored_path = store.path(run0["restoration"]["path"])
        saved_bytes = restored_path.read_bytes()
        restored_path.unlink()

        bad_cmd = client.post(
            f"/api/v1/submissions/{ok_sub['id']}/review-and-grade",
            json={
                "submissionRevision": ok_sub["revision"],
                "runId": run0["id"],
                "reviewRevision": 0,
                "sourceHash": run0["restoration"]["sha256"],
                "markdown": "Câu 1: x = 2",
                "rubricRevisionId": client.get(f"/api/v1/exams/{ex['id']}").json()["rubricRevision"],
                "questions": [{"questionId": "q1", "spans": [{"start": 0, "end": 12}], "noAnswer": False, "overlapConfirmed": False}],
                "startGrading": True,
            },
            headers={"Idempotency-Key": "e2e-missing-art"},
        )
        assert bad_cmd.status_code == 409

        # Restore artifact file and verify RAG review-and-grade completes cleanly
        restored_path.write_bytes(saved_bytes)
        good_cmd = client.post(
            f"/api/v1/submissions/{ok_sub['id']}/review-and-grade",
            json={
                "submissionRevision": ok_sub["revision"],
                "runId": run0["id"],
                "reviewRevision": 0,
                "sourceHash": run0["restoration"]["sha256"],
                "markdown": "Câu 1: x = 2",
                "rubricRevisionId": client.get(f"/api/v1/exams/{ex['id']}").json()["rubricRevision"],
                "questions": [{"questionId": "q1", "spans": [{"start": 0, "end": 12}], "noAnswer": False, "overlapConfirmed": False}],
                "startGrading": True,
            },
            headers={"Idempotency-Key": "e2e-rag-good"},
        )
        assert good_cmd.status_code == 202
        gw_id = good_cmd.json()["gradingWorkflow"]["id"]
        for _ in range(200):
            gw = client.get(f"/api/v1/grading-workflows/{gw_id}").json()
            if gw["status"] == "complete":
                break
            time.sleep(0.02)
        assert gw["status"] == "complete"

        # 4. Legacy OCR -> review -> answer-set API continues working in rubric_only mode
        ex_now = client.get(f"/api/v1/exams/{ex['id']}").json()
        client.put(
            f"/api/v1/exams/{ex['id']}/grading-mode",
            json={"revisionNumber": ex_now["revisionNumber"], "gradingMode": "rubric_only"},
        )
        leg_sub = client.post(
            "/api/v1/submissions",
            data={"metadata": json.dumps({"examId": ex["id"], "studentId": "LEGACY01", "studentName": "Legacy"})},
            files=[("images", ("p1.png", img, "image/png"))],
            headers={"Idempotency-Key": "e2e-leg-sub"},
        ).json()
        leg_ocr = settled(
            client,
            client.post(f"/api/v1/submissions/{leg_sub['id']}/ocr-runs", json={"revision": leg_sub["revision"]}, headers={"Idempotency-Key": "e2e-leg-ocr"}).json()["runId"],
        )
        assert client.post(
            f"/api/v1/ocr-runs/{leg_ocr['id']}/restorations",
            json={"revision": leg_ocr["revision"]},
            headers={"Idempotency-Key": "e2e-leg-res"},
        ).status_code == 202
        for _ in range(100):
            cur = client.get(f"/api/v1/ocr-runs/{leg_ocr['id']}").json()
            if cur["restoration"]["status"] == "complete":
                break
            time.sleep(0.02)
        rev_res = client.put(
            f"/api/v1/ocr-runs/{leg_ocr['id']}/document-review",
            json={"revision": 0, "sourceHash": cur["restoration"]["sha256"], "markdown": "Câu 1: x = 2", "approved": True},
        )
        assert rev_res.status_code == 200

        # 5. Queue-full boundary (200 active queued processing workflows)
        with store.transaction() as db:
            for j in range(200):
                store.save(
                    db,
                    "processing-workflow",
                    {
                        "id": f"qcap-{j}",
                        "examId": ex["id"],
                        "submissionId": subs[1]["id"],
                        "submissionRevision": 1,
                        "status": "queued",
                        "currentStage": "ocr",
                        "stages": ["ocr", "restoration"],
                        "createdAt": "2026-12-18T00:00:00Z",
                        "updatedAt": "2026-12-18T00:00:00Z",
                    },
                )
        qfull = client.post(
            f"/api/v1/submissions/{leg_sub['id']}/processing-workflows",
            json={"revision": client.get(f"/api/v1/submissions/{leg_sub['id']}").json()["revision"]},
            headers={"Idempotency-Key": "e2e-qfull"},
        )
        assert qfull.status_code == 409
        assert qfull.json()["error"]["code"] == "WORKFLOW_QUEUE_FULL"
