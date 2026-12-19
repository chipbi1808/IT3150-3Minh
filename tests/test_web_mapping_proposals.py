"""Mapping proposal API: exact Unicode spans, stale detection, never auto-publishes (U10)."""
from fastapi.testclient import TestClient

from src.web_api.app import create_app
from tests.test_web_grading_runs import grading_demo


def test_mapping_proposal_creates_draft_without_modifying_answerset_and_detects_stale(tmp_path):
    with grading_demo(tmp_path) as (client, _provider, sub, mapping, snapshot, _retrievals):
        sub_id = sub["id"]
        url = f"/api/v1/submissions/{sub_id}/mapping-proposals"
        text = "Câu 1: Đáp án câu một 😀\n"
        resp = client.post(
            url,
            json={
                "markdown": text,
                "rubricRevisionId": mapping["rubricRevisionId"],
                "useLlm": False,
            },
            headers={"Idempotency-Key": "prop-1"},
        )
        assert resp.status_code == 201
        proposal = resp.json()
        assert proposal["questions"][0]["status"] == "proposed"
        span = proposal["questions"][0]["spans"][0]
        assert text[span["start"]:span["end"]] == "Câu 1: Đáp án câu một 😀\n"
        # AnswerSet must remain untouched
        assert client.get(f"/api/v1/submissions/{sub_id}").json()["currentAnswerSetRevisionId"] == mapping["id"]

        # GET with different textHash reports stale=True
        listed = client.get(url, params={"textHash": "0" * 64}).json()
        assert listed["latest"]["stale"] is True

        # Exam deletion cleans up mapping-proposal
        assert client.delete(f"/api/v1/exams/{sub['examId']}").status_code == 200
        with client.app.state.store.transaction() as db:
            assert not client.app.state.store.list(db, "mapping-proposal")
