from contextlib import contextmanager
from dataclasses import replace
import json
from threading import Event
import time

from fastapi.testclient import TestClient

from rag_tests.support import FakeLLM
from src.grading.adapter import GradingAdapter
from src.grading.config import GradingConfig
from src.grading.grader import Grader
from src.grading.llm import StructuredLLM
from src.llm_correction.client import CorrectionError
from src.web_api.app import create_app
from tests.test_web_answer_sets import publish_rubric, seed_approved_document
from tests.test_web_knowledge_index import make_kb
from tests.test_web_retrieval import (
    build_snapshot,
    rubric_questions,
    save_answer_set,
    settled_retrieval,
    start_retrieval,
    upload_material,
)


@contextmanager
def grading_demo(tmp_path, provider=None, *, config_overrides=None):
    kb = make_kb(tmp_path)
    provider = provider or FakeLLM()
    config = GradingConfig(
        model="fake-grading-model",
        api_key=None,
        temperature=0,
        max_calls=20,
        llm_cache_dir=tmp_path / "cache" / "llm",
        rubric_cache_dir=tmp_path / "cache" / "rubric",
    )
    if config_overrides:
        config = replace(config, **config_overrides)

    def adapter_factory():
        return GradingAdapter(Grader(StructuredLLM(config, llm=provider)))

    app = create_app(
        tmp_path,
        knowledge_base_factory=lambda: kb,
        grading_adapter_factory=adapter_factory,
    )
    markdown = (
        "# Overfitting\n\nOverfitting là khi sai số train thấp nhưng sai số test cao.\n\n"
        "# PCA\n\nPCA giảm chiều dữ liệu bằng cách chiếu lên các thành phần chính.\n"
    )
    with TestClient(app) as client:
        assert publish_rubric(client, questions=rubric_questions())
        assert upload_material(client, "exam-demo", "rag-notes.md", markdown.encode(), "grading-ref").status_code == 201
        snapshot = build_snapshot(client, "grading-index")
        assert snapshot["status"] == "ready"
        approved = (
            "Câu 1: Overfitting xảy ra khi sai số train thấp nhưng sai số test cao.\n"
            "Câu 2: PCA giảm chiều dữ liệu bằng cách chiếu lên các thành phần chính."
        )
        submission, document, _ = seed_approved_document(app.state.store, markdown=approved)
        answer_set = save_answer_set(
            client,
            submission,
            document,
            client.get("/api/v1/exams/exam-demo").json()["rubricRevision"],
            approved,
            q2_no_answer=True,
        )
        current_submission = client.get(f"/api/v1/submissions/{submission['id']}").json()
        retrievals = {}
        for question_id in ("q1", "q2"):
            response = start_retrieval(
                client,
                current_submission,
                answer_set,
                snapshot,
                question_id,
                f"grading-retrieval-{question_id}",
            )
            assert response.status_code == 202, response.text
            retrievals[question_id] = settled_retrieval(
                client, submission["id"], response.json()["retrievalId"]
            )
        yield client, provider, current_submission, answer_set, snapshot, retrievals


def grading_body(submission, answer_set, snapshot, retrievals, question_order=("q1", "q2")):
    return {
        "revision": submission["revision"],
        "answerSetRevisionId": answer_set["id"],
        "knowledgeSnapshotId": snapshot["id"],
        "retrievals": [
            {"questionId": question_id, "retrievalId": retrievals[question_id]["id"]}
            for question_id in question_order
        ],
    }


def settled_grading(client, submission_id, run_id):
    for _ in range(500):
        response = client.get(f"/api/v1/submissions/{submission_id}/grading-runs/{run_id}")
        assert response.status_code == 200, response.text
        value = response.json()
        if value["job"]["status"] != "running":
            return value
        time.sleep(0.01)
    raise AssertionError("grading job did not finish")


def test_grading_run_uses_pinned_official_rubric_and_no_answer_without_provider(tmp_path):
    with grading_demo(tmp_path) as (client, provider, submission, answer_set, snapshot, retrievals):
        body = grading_body(submission, answer_set, snapshot, retrievals)
        response = client.post(
            f"/api/v1/submissions/{submission['id']}/grading-runs",
            headers={"Idempotency-Key": "grade-intent-1"},
            json=body,
        )
        assert response.status_code == 202, response.text
        run_id = response.json()["gradingRunId"]
        replay = client.post(
            f"/api/v1/submissions/{submission['id']}/grading-runs",
            headers={"Idempotency-Key": "grade-intent-1"},
            json=body,
        )
        assert replay.status_code == 202 and replay.json()["gradingRunId"] == run_id
        conflict = client.post(
            f"/api/v1/submissions/{submission['id']}/grading-runs",
            headers={"Idempotency-Key": "grade-intent-1"},
            json=grading_body(submission, answer_set, snapshot, retrievals, ("q2", "q1")),
        )
        assert conflict.status_code == 422

        run = settled_grading(client, submission["id"], run_id)
        assert run["status"] == "complete" and run["isStale"] is False
        q1, q2 = run["questions"]
        assert q1["status"] == "complete"
        assert [item["criterionId"] for item in q1["result"]["criteria"]] == ["q1c1", "q1c2"]
        assert q1["result"]["criteria"][0]["answerQuotes"]
        assert q1["result"]["criteria"][0]["evidenceIds"]
        assert q2["status"] == "noAnswer" and q2["result"]["totalScore"] == "0"
        assert provider.count("Rubric") == 0
        assert provider.count("GradingResult") == 1
        duplicate_intent = client.post(
            f"/api/v1/submissions/{submission['id']}/grading-runs",
            headers={"Idempotency-Key": "grade-intent-separate-key"},
            json=body,
        )
        assert duplicate_intent.status_code == 202
        assert duplicate_intent.json()["gradingRunId"] == run_id
        assert provider.count("GradingResult") == 1
        assert "_rawResponse" not in json.dumps(run)
        history = client.get(f"/api/v1/submissions/{submission['id']}/grading-runs")
        assert history.status_code == 200 and history.json()["pagination"]["totalItems"] == 1


def test_new_intent_does_not_reuse_stale_run_with_matching_inputs(tmp_path):
    with grading_demo(tmp_path) as (client, _provider, submission, answer_set, snapshot, retrievals):
        url = f"/api/v1/submissions/{submission['id']}/grading-runs"
        body = grading_body(submission, answer_set, snapshot, retrievals)
        first = client.post(url, headers={"Idempotency-Key": "stale-first"}, json=body)
        assert first.status_code == 202
        old_id = first.json()["gradingRunId"]
        assert settled_grading(client, submission["id"], old_id)["status"] == "complete"
        store = client.app.state.store
        with store.transaction() as db:
            old_run = store.get(db, old_id, "grading-run")
            old_run["isStale"] = True
            store.save(db, "grading-run", old_run)

        # A replay stays idempotent, but a new intent starts a fresh run.
        replay = client.post(url, headers={"Idempotency-Key": "stale-first"}, json=body)
        assert replay.json()["gradingRunId"] == old_id
        fresh = client.post(url, headers={"Idempotency-Key": "stale-second"}, json=body)
        assert fresh.status_code == 202, fresh.text
        new_id = fresh.json()["gradingRunId"]
        assert new_id != old_id
        new_run = settled_grading(client, submission["id"], new_id)
        assert new_run["status"] == "complete" and not new_run["isStale"]


def test_unknown_outcome_requires_explicit_retry_and_only_retries_selected_question(tmp_path):
    calls = {"grades": 0}
    provider = FakeLLM()

    def responder(output_cls, args):
        from rag_tests.support import default_response
        from src.grading.schemas import GradingResult

        if output_cls is GradingResult:
            calls["grades"] += 1
            if calls["grades"] == 1:
                raise CorrectionError("NETWORK_ERROR")
        return default_response(output_cls, args)

    provider.responder = responder
    with grading_demo(tmp_path, provider) as (client, _provider, submission, answer_set, snapshot, retrievals):
        response = client.post(
            f"/api/v1/submissions/{submission['id']}/grading-runs",
            headers={"Idempotency-Key": "grade-unknown"},
            json=grading_body(submission, answer_set, snapshot, retrievals),
        )
        assert response.status_code == 202, response.text
        run_id = response.json()["gradingRunId"]
        run = settled_grading(client, submission["id"], run_id)
        assert run["status"] == "unknown_outcome"
        assert run["questions"][0]["status"] == "unknown_outcome"
        assert run["questions"][1]["status"] == "pending"
        duplicate = client.post(
            f"/api/v1/submissions/{submission['id']}/grading-runs",
            headers={"Idempotency-Key": "grade-unknown-second-key"},
            json=grading_body(submission, answer_set, snapshot, retrievals),
        )
        assert duplicate.status_code == 202 and duplicate.json()["gradingRunId"] == run_id
        assert calls["grades"] == 1

        retry = client.post(
            f"/api/v1/submissions/{submission['id']}/grading-runs/{run_id}/retries",
            headers={"Idempotency-Key": "grade-retry-q1"},
            json={"revision": submission["revision"], "questionIds": ["q1"]},
        )
        assert retry.status_code == 202, retry.text
        run = settled_grading(client, submission["id"], run_id)
        assert run["status"] == "partial"
        assert run["questions"][0]["status"] == "complete"
        assert len(run["questions"][0]["attempts"]) == 2
        assert run["questions"][1]["status"] == "pending"

        retry_no_answer = client.post(
            f"/api/v1/submissions/{submission['id']}/grading-runs/{run_id}/retries",
            headers={"Idempotency-Key": "grade-retry-q2"},
            json={"revision": submission["revision"], "questionIds": ["q2"]},
        )
        assert retry_no_answer.status_code == 202, retry_no_answer.text
        run = settled_grading(client, submission["id"], run_id)
        assert run["status"] == "complete" and run["questions"][1]["status"] == "noAnswer"
        assert calls["grades"] == 2


def test_startup_marks_dispatched_question_unknown_without_redispatching(tmp_path):
    provider = FakeLLM()
    app = create_app(tmp_path, grading_adapter_factory=lambda: None)
    submission_id = "submission-startup"
    run_id = "grading-startup"
    with app.state.store.transaction() as db:
        app.state.store.save(
            db,
            "submission",
            {"id": submission_id, "examId": "exam-demo", "revision": 2, "active": True, "currentDocumentSnapshotId": "doc"},
        )
        app.state.store.save(
            db,
            "grading-run",
            {
                "id": run_id,
                "submissionId": submission_id,
                "examId": "exam-demo",
                "revision": 2,
                "answerSetRevisionId": "answers",
                "documentSnapshotId": "doc",
                "rubricRevisionId": "rubric",
                "rubricRevisionHash": "a" * 64,
                "knowledgeSnapshotId": "knowledge",
                "knowledgeManifestHash": "b" * 64,
                "status": "running",
                "activeQuestionId": "q1",
                "questions": [
                    {
                        "questionId": "q1",
                        "status": "running",
                        "attempts": [{"number": 1, "status": "dispatching"}],
                    },
                    {"questionId": "q2", "status": "pending", "attempts": []},
                ],
                "job": {"type": "grading", "status": "running", "errorCode": None},
            },
        )

    with TestClient(app) as client:
        run = client.get(f"/api/v1/submissions/{submission_id}/grading-runs/{run_id}").json()
        assert run["questions"][0]["status"] == "unknown_outcome"
        assert run["questions"][1]["status"] == "pending"
        assert run["job"]["status"] == "interrupted"
        assert provider.calls == []


def test_input_change_during_provider_call_marks_completed_result_stale(tmp_path):
    started = Event()
    release = Event()
    provider = FakeLLM()

    def responder(output_cls, args):
        from rag_tests.support import default_response
        from src.grading.schemas import GradingResult

        if output_cls is GradingResult:
            started.set()
            assert release.wait(5)
        return default_response(output_cls, args)

    provider.responder = responder
    with grading_demo(tmp_path, provider) as (client, _provider, submission, answer_set, snapshot, retrievals):
        response = client.post(
            f"/api/v1/submissions/{submission['id']}/grading-runs",
            headers={"Idempotency-Key": "grade-stale"},
            json=grading_body(submission, answer_set, snapshot, retrievals),
        )
        assert response.status_code == 202, response.text
        run_id = response.json()["gradingRunId"]
        assert started.wait(5)

        busy = client.post(
            "/api/v1/exams/exam-demo/knowledge-snapshots",
            headers={"Idempotency-Key": "index-while-grading"},
        )
        assert busy.status_code == 409 and busy.json()["error"]["code"] == "JOB_BUSY"
        changed_sources = upload_material(
            client,
            "exam-demo",
            "new-reference.md",
            b"A new source version arrived during grading.",
            "grading-ref-changed",
        )
        assert changed_sources.status_code == 201
        release.set()

        run = settled_grading(client, submission["id"], run_id)
        assert run["status"] == "complete" and run["isStale"] is True
        assert run["questions"][0]["status"] == "complete"
        current_submission = client.get(f"/api/v1/submissions/{submission['id']}").json()
        assert current_submission["currentAnswerSetRevisionId"] == answer_set["id"]
