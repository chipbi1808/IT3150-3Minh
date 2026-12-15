import hashlib

import pytest

from src.rag.knowledge_base import (
    CollectionNotFoundError,
    DocumentNotFoundError,
    KnowledgeBase,
)
from rag_tests.support import HashEmbedding


def test_create_and_list_collections(kb):
    info = kb.create_collection("ml101")
    assert info["chunking"] == "heading"
    assert info["embedding_model"] == "test-hash-embedding"
    assert info["documents"] == 0
    kb.create_collection("ml101-window", chunking="window")
    assert [c["name"] for c in kb.list_collections()] == ["ml101", "ml101-window"]


def test_create_duplicate_and_invalid_names(kb):
    kb.create_collection("ml101")
    with pytest.raises(ValueError):
        kb.create_collection("ml101")
    assert kb.create_collection("ml101", exist_ok=True)["name"] == "ml101"
    for bad in ["", "-ml", "ml/101", "môn học", "a" * 70]:
        with pytest.raises(ValueError):
            kb.create_collection(bad)


def test_missing_collection(kb, md_file):
    with pytest.raises(CollectionNotFoundError):
        kb.add_documents("nope", [md_file])
    with pytest.raises(CollectionNotFoundError):
        kb.list_documents("nope")


def test_add_list_and_dedup(kb, md_file, docx_file, pptx_file, pdf_file):
    kb.create_collection("ml101")
    reports = kb.add_documents("ml101", [md_file, docx_file, pptx_file, pdf_file])
    assert [r["status"] for r in reports] == ["added"] * 4

    docs = kb.list_documents("ml101")
    assert {d["file_name"] for d in docs} == {"notes.md", "regression.docx", "slides.pptx", "trees.pdf"}
    by_name = {d["file_name"]: d for d in docs}
    assert by_name["slides.pptx"]["pages"] == 2
    assert by_name["notes.md"]["pages"] is None
    assert all(d["doc_type"] == "tai_lieu" for d in docs)

    # Same content under another name is still a duplicate.
    copy = md_file.with_name("notes_copy.md")
    copy.write_bytes(md_file.read_bytes())
    again = kb.add_documents("ml101", [md_file, copy])
    assert [r["status"] for r in again] == ["skipped", "skipped"]
    assert len(kb.list_documents("ml101")) == 4


def test_bad_file_does_not_abort_batch(kb, md_file, tmp_path):
    kb.create_collection("ml101")
    bad = tmp_path / "photo.png"
    bad.write_bytes(b"\x89PNG")
    reports = kb.add_documents("ml101", [bad, tmp_path / "missing.pdf", md_file])
    assert [r["status"] for r in reports] == ["error", "error", "added"]


def test_add_directory(kb, md_file, docx_file, tmp_path):
    (tmp_path / "ignored.png").write_bytes(b"\x89PNG")
    kb.create_collection("ml101")
    reports = kb.add_documents("ml101", [tmp_path])
    assert sorted(r["file_name"] for r in reports) == ["notes.md", "regression.docx"]


def test_collections_are_isolated(kb, md_file, docx_file):
    kb.create_collection("a")
    kb.create_collection("b")
    kb.add_documents("a", [md_file])
    kb.add_documents("b", [docx_file])
    assert {h["file_name"] for h in kb.retrieve("a", "hồi quy tuyến tính MSE", top_k=10)} == {"notes.md"}
    assert {h["file_name"] for h in kb.retrieve("b", "overfitting", top_k=10)} == {"regression.docx"}


def test_retrieve_returns_metadata(kb, md_file, pptx_file):
    kb.create_collection("ml101")
    kb.add_documents("ml101", [md_file, pptx_file])
    hits = kb.retrieve("ml101", "overfitting regularization early stopping", top_k=2)
    assert len(hits) == 2
    top = hits[0]
    assert top["file_name"] == "notes.md"
    assert top["section"] == "Đánh giá mô hình > Overfitting"
    assert top["chunk_id"].startswith(top["doc_id"] + ":")
    assert hits[0]["score"] >= hits[1]["score"]

    slide = kb.retrieve("ml101", "PCA giảm chiều thành phần chính", top_k=1)[0]
    assert (slide["file_name"], slide["page"], slide["section"]) == ("slides.pptx", 2, "PCA")


def test_retrieve_filters_by_doc_type(kb, md_file, docx_file):
    kb.create_collection("ml101")
    kb.add_documents("ml101", [md_file])
    kb.add_documents("ml101", [docx_file], doc_type="dap_an")
    hits = kb.retrieve("ml101", "học có giám sát", top_k=10, doc_type="dap_an")
    assert hits and {h["file_name"] for h in hits} == {"regression.docx"}


def test_retrieve_empty_collection(kb):
    kb.create_collection("ml101")
    assert kb.retrieve("ml101", "bất kỳ") == []


def test_delete_document_by_prefix(kb, md_file, docx_file):
    kb.create_collection("ml101")
    reports = kb.add_documents("ml101", [md_file, docx_file])
    md_id = reports[0]["doc_id"]

    deleted = kb.delete_document("ml101", md_id[:6])
    assert deleted["doc_id"] == md_id
    assert [d["file_name"] for d in kb.list_documents("ml101")] == ["regression.docx"]
    assert all(h["doc_id"] != md_id for h in kb.retrieve("ml101", "overfitting", top_k=10))

    with pytest.raises(DocumentNotFoundError):
        kb.delete_document("ml101", md_id)
    # A deleted file can be added again.
    assert kb.add_documents("ml101", [md_file])[0]["status"] == "added"


def test_delete_collection(kb, md_file):
    kb.create_collection("ml101")
    kb.add_documents("ml101", [md_file])
    kb.delete_collection("ml101")
    assert kb.list_collections() == []


def test_manifest_tracks_source_content_and_collection_recreation(kb, md_file):
    first = kb.create_collection("ml101")
    empty = kb.manifest("ml101")
    kb.add_documents("ml101", [md_file])
    indexed = kb.manifest("ml101")

    assert empty["generation_id"] == first["generation_id"]
    assert indexed["generation_id"] == empty["generation_id"]
    assert indexed["documents"][0]["sha256"] == hashlib.sha256(md_file.read_bytes()).hexdigest()
    assert len(indexed["chunk_ids"]) == indexed["documents"][0]["chunks"]
    assert indexed != empty

    kb.delete_collection("ml101")
    replacement = kb.create_collection("ml101")
    recreated = kb.manifest("ml101")
    assert replacement["generation_id"] != first["generation_id"]
    assert recreated != indexed


def test_persists_on_disk(config, md_file):
    first = KnowledgeBase(config=config, embed_model=HashEmbedding())
    first.create_collection("ml101")
    first.add_documents("ml101", [md_file])
    second = KnowledgeBase(config=config, embed_model=HashEmbedding())
    assert [d["file_name"] for d in second.list_documents("ml101")] == ["notes.md"]


def test_embedding_mismatch_is_rejected(config, md_file):
    kb = KnowledgeBase(config=config, embed_model=HashEmbedding())
    kb.create_collection("ml101")
    other = KnowledgeBase(config=config, embed_model=HashEmbedding(model_name="other-model"))
    with pytest.raises(ValueError, match="embedding"):
        other.add_documents("ml101", [md_file])
    with pytest.raises(ValueError, match="embedding"):
        other.retrieve("ml101", "x")
