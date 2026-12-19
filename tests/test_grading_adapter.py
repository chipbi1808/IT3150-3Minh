from decimal import Decimal
import hashlib

import pytest

from rag_tests.support import FakeLLM
from src.grading.adapter import GradingAdapter, QuestionGradingInput
from src.grading.config import GradingConfig
from src.grading.grader import Grader
from src.grading.llm import StructuredLLM


def official_input(fake_llm, tmp_path):
    answer = "Học có giám sát dùng dữ liệu có nhãn."
    rubric = {
        "id": "rubric-r2",
        "hash": "a" * 64,
        "questions": [
            {
                "id": "q-stable-9",
                "prompt": "Giải thích sự khác nhau giữa học có giám sát và không giám sát.",
                "answer": "Có nhãn và không có nhãn.",
                "maxScore": "2.00",
                "criteria": [
                    {"id": "criterion-exact-A", "description": "Nêu việc có nhãn.", "maxScore": "1.25"},
                    {"id": "criterion-exact-B", "description": "Nêu việc không có nhãn.", "maxScore": "0.75"},
                ],
            }
        ],
    }
    question = {key: rubric["questions"][0][key] for key in ("id", "prompt", "maxScore")}
    return QuestionGradingInput.from_official(
        question=question,
        answer=answer,
        rubric_revision=rubric,
        answer_set_revision_id="answer-set-7",
        answer_set_hash="f" * 64,
        document_snapshot_id="document-3",
        document_content_hash="b" * 64,
        knowledge_snapshot_id="knowledge-5",
        knowledge_manifest_hash="c" * 64,
        retrieval_id="retrieval-11",
        input_fingerprint="d" * 64,
        answer_spans=[
            {
                "start": 0,
                "end": len(answer),
                "text": answer,
                "text_hash": hashlib.sha256(answer.encode()).hexdigest(),
            }
        ],
        evidence=[
            {
                "id": "evidence-1",
                "chunkId": "0123456789abcdef:0000",
                "sourceId": "material-version-2",
                "sourceHash": "e" * 64,
                "sourceName": "lecture.md",
                "score": 0.8,
                "locator": {"kind": "section", "section": "Học có giám sát"},
                "_quote": "Học có giám sát dùng dữ liệu có nhãn.",
            }
        ],
    )


def test_official_ids_and_decimal_points_reach_shared_grader_without_rubric_generation(tmp_path):
    provider = FakeLLM()
    config = GradingConfig(
        model="fake",
        api_key=None,
        temperature=0,
        llm_cache_dir=tmp_path / "llm",
        rubric_cache_dir=tmp_path / "rubric",
    )
    outcome = GradingAdapter(Grader(StructuredLLM(config, llm=provider))).grade(
        official_input(provider, tmp_path)
    )

    assert provider.count("Rubric") == 0
    assert provider.count("GradingResult") == 1
    assert [item.criterion_id for item in outcome.execution.grade.criteria] == [
        "criterion-exact-A",
        "criterion-exact-B",
    ]
    assert [item.max_score for item in outcome.inputs.criteria] == [Decimal("1.25"), Decimal("0.75")]
    assert outcome.execution.grade.status == "ok"
    assert outcome.execution.grade.criteria[0].answer_quotes == ["Học có giám sát dùng dữ liệu có nhãn."]
    assert outcome.execution.raw_response["criteria"][0]["criterion_id"] == "criterion-exact-A"
    assert outcome.inputs.rubric_revision_id == "rubric-r2"
    assert outcome.inputs.rubric_revision_hash == "a" * 64
    assert outcome.inputs.answer_set_hash == "f" * 64
    assert outcome.inputs.evidence[0].source_material_id == "material-version-2"
    assert outcome.inputs.evidence[0].page is None
    assert outcome.inputs.max_score == Decimal("2.00")
    assert outcome.inputs.answer_spans[0].text == outcome.inputs.answer


def test_official_adapter_rejects_modified_question_or_criterion_total(tmp_path):
    inputs = official_input(FakeLLM(), tmp_path)
    changed = inputs.model_dump()
    changed["criteria"] = list(changed["criteria"])
    changed["criteria"][0]["max_score"] = Decimal("1.2")
    with pytest.raises(ValueError, match="criterion maxima"):
        QuestionGradingInput.model_validate(changed)

    with pytest.raises(ValueError, match="differs from the pinned"):
        QuestionGradingInput.from_official(
            question={"id": "q-stable-9", "prompt": "edited", "maxScore": "2.00"},
            answer="x",
            rubric_revision={
                "id": "r",
                "hash": "a" * 64,
                "questions": [
                    {
                        "id": "q-stable-9",
                        "prompt": "official",
                        "maxScore": "2.00",
                        "criteria": [
                            {"id": "a", "description": "A", "maxScore": "1"},
                            {"id": "b", "description": "B", "maxScore": "1"},
                        ],
                    }
                ],
            },
            evidence=[],
        )


def test_answer_quotes_must_be_exact_pinned_answer_substrings(tmp_path):
    provider = FakeLLM(
        responder=lambda output_cls, _args: output_cls.model_validate(
            {
                "criteria": [
                    {
                        "criterion_id": "criterion-exact-A",
                        "score": 1,
                        "comment": "Có ý đúng.",
                        "evidence": ["0123456789abcdef:0000"],
                        "answer_quotes": ["trích dẫn bị bịa"],
                    },
                    {
                        "criterion_id": "criterion-exact-B",
                        "score": 0,
                        "comment": "Thiếu ý.",
                        "evidence": ["0123456789abcdef:0000"],
                        "answer_quotes": ["Học có giám sát dùng dữ liệu có nhãn."],
                    },
                ],
                "total_score": 1,
                "feedback": "Cần xem lại.",
            }
        )
    )
    config = GradingConfig(
        model="fake",
        api_key=None,
        temperature=0,
        llm_cache_dir=tmp_path / "llm",
        rubric_cache_dir=tmp_path / "rubric",
    )
    result = GradingAdapter(Grader(StructuredLLM(config, llm=provider))).grade(
        official_input(provider, tmp_path)
    ).execution.grade

    assert result.status == "needs_review"
    assert result.criteria[0].answer_quotes == []
    assert any("exact substring" in issue for issue in result.issues)
