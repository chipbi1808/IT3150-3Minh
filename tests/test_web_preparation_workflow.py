"""End-to-end preparation run chaining analysis -> rubric generation draft (U22)."""
import json
import time
from fastapi.testclient import TestClient

from rag_tests.support import FakeLLM
from src.grading.config import GradingConfig
from src.grading.llm import StructuredLLM
from src.web_api.app import create_app


def _rubric_llm(tmp_path):
    def respond(output_cls, args):
        questions = json.loads(args["questions"])
        return output_cls.model_validate(
            {
                "questions": [
                    {
                        "id": q["id"],
                        "answer": q.get("answer") or "Lời giải chuẩn.",
                        "criteria": [
                            {"id": f"{q['id']}-c1", "description": "Đúng", "maxScore": q["maxScore"]}
                        ],
                    }
                    for q in questions
                ]
            }
        )

    cfg = GradingConfig(api_key=None, model="fake-rubric", max_retries=0, rubric_cache_dir=tmp_path / "rc")
    return lambda: StructuredLLM(cfg, llm=FakeLLM(respond))


def test_preparation_run_chains_to_rubric_draft_or_pauses_for_missing_score(tmp_path):
    with TestClient(create_app(tmp_path, rubric_llm_factory=_rubric_llm(tmp_path))) as client:
        exam = client.post(
            "/api/v1/exams",
            json={"title": "Chuẩn bị đề", "subject": "Toán", "maxScore": 10, "passingScore": 5},
            headers={"Idempotency-Key": "prep-wf-exam"},
        ).json()

        # 1) Missing score pauses at needs_structure_review and leaves official rubric untouched
        incomplete = client.post(
            f"/api/v1/exams/{exam['id']}/preparation-runs",
            json={
                "examText": "Câu 1 (4 điểm): Tìm x\nCâu 2: Tìm y",
                "answerText": "Câu 1: x=2\nCâu 2: y=3",
                "autoGenerateRubric": True,
            },
            headers={"Idempotency-Key": "prep-run-incomplete"},
        )
        assert incomplete.status_code == 202
        run_id = incomplete.json()["preparationRunId"]
        for _ in range(100):
            run = client.get(f"/api/v1/exams/{exam['id']}/preparation-runs/{run_id}").json()
            if run["status"] != "running":
                break
            time.sleep(0.02)
        assert run["status"] == "needs_structure_review"
        assert run["rubricGenerationRunId"] is None
        assert client.get(f"/api/v1/exams/{exam['id']}").json()["rubricRevision"] is None

        # 2) Complete structure chains automatically to rubric draft generation in one request
        complete = client.post(
            f"/api/v1/exams/{exam['id']}/preparation-runs",
            json={
                "examText": "Câu 1 (4 điểm): Tìm x\nCâu 2 (6 điểm): Tìm y",
                "answerText": "Câu 1: x=2\nCâu 2: y=3",
                "autoGenerateRubric": True,
            },
            headers={"Idempotency-Key": "prep-run-complete"},
        )
        assert complete.status_code == 202
        run2_id = complete.json()["preparationRunId"]
        for _ in range(150):
            run2 = client.get(f"/api/v1/exams/{exam['id']}/preparation-runs/{run2_id}").json()
            if run2["status"] in ("complete", "failed", "unknown_outcome"):
                break
            time.sleep(0.02)
        assert run2["status"] == "complete", run2
        assert run2["rubricGenerationRunId"]
        rubric_run = client.get(
            f"/api/v1/exams/{exam['id']}/rubric-generation-runs/{run2['rubricGenerationRunId']}"
        ).json()
        assert rubric_run["status"] == "complete"
        # Official rubric remains unapproved until explicit publish
        assert client.get(f"/api/v1/exams/{exam['id']}").json()["rubricRevision"] is None
