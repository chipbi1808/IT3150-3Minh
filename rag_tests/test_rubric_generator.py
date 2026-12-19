import dataclasses
import json

import pytest

from src.pipeline.exam_parser import parse_exam_text
from src.rubric.generator import RubricGenerator

QA = parse_exam_text(
    "# Bài làm\n- exam_id: rubric-test\n\n## Câu 1\n**Đề bài:** Overfitting là gì? Nêu cách giảm overfitting.\n**Điểm tối đa:** 3\n**Bài làm:** x\n"
).questions[0]

ANSWER_KEY = """# Đáp án

## Câu 1: Overfitting

Overfitting: sai số train thấp, test cao (1.5 điểm). Cách giảm overfitting: regularization, early stopping (1.5 điểm).
"""


@pytest.fixture
def collection(kb, md_file):
    kb.create_collection("ml101")
    kb.add_documents("ml101", [md_file])
    return "ml101"


def test_generated_rubric_is_cached(kb, llm, fake_llm, collection):
    gen = RubricGenerator(llm, kb=kb)
    hits = kb.retrieve(collection, QA.question)
    record = gen.get(collection, QA, hits)
    assert record.source == "generated"
    assert sum(c.points for c in record.rubric.criteria) == 3
    assert record.rubric.criteria[0].evidence == [hits[0]["chunk_id"]]
    assert gen.cache_path(collection, QA).exists()

    again = RubricGenerator(llm, kb=kb).get(collection, QA, hits)
    assert again == record
    assert fake_llm.count("Rubric") == 1

    gen.get(collection, QA, hits, refresh=True)
    assert fake_llm.count("Rubric") == 2


def test_cache_fingerprint_tracks_collection_manifest(kb, llm, fake_llm, collection, tmp_path):
    gen = RubricGenerator(llm, kb=kb)
    hits = kb.retrieve(collection, QA.question)
    first = gen.get(collection, QA, hits)

    unrelated = tmp_path / "unrelated.md"
    unrelated.write_text("# Khác biệt\nNội dung không liên quan đến câu hỏi này.", encoding="utf-8")
    kb.add_documents(collection, [unrelated])
    second = gen.get(collection, QA, hits)

    assert first.input_fingerprint != second.input_fingerprint
    assert second.context_chunk_ids == first.context_chunk_ids
    # The generator cache invalidates while the lower-level prompt cache avoids a duplicate API call.
    assert fake_llm.count("Rubric") == 1


def test_cache_fingerprint_tracks_max_score_and_model(kb, llm, fake_llm, collection):
    hits = kb.retrieve(collection, QA.question)
    original = RubricGenerator(llm, kb=kb).get(collection, QA, hits)
    changed_score_qa = dataclasses.replace(QA, max_score=4.0)
    changed_score = RubricGenerator(llm, kb=kb).get(collection, changed_score_qa, hits)
    other_config = dataclasses.replace(llm.config, model="fake-deepseek-v2")
    other_llm = type(llm)(other_config, llm=fake_llm)
    changed_model = RubricGenerator(other_llm, kb=kb).get(collection, changed_score_qa, hits)

    assert len({original.input_fingerprint, changed_score.input_fingerprint, changed_model.input_fingerprint}) == 3
    assert sum(c.points for c in changed_score.rubric.criteria) == 4.0


def test_cache_fingerprint_tracks_prompt_revision(kb, llm, collection, monkeypatch):
    from llama_index.core.prompts import PromptTemplate

    import src.rubric.generator as generator_module

    gen = RubricGenerator(llm, kb=kb)
    hits = kb.retrieve(collection, QA.question)
    original = gen.get(collection, QA, hits)
    monkeypatch.setattr(
        generator_module,
        "RUBRIC_PROMPT",
        PromptTemplate(template=generator_module.RUBRIC_PROMPT.template + "\nRevision two."),
    )

    revised = gen.get(collection, QA, hits)

    assert revised.input_fingerprint != original.input_fingerprint


def test_cache_fingerprint_tracks_collection_recreation(kb, llm, collection, md_file):
    gen = RubricGenerator(llm, kb=kb)
    first = gen.get(collection, QA, kb.retrieve(collection, QA.question))

    kb.delete_collection(collection)
    kb.create_collection(collection)
    kb.add_documents(collection, [md_file])
    second = gen.get(collection, QA, kb.retrieve(collection, QA.question))

    assert second.input_fingerprint != first.input_fingerprint


def test_stale_retrieval_hits_are_not_used_after_document_deletion(kb, llm, collection):
    gen = RubricGenerator(llm, kb=kb)
    hits = kb.retrieve(collection, QA.question)
    first = gen.get(collection, QA, hits)
    original_id = hits[0]["chunk_id"]
    kb.delete_document(collection, hits[0]["doc_id"])

    record = gen.get(collection, QA, hits)

    assert record.input_fingerprint != first.input_fingerprint
    assert original_id not in record.context_chunk_ids
    assert all(original_id not in criterion.evidence for criterion in record.rubric.criteria)
    assert any("no longer in current knowledge snapshot" in issue for issue in record.issues)


def test_cache_is_per_collection(kb, llm, fake_llm, collection, md_file):
    kb.create_collection("other")
    kb.add_documents("other", [md_file])
    gen = RubricGenerator(llm, kb=kb)
    # Same hits for both: the hash embedding has score ties that HNSW may order differently per collection.
    hits = kb.retrieve(collection, QA.question)
    gen.get(collection, QA, hits)
    record = gen.get("other", QA, hits)
    assert record.collection == "other"
    assert gen.cache_path("other", QA) != gen.cache_path(collection, QA)
    assert gen.cache_path("other", QA).exists() and gen.cache_path(collection, QA).exists()
    # Same prompt text => the second rubric comes from the LLM response cache, not a new call.
    assert fake_llm.count("Rubric") == 1


def test_answer_key_is_used_first(kb, llm, fake_llm, collection, tmp_path):
    key = tmp_path / "dap_an.md"
    key.write_text(ANSWER_KEY, encoding="utf-8")
    assert kb.add_documents(collection, [key], doc_type="dap_an")[0]["status"] == "added"

    hits = kb.retrieve(collection, QA.question, doc_type="tai_lieu")
    record = RubricGenerator(llm, kb=kb).get(collection, QA, hits)
    assert record.source == "document"
    context = fake_llm.calls[0][1]["context"]
    assert context.index("(dap_an;") < context.index("(tai_lieu;")


def test_hand_edited_rubric_is_used_without_llm(kb, llm, fake_llm, collection):
    gen = RubricGenerator(llm, kb=kb)
    hits = kb.retrieve(collection, QA.question)
    path = gen.cache_path(collection, QA)
    gen.get(collection, QA, hits)

    data = json.loads(path.read_text(encoding="utf-8"))
    data["rubric"]["criteria"][0]["description"] = "Giảng viên sửa"
    data["rubric"]["criteria"][0]["points"] = 3.0  # sum is now 4.5 != 3
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    record = gen.get(collection, QA, hits)
    assert record.rubric.criteria[0].description == "Giảng viên sửa"
    assert sum(c.points for c in record.rubric.criteria) == pytest.approx(4.5)
    assert any("expected 3" in i for i in record.issues)
    assert fake_llm.count("Rubric") == 1


def test_invalid_cache_file_regenerates(kb, llm, fake_llm, collection):
    gen = RubricGenerator(llm, kb=kb)
    path = gen.cache_path(collection, QA)
    path.parent.mkdir(parents=True)
    path.write_text("{}", encoding="utf-8")
    gen.get(collection, QA, kb.retrieve(collection, QA.question))
    assert fake_llm.count("Rubric") == 1
    assert json.loads(path.read_text(encoding="utf-8"))["question_hash"] == QA.question_hash


def test_legacy_cache_without_fingerprint_is_refreshed(kb, llm, fake_llm, collection):
    gen = RubricGenerator(llm, kb=kb)
    hits = kb.retrieve(collection, QA.question)
    gen.get(collection, QA, hits)
    path = gen.cache_path(collection, QA)
    data = json.loads(path.read_text(encoding="utf-8"))
    data.pop("input_fingerprint")
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    record = gen.get(collection, QA, hits)

    assert record.input_fingerprint
    assert "input_fingerprint" in json.loads(path.read_text(encoding="utf-8"))
    assert fake_llm.count("Rubric") == 1
