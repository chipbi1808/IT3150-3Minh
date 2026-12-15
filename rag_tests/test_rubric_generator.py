import json

import pytest

from src.pipeline.exam_parser import parse_exam_text
from src.rubric.generator import RubricGenerator

QA = parse_exam_text(
    "## Câu 1\n**Đề bài:** Overfitting là gì? Nêu cách giảm overfitting.\n**Điểm tối đa:** 3\n**Bài làm:** x\n"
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
    assert sum(c.points for c in record.rubric.criteria) == pytest.approx(3)
    assert any("rescaled" in i for i in record.issues)
    assert fake_llm.count("Rubric") == 1


def test_invalid_cache_file_regenerates(kb, llm, fake_llm, collection):
    gen = RubricGenerator(llm, kb=kb)
    path = gen.cache_path(collection, QA)
    path.parent.mkdir(parents=True)
    path.write_text("{}", encoding="utf-8")
    gen.get(collection, QA, kb.retrieve(collection, QA.question))
    assert fake_llm.count("Rubric") == 1
    assert json.loads(path.read_text(encoding="utf-8"))["question_hash"] == QA.question_hash
