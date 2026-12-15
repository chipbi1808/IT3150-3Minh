"""Current-input checks for review edits, model configuration and late run updates."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import pytest

from tests.test_web_grade_reviews import create_run, review_body, save_review, finalize
from tests.test_web_grading_runs import grading_demo
from tests.test_web_retrieval import rubric_questions
from tests.test_web_answer_sets import publish_rubric
from tests.test_web_retrieval import upload_material


def test_model_configuration_change_marks_run_stale_and_blocks_review(tmp_path):
    with grading_demo(tmp_path) as (client, _provider, submission, answer_set, snapshot, retrievals):
        run = create_run(client, submission, answer_set, snapshot, retrievals)
        with client.app.state.store.transaction() as db:
            stored = client.app.state.store.get(db, run["id"], "grading-run")
            stored["gradingConfig"]["model"] = "changed-after-run"
            client.app.state.store.save(db, "grading-run", stored)
        latest = client.get(f"/api/v1/submissions/{submission['id']}/grading-runs/{run['id']}").json()
        assert latest["isStale"] is True
        response = save_review(client, submission, latest, review_body(submission, latest), "review-stale-config")
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "GRADING_INPUT_STALE"


def test_result_change_after_review_blocks_finalization(tmp_path):
    with grading_demo(tmp_path) as (client, _provider, submission, answer_set, snapshot, retrievals):
        run = create_run(client, submission, answer_set, snapshot, retrievals)
        saved = save_review(client, submission, run, review_body(submission, run), "review-before-late-result")
        assert saved.status_code == 201, saved.text
        with client.app.state.store.transaction() as db:
            stored = client.app.state.store.get(db, run["id"], "grading-run")
            stored["questions"][0]["result"]["feedback"] = "Late result changed after the review was saved."
            client.app.state.store.save(db, "grading-run", stored)
        latest = client.get(f"/api/v1/submissions/{submission['id']}/grading-runs/{run['id']}").json()
        assert latest["resultFingerprint"] != run["resultFingerprint"]
        response = finalize(client, submission, latest, saved.json(), "finalize-old-result")
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "GRADING_RESULT_STALE"


def test_rubric_publication_between_review_and_finalize_is_stale(tmp_path):
    with grading_demo(tmp_path) as (client, _provider, submission, answer_set, snapshot, retrievals):
        run = create_run(client, submission, answer_set, snapshot, retrievals)
        saved = save_review(client, submission, run, review_body(submission, run), "review-before-rubric-change")
        assert saved.status_code == 201, saved.text
        publish_rubric(client, questions=rubric_questions(), key="publish-rubric-during-review")
        response = finalize(client, submission, run, saved.json(), "finalize-old-rubric")
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "GRADING_INPUT_STALE"
        assert client.get(f"/api/v1/submissions/{submission['id']}").json().get("finalScore") is None


@pytest.mark.parametrize("change", ["draft", "mapping", "document_bytes", "source_bytes", "inactive", "revision", "knowledge", "index_generation", "prompt"])
def test_each_current_input_pin_independently_blocks_finalization(tmp_path, change):
    with grading_demo(tmp_path) as (client, _provider, sub, mapping, snapshot, retrievals):
        run = create_run(client, sub, mapping, snapshot, retrievals)
        review = save_review(client, sub, run, review_body(sub, run), "review-before-pin-change")
        assert review.status_code == 201
        store = client.app.state.store
        with store.transaction() as db:
            value = store.get(db, sub["id"], "submission")
            if change == "draft":
                value["hasUnpublishedChanges"] = True
            elif change == "mapping":
                value["currentAnswerSetRevisionId"] = None
            elif change == "inactive":
                value["active"] = False
            elif change == "revision":
                value["revision"] += 1
            elif change == "document_bytes":
                document = store.get(db, value["currentDocumentSnapshotId"], "document")
                store.path(document["path"]).write_text("Changed approved bytes", encoding="utf-8")
            elif change == "source_bytes":
                source = next(item for item in store.list(db, "exam-material") if item["kind"] == "reference")
                store.path(source["path"]).write_text("Tampered source bytes", encoding="utf-8")
            elif change == "knowledge":
                exam = store.get(db, sub["examId"], "exam")
                exam["retrievalReady"] = False
                store.save(db, "exam", exam)
            elif change == "index_generation":
                knowledge = store.get(db, snapshot["id"], "knowledge-snapshot")
                knowledge["generationId"] = "replaced-generation"
                store.save(db, "knowledge-snapshot", knowledge)
            elif change == "prompt":
                stored_run = store.get(db, run["id"], "grading-run")
                stored_run["promptHash"] = "0" * 64
                store.save(db, "grading-run", stored_run)
            store.save(db, "submission", value)
        rejected = finalize(client, sub, run, review.json(), "finalize-pin-changed")
        assert rejected.status_code == 409, rejected.text
        assert client.get(f"/api/v1/submissions/{sub['id']}/grade-finalizations").json()["data"] == []


def test_concurrent_source_publication_and_finalization_never_leave_current_stale_score(tmp_path):
    with grading_demo(tmp_path) as (client, _provider, sub, mapping, snapshot, retrievals):
        run = create_run(client, sub, mapping, snapshot, retrievals)
        review = save_review(client, sub, run, review_body(sub, run), "race-review")
        assert review.status_code == 201
        barrier = Barrier(2)

        def publish():
            barrier.wait(timeout=10)
            return upload_material(client, sub["examId"], "race.md", b"# Changed source\nNew reference", "race-source")

        def commit():
            barrier.wait(timeout=10)
            return finalize(client, sub, run, review.json(), "race-finalize")

        with ThreadPoolExecutor(max_workers=2) as executor:
            publish_result, finalize_result = [future.result(timeout=20) for future in (executor.submit(publish), executor.submit(commit))]
        assert publish_result.status_code == 201
        assert finalize_result.status_code in (201, 409)
        history = client.get(f"/api/v1/submissions/{sub['id']}/grade-finalizations").json()["data"]
        if finalize_result.status_code == 201:
            assert len(history) == 1
            assert history[0]["isStale"] is True
            assert history[0]["isCurrent"] is False
        else:
            assert history == []


def test_embedding_configuration_change_blocks_old_review(tmp_path, monkeypatch):
    from src.rag.knowledge_base import KnowledgeBase

    with grading_demo(tmp_path) as (client, _provider, sub, mapping, snapshot, retrievals):
        run = create_run(client, sub, mapping, snapshot, retrievals)
        review = save_review(client, sub, run, review_body(sub, run), "before-embedding-change")
        assert review.status_code == 201
        monkeypatch.setattr(KnowledgeBase, "_embedding_name", lambda self: "changed-embedding")
        latest = client.get(f"/api/v1/submissions/{sub['id']}/grading-runs/{run['id']}").json()
        assert latest["isStale"] is True
        rejected = finalize(client, sub, run, review.json(), "changed-embedding-finalize")
        assert rejected.status_code == 409
        assert rejected.json()["error"]["code"] == "GRADING_INPUT_STALE"
