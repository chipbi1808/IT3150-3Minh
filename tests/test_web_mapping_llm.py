"""LLM fallback for unresolved mapping questions: server re-anchoring & safety (U11)."""
import json
from fastapi.testclient import TestClient

from rag_tests.support import FakeLLM
from src.grading.config import GradingConfig
from src.grading.llm import StructuredLLM
from src.llm_correction.client import CorrectionError
from src.web_api.app import create_app
from tests.test_web_documents import services
from tests.test_web_submissions import upload


def _setup_two_question_exam(client):
    rubric = {
        "questions": [
            {"id": "q1", "number": 1, "prompt": "Giải phương trình", "maxScore": 5, "criteria": [{"id": "c1", "description": "Đúng", "maxScore": 5}]},
            {"id": "q2", "number": 2, "prompt": "Tính tích phân", "maxScore": 5, "criteria": [{"id": "c2", "description": "Đúng", "maxScore": 5}]},
        ]
    }
    res = client.post(
        "/api/v1/exams/exam-demo/materials?kind=rubric",
        headers={"Idempotency-Key": "rubric-2q"},
        files={"file": ("rubric.json", json.dumps(rubric).encode("utf-8"), "application/json")},
    )
    assert res.status_code == 201
    return res.json()["rubricRevisionId"]


def test_llm_fallback_anchors_exact_unique_quote_and_rejects_fabricated_or_ambiguous(tmp_path, monkeypatch):
    capture, restore, _provider = services(monkeypatch)
    text = "Phần không đánh số: tích phân bằng 5.\nLặp lại\nLặp lại\nCâu 1: x = 2.\n"

    def llm_fn(output_cls, args):
        return output_cls.model_validate({
            "suggestions": [
                {"questionId": "q2", "quote": "tích phân bằng 5.", "reason": "matching integral answer"},
                {"questionId": "q1", "quote": "Bịa hoàn toàn không có trong bài", "reason": "hallucinated"},
            ]
        })

    cfg = GradingConfig(api_key=None, model="fake-mapper", max_retries=0, llm_cache_dir=tmp_path / "cache")
    with TestClient(
        create_app(
            tmp_path,
            capture=capture,
            restore=restore,
            mapping_llm_factory=lambda: StructuredLLM(cfg, llm=FakeLLM(llm_fn)),
        )
    ) as client:
        rubric_id = _setup_two_question_exam(client)
        sub = upload(client).json()
        resp = client.post(
            f"/api/v1/submissions/{sub['id']}/mapping-proposals",
            json={"markdown": text, "rubricRevisionId": rubric_id, "useLlm": True},
            headers={"Idempotency-Key": "llm-map-1"},
        )
        assert resp.status_code == 201
        data = resp.json()
        q1 = next(q for q in data["questions"] if q["questionId"] == "q1")
        q2 = next(q for q in data["questions"] if q["questionId"] == "q2")
        assert q1["method"] == "rule"
        assert q1["spans"][0]["text"] == "Câu 1: x = 2.\n"
        assert q2["status"] == "proposed"
        assert q2["method"] == "llm_anchored"
        assert text[q2["spans"][0]["start"]:q2["spans"][0]["end"]] == "tích phân bằng 5."
        assert data["provenance"]["llm"]["model"] == "fake-mapper"

    # Ambiguous duplicate quote must be rejected -> unresolved
    def ambiguous_fn(output_cls, args):
        return output_cls.model_validate({
            "suggestions": [{"questionId": "q2", "quote": "Lặp lại", "reason": "ambiguous"}]
        })

    cfg_ambig = GradingConfig(api_key=None, model="fake-mapper", max_retries=0, llm_cache_dir=tmp_path / "ambig-cache")
    with TestClient(
        create_app(
            tmp_path / "ambig",
            capture=capture,
            restore=restore,
            mapping_llm_factory=lambda: StructuredLLM(cfg_ambig, llm=FakeLLM(ambiguous_fn)),
        )
    ) as client:
        rubric_id = _setup_two_question_exam(client)
        sub = upload(client).json()
        resp = client.post(
            f"/api/v1/submissions/{sub['id']}/mapping-proposals",
            json={"markdown": text, "rubricRevisionId": rubric_id, "useLlm": True},
            headers={"Idempotency-Key": "llm-map-ambig"},
        )
        assert resp.status_code == 201
        q2 = next(q for q in resp.json()["questions"] if q["questionId"] == "q2")
        assert q2["status"] == "unresolved"
        assert q2["reason"] == "QUOTE_AMBIGUOUS"


def test_llm_network_error_records_unknown_without_retry_and_keeps_rule_results(tmp_path, monkeypatch):
    capture, restore, _provider = services(monkeypatch)
    calls = {"count": 0}

    def broken_fn(output_cls, args):
        calls["count"] += 1
        raise CorrectionError("NETWORK_ERROR")

    cfg = GradingConfig(api_key=None, model="fake-mapper", max_retries=0, llm_cache_dir=tmp_path / "cache")
    with TestClient(
        create_app(
            tmp_path,
            capture=capture,
            restore=restore,
            mapping_llm_factory=lambda: StructuredLLM(cfg, llm=FakeLLM(broken_fn)),
        )
    ) as client:
        rubric_id = _setup_two_question_exam(client)
        sub = upload(client).json()
        resp = client.post(
            f"/api/v1/submissions/{sub['id']}/mapping-proposals",
            json={"markdown": "Câu 1: a\nPhần chưa rõ", "rubricRevisionId": rubric_id, "useLlm": True},
            headers={"Idempotency-Key": "llm-err"},
        )
        assert resp.status_code == 201
        assert calls["count"] == 1
        data = resp.json()
        assert data["questions"][0]["status"] == "proposed"
        assert data["questions"][1]["status"] == "unresolved"
        assert data["provenance"]["llm"]["status"] == "unknown_outcome"
