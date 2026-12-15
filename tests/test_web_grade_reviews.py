"""Teacher review revisions and explicit, version-checked finalization."""

from tests.test_web_grading_runs import grading_body, grading_demo, settled_grading
from fastapi.testclient import TestClient


def create_run(client, submission, answer_set, snapshot, retrievals, key="review-grade"):
    response = client.post(
        f"/api/v1/submissions/{submission['id']}/grading-runs",
        headers={"Idempotency-Key": key},
        json=grading_body(submission, answer_set, snapshot, retrievals),
    )
    assert response.status_code == 202, response.text
    return settled_grading(client, submission["id"], response.json()["gradingRunId"])


def review_body(submission, run, *, review_revision=0, override=None, issues=None):
    values = {
        "q1": {"q1c1": None, "q1c2": None},
        "q2": {"q2c1": None},
    }
    if override:
        values[override[0]][override[1]] = override[2]
    return {
        "submissionRevision": submission["revision"],
        "reviewRevision": review_revision,
        "runOutputFingerprint": run["resultFingerprint"],
        "questions": [
            {
                "questionId": question_id,
                "criteria": [
                    {"criterionId": criterion_id, **({"score": value[0], "rationale": value[1]} if isinstance(value, tuple) else ({"score": value} if value is not None else {}) )}
                    for criterion_id, value in criteria.items()
                ],
            }
            for question_id, criteria in values.items()
        ],
        "issues": issues or [],
    }


def save_review(client, submission, run, body, key):
    return client.put(
        f"/api/v1/submissions/{submission['id']}/grading-runs/{run['id']}/reviews",
        headers={"Idempotency-Key": key},
        json=body,
    )


def finalize(client, submission, run, review, key):
    return client.post(
        f"/api/v1/submissions/{submission['id']}/grading-runs/{run['id']}/finalizations",
        headers={"Idempotency-Key": key},
        json={
            "submissionRevision": submission["revision"],
            "reviewId": review["reviewId"],
            "reviewRevision": review["revisionNumber"],
            "runOutputFingerprint": run["resultFingerprint"],
        },
    )


def test_review_override_and_zero_score_finalize_idempotently(tmp_path):
    app_to_restart = None
    submission_id = None
    finalization_id = None
    with grading_demo(tmp_path) as (client, _provider, submission, answer_set, snapshot, retrievals):
        app_to_restart = client.app
        submission_id = submission["id"]
        run = create_run(client, submission, answer_set, snapshot, retrievals)
        body = review_body(
            submission,
            run,
            override=("q1", "q1c1", ("2", "Đã đối chiếu phép lập luận trên bài.")),
        )
        no_reason = review_body(submission, run, override=("q1", "q1c1", "2"))
        rejected = save_review(client, submission, run, no_reason, "review-override-no-reason")
        assert rejected.status_code == 422
        assert rejected.json()["error"]["code"] == "GRADE_OVERRIDE_REASON_REQUIRED"
        excessive_precision = review_body(submission, run, override=("q1", "q1c1", ("1.23456", "test")))
        rejected = save_review(client, submission, run, excessive_precision, "review-score-too-precise")
        assert rejected.status_code == 422
        assert rejected.json()["error"]["code"] == "INVALID_REVIEW_SCORE"
        saved = save_review(client, submission, run, body, "review-v1")
        assert saved.status_code == 201, saved.text
        review_id = saved.json()["reviewId"]
        history = client.get(f"/api/v1/submissions/{submission['id']}/grading-runs/{run['id']}/reviews").json()
        review = history["data"][0]
        assert review["status"] == "ready"
        assert review["actor"] == "local-reviewer"
        assert review["revisionNumber"] == 1
        q1 = review["questions"][0]
        assert q1["criteria"][0]["origin"] == "override"
        assert q1["criteria"][0]["rationale"] == "Đã đối chiếu phép lập luận trên bài."
        assert review["questions"][1]["finalScore"] == "0"
        stale_revision = save_review(client, submission, run, body, "review-old-revision")
        assert stale_revision.status_code == 409
        assert stale_revision.json()["error"]["code"] == "GRADE_REVIEW_REVISION_STALE"

        first = finalize(client, submission, run, saved.json(), "finalize-v1")
        assert first.status_code == 201, first.text
        repeated = finalize(client, submission, run, saved.json(), "finalize-v1")
        assert repeated.status_code == 201 and repeated.json() == first.json()
        another_key = finalize(client, submission, run, saved.json(), "finalize-another-key")
        assert another_key.status_code == 201 and another_key.json() == first.json()
        current = client.get(f"/api/v1/submissions/{submission['id']}").json()
        assert current["aiScore"] == "3"
        assert current["finalScore"] == "3.5"
        assert current["currentFinalizationId"] == first.json()["finalizationId"]
        final_history = client.get(f"/api/v1/submissions/{submission['id']}/grade-finalizations").json()
        assert final_history["pagination"]["totalItems"] == 1
        assert final_history["data"][0]["hash"]
        assert final_history["data"][0]["reviewId"] == review_id
        finalization_id = first.json()["finalizationId"]

    with TestClient(app_to_restart) as restarted:
        final_history = restarted.get(f"/api/v1/submissions/{submission_id}/grade-finalizations").json()
        current = restarted.get(f"/api/v1/submissions/{submission_id}").json()
        assert final_history["pagination"]["totalItems"] == 1
        assert final_history["data"][0]["id"] == finalization_id
        assert current["currentFinalizationId"] == finalization_id
        assert current["finalScore"] == "3.5"


def test_missing_ai_result_requires_manual_score_reason_and_issue_resolution(tmp_path):
    with grading_demo(tmp_path) as (client, _provider, submission, answer_set, snapshot, retrievals):
        run = create_run(client, submission, answer_set, snapshot, retrievals)
        with client.app.state.store.transaction() as db:
            stored = client.app.state.store.get(db, run["id"], "grading-run")
            question = next(item for item in stored["questions"] if item["questionId"] == "q1")
            question.update(
                status="needs_review",
                result={"totalScore": None, "maxScore": "6", "criteria": [], "feedback": "", "issues": ["NO_EVIDENCE"]},
            )
            client.app.state.store.save(db, "grading-run", stored)
        run = client.get(f"/api/v1/submissions/{submission['id']}/grading-runs/{run['id']}").json()
        body = review_body(submission, run, issues=[{"questionId": "q1", "issueIndex": 0, "resolved": False}])
        body["questions"][0]["criteria"] = [
            {"criterionId": "q1c1", "score": "2"},
            {"criterionId": "q1c2", "score": "2", "rationale": "Chấm thủ công theo rubric."},
        ]
        missing_reason = save_review(client, submission, run, body, "manual-missing-reason")
        assert missing_reason.status_code == 422
        assert missing_reason.json()["error"]["code"] == "MANUAL_GRADE_PROVENANCE_REQUIRED"

        body["questions"][0]["criteria"][0]["rationale"] = "Đã so ảnh gốc và chấm thủ công theo rubric."
        body["issues"][0]["resolved"] = True
        body["issues"][0]["rationale"] = "Đã xử lý thủ công do không có evidence truy xuất."
        saved = save_review(client, submission, run, body, "manual-review")
        assert saved.status_code == 201, saved.text
        review = client.get(f"/api/v1/submissions/{submission['id']}/grading-runs/{run['id']}/reviews").json()["data"][0]
        assert review["status"] == "ready"
        assert review["questions"][0]["aiScore"] is None
        assert review["questions"][0]["criteria"][0]["finalScore"] == "2"
        result = finalize(client, submission, run, saved.json(), "manual-finalize")
        assert result.status_code == 201, result.text
        current = client.get(f"/api/v1/submissions/{submission['id']}").json()
        assert current["aiScore"] is None
        assert current["finalScore"] == "4"


def test_unresolved_issue_and_missing_scores_cannot_finalize(tmp_path):
    with grading_demo(tmp_path) as (client, _provider, submission, answer_set, snapshot, retrievals):
        run = create_run(client, submission, answer_set, snapshot, retrievals)
        with client.app.state.store.transaction() as db:
            stored = client.app.state.store.get(db, run["id"], "grading-run")
            stored["questions"][0]["result"]["issues"] = ["CHECK_SOURCE"]
            stored["questions"][0]["status"] = "needs_review"
            client.app.state.store.save(db, "grading-run", stored)
        run = client.get(f"/api/v1/submissions/{submission['id']}/grading-runs/{run['id']}").json()
        body = review_body(submission, run, issues=[{"questionId": "q1", "issueIndex": 0, "resolved": False}])
        saved = save_review(client, submission, run, body, "unresolved-issue-review")
        assert saved.status_code == 201, saved.text
        review = client.get(f"/api/v1/submissions/{submission['id']}/grading-runs/{run['id']}/reviews").json()["data"][0]
        assert review["status"] == "draft"
        assert review["hasUnresolvedIssues"] is True
        response = finalize(client, submission, run, saved.json(), "unresolved-finalize")
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "GRADE_REVIEW_NOT_FINALIZABLE"
        assert client.get(f"/api/v1/submissions/{submission['id']}").json().get("finalScore") is None


def test_source_change_between_review_and_finalize_is_rejected(tmp_path):
    with grading_demo(tmp_path) as (client, _provider, submission, answer_set, snapshot, retrievals):
        run = create_run(client, submission, answer_set, snapshot, retrievals)
        body = review_body(submission, run)
        saved = save_review(client, submission, run, body, "fresh-review")
        assert saved.status_code == 201, saved.text
        changed = client.post(
            "/api/v1/exams/exam-demo/materials?kind=reference",
            headers={"Idempotency-Key": "add-after-review"},
            files={"file": ("new-source.md", b"New exam source version.", "text/markdown")},
        )
        assert changed.status_code == 201, changed.text
        response = finalize(client, submission, run, saved.json(), "stale-finalize")
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "GRADING_INPUT_STALE"
        assert client.get(f"/api/v1/submissions/{submission['id']}").json().get("finalScore") is None
