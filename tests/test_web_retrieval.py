from io import BytesIO
import json
import time

from fastapi.testclient import TestClient
import pytest

from rag_tests.support import HashEmbedding
from pathlib import Path
from src.rag.knowledge_base import KnowledgeBase
from src.web_api.app import create_app
from src.web_api.store import digest, uid
from src.web_api.retrieval import (
    MAX_CONTEXT_CHARS,
    MIN_SIMILARITY,
    TOP_K,
    _has_lexical_support,
)
from tests.test_web_answer_sets import publish_rubric, seed_approved_document
from tests.test_web_knowledge_index import make_kb, settled as settled_index, start as start_index


def upload_material(client, exam_id, filename, content, key):
    return client.post(
        f"/api/v1/exams/{exam_id}/materials?kind=reference",
        headers={"Idempotency-Key": key},
        files={"file": (filename, content, "application/octet-stream")},
    )


def build_snapshot(client, key="index"):
    response = start_index(client, key)
    assert response.status_code == 202, response.text
    return settled_index(client, response.json()["snapshotId"])


def settled_retrieval(client, submission_id, identity):
    for _ in range(500):
        response = client.get(f"/api/v1/submissions/{submission_id}/retrievals/{identity}")
        assert response.status_code == 200, response.text
        value = response.json()
        if value["job"]["status"] != "running":
            return value
        time.sleep(0.01)
    raise AssertionError("retrieval job did not finish")


def settled_exam_index(client, exam_id, identity):
    for _ in range(500):
        response = client.get(f"/api/v1/exams/{exam_id}/knowledge-snapshots/{identity}")
        assert response.status_code == 200, response.text
        value = response.json()
        if value["job"]["status"] != "running":
            return value
        time.sleep(0.01)
    raise AssertionError("knowledge index job did not finish")


def pdf_reference():
    pymupdf = pytest.importorskip("pymupdf")
    document = pymupdf.open()
    page = document.new_page(width=595, height=842)
    page.insert_text(
        (60, 80),
        "PCA giảm chiều dữ liệu bằng cách chiếu lên các thành phần chính.",
    )
    content = document.tobytes()
    document.close()
    return content


def rubric_questions():
    return [
        {
            "id": "q1",
            "number": 1,
            "prompt": "Overfitting là gì và dấu hiệu nhận biết ra sao?",
            "answer": "Sai số train thấp nhưng sai số test cao.",
            "maxScore": 6,
            "criteria": [
                {"id": "q1c1", "description": "Nêu đúng hiện tượng", "maxScore": 3},
                {"id": "q1c2", "description": "Nêu dấu hiệu", "maxScore": 3},
            ],
        },
        {
            "id": "q2",
            "number": 2,
            "prompt": "PCA giảm chiều dữ liệu theo nguyên tắc nào?",
            "answer": "Chiếu lên các thành phần chính.",
            "maxScore": 4,
            "criteria": [{"id": "q2c1", "description": "Nêu thành phần chính", "maxScore": 4}],
        },
    ]


def save_answer_set(client, submission, document, rubric_id, markdown, *, q2_no_answer=False):
    first = "Overfitting xảy ra khi sai số train thấp nhưng sai số test cao."
    second = "PCA giảm chiều dữ liệu bằng cách chiếu lên các thành phần chính."
    questions = [
        {
            "questionId": "q1",
            "spans": [{"start": markdown.index(first), "end": markdown.index(first) + len(first)}],
        },
        {
            "questionId": "q2",
            **(
                {"noAnswer": True, "spans": []}
                if q2_no_answer
                else {"spans": [{"start": markdown.index(second), "end": markdown.index(second) + len(second)}]}
            ),
        },
    ]
    response = client.put(
        f"/api/v1/submissions/{submission['id']}/answer-sets",
        headers={"Idempotency-Key": f"answers-{submission['revision']}-{int(q2_no_answer)}"},
        json={
            "revision": submission["revision"],
            "documentSnapshotId": document["id"],
            "contentHash": document["contentHash"],
            "rubricRevisionId": rubric_id,
            "questions": questions,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


def start_retrieval(client, submission, answer_set, snapshot, question_id, key):
    return client.post(
        f"/api/v1/submissions/{submission['id']}/retrievals",
        headers={"Idempotency-Key": key},
        json={
            "revision": submission["revision"],
            "answerSetRevisionId": answer_set["id"],
            "knowledgeSnapshotId": snapshot["id"],
            "questionId": question_id,
        },
    )


def test_dev_relevance_policy_keeps_positive_queries_and_rejects_negative_queries(tmp_path):
    kb = make_kb(tmp_path)
    fixture = Path(__file__).parent / "fixtures/retrieval_policy"
    spec = json.loads((fixture / "retrieval.json").read_text())
    kb.create_collection("dev", chunking="heading")
    kb.add_documents("dev", (fixture / "docs").glob("*.md"))
    positive_supported = 0
    positive_scores = []
    for query in spec["queries"]:
        hits = kb.retrieve("dev", query["query"], top_k=TOP_K)
        selected = [
            hit
            for hit in hits
            if hit["score"] >= MIN_SIMILARITY and _has_lexical_support(query["query"], hit["text"])
        ]
        positive_supported += bool(selected)
        positive_scores.append(hits[0]["score"])
        assert sum(len(hit["text"]) for hit in selected) <= MAX_CONTEXT_CHARS

    negatives = [
        "Lịch thi cuối kỳ diễn ra khi nào?",
        "Điều kiện nhận học bổng là gì?",
        "Phòng thi và số báo danh của sinh viên ở đâu?",
        "Chính sách hoàn tiền học phí như thế nào?",
        "Hướng dẫn đăng ký tín chỉ môn học nào?",
    ]
    negative_supported = 0
    negative_scores = []
    for query in negatives:
        hits = kb.retrieve("dev", query, top_k=TOP_K)
        selected = [
            hit
            for hit in hits
            if hit["score"] >= MIN_SIMILARITY and _has_lexical_support(query, hit["text"])
        ]
        negative_supported += bool(selected)
        negative_scores.append(hits[0]["score"])
        assert not selected, (query, [(hit["rank"], hit["section"], hit["text"]) for hit in selected])

    assert len(spec["queries"]) == 20
    assert positive_supported == 20
    assert negative_supported == 0
    # Hash embeddings are test doubles. These scores and lexical checks are a development gate,
    # not evidence that the real local embedding model has passed G20/G21.
    assert min(positive_scores) > MIN_SIMILARITY
    assert min(negative_scores) > MIN_SIMILARITY  # The lexical gate, not nearest score, rejects them.


def test_snapshot_retrieval_persists_verified_evidence_and_no_answer_skips_embedding(tmp_path):
    base_kb = make_kb(tmp_path)
    retrieval_calls = []

    class TrackingKB:
        def __getattr__(self, name):
            return getattr(base_kb, name)

        def retrieve(self, *args, **kwargs):
            retrieval_calls.append(args[1])
            return base_kb.retrieve(*args, **kwargs)

    tracking_kb = TrackingKB()
    app = create_app(tmp_path, knowledge_base_factory=lambda: tracking_kb)
    store = app.state.store
    markdown = (
        "# Overfitting\n\nOverfitting là khi sai số train thấp nhưng sai số test cao.\n"
    )
    with TestClient(app) as client:
        rubric_response = client.post(
            "/api/v1/exams/exam-demo/materials?kind=rubric",
            headers={"Idempotency-Key": "retrieval-rubric"},
            files={
                "file": (
                    "official.json",
                    json.dumps({"questions": rubric_questions()}, ensure_ascii=False).encode(),
                    "application/json",
                )
            },
        )
        assert rubric_response.status_code == 201, rubric_response.text
        rubric_id = client.get("/api/v1/exams/exam-demo").json()["rubricRevision"]
        markdown_id = upload_material(client, "exam-demo", "reference.md", markdown.encode(), "ref-md")
        pdf_id = upload_material(client, "exam-demo", "pca.pdf", pdf_reference(), "ref-pdf")
        assert markdown_id.status_code == pdf_id.status_code == 201
        snapshot = build_snapshot(client, "retrieval-index")
        assert snapshot["status"] == "ready"

        approved_text = (
            "Câu 1: Overfitting xảy ra khi sai số train thấp nhưng sai số test cao.\n"
            "Câu 2: PCA giảm chiều dữ liệu bằng cách chiếu lên các thành phần chính."
        )
        submission, document, _ = seed_approved_document(store, markdown=approved_text)
        first_set = save_answer_set(client, submission, document, rubric_id, approved_text)
        current_sub = client.get(f"/api/v1/submissions/{submission['id']}").json()

        first_response = start_retrieval(client, current_sub, first_set, snapshot, "q1", "retrieve-q1")
        assert first_response.status_code == 202, first_response.text
        first = settled_retrieval(client, submission["id"], first_response.json()["retrievalId"])
        assert first["status"] == "completed"
        assert first["isStale"] is False
        assert first["candidateCount"] <= TOP_K
        assert first["contextCharacters"] <= MAX_CONTEXT_CHARS
        assert len(first["inputFingerprint"]) == len(first["contextHash"]) == 64
        assert first["documentContentHash"] == document["contentHash"]
        assert first["evidenceIds"]
        assert len(retrieval_calls) == 1
        assert start_retrieval(client, current_sub, first_set, snapshot, "q1", "retrieve-q1").json()["retrievalId"] == first["id"]

        evidence = client.get(f"/api/v1/evidence/{first['evidenceIds'][0]}").json()
        assert evidence["available"] is True
        assert evidence["sourceHash"] == markdown_id.json()["sha256"]
        assert evidence["sourceId"] == markdown_id.json()["id"]
        assert evidence["quoteHash"] == digest(evidence["quote"].encode())
        assert evidence["locator"]["kind"] == "section"
        assert evidence["sourceUrl"] == markdown_id.json()["downloadUrl"]
        assert "path" not in evidence and "_quote" not in evidence
        assert first["knowledgeSnapshotId"] == snapshot["id"]
        assert first["knowledgeManifestHash"] == snapshot["manifestHash"]

        second_response = start_retrieval(client, current_sub, first_set, snapshot, "q2", "retrieve-q2")
        assert second_response.status_code == 202, second_response.text
        second = settled_retrieval(client, submission["id"], second_response.json()["retrievalId"])
        assert second["status"] == "completed"
        assert second["evidenceIds"]
        assert len(retrieval_calls) == 2
        pdf_evidence = next(
            client.get(f"/api/v1/evidence/{identity}").json()
            for identity in second["evidenceIds"]
            if client.get(f"/api/v1/evidence/{identity}").json()["sourceId"] == pdf_id.json()["id"]
        )
        assert pdf_evidence["available"] is True
        assert pdf_evidence["locator"] == {"kind": "pdfPage", "page": 1, "section": ""}
        assert pdf_evidence["quote"]

        # A confirmed no-answer is durable and never calls the embedding model.
        second_set = save_answer_set(
            client,
            current_sub,
            document,
            rubric_id,
            approved_text,
            q2_no_answer=True,
        )
        no_answer_sub = client.get(f"/api/v1/submissions/{submission['id']}").json()
        no_answer_response = start_retrieval(
            client, no_answer_sub, second_set, snapshot, "q2", "retrieve-no-answer"
        )
        assert no_answer_response.status_code == 202, no_answer_response.text
        no_answer = settled_retrieval(
            client, submission["id"], no_answer_response.json()["retrievalId"]
        )
        assert no_answer["status"] == "noAnswer"
        assert no_answer["evidenceIds"] == []
        assert len(retrieval_calls) == 2

        # Tampered quote, locator, or source version never becomes evidence.
        for changes, reason in (
            ({"_quote": "forged quote"}, "EVIDENCE_SNAPSHOT_UNAVAILABLE"),
            ({"locator": {"kind": "section", "section": "forged"}}, "EVIDENCE_SNAPSHOT_UNAVAILABLE"),
            ({"sourceHash": "f" * 64}, "EVIDENCE_SOURCE_UNAVAILABLE"),
        ):
            with store.transaction() as db:
                original = store.get(db, evidence["id"], "evidence")
            forged = {**original, **changes, "id": uid()}
            with store.transaction() as db:
                store.save(db, "evidence", forged)
            response = client.get(f"/api/v1/evidence/{forged['id']}").json()
            assert response["available"] is False
            assert response["unavailableReason"] == reason
            assert response["quote"] is None

        # A newer upload with the same name is never substituted for a missing pinned source.
        upload_material(client, "exam-demo", "reference.md", b"# New\n\nNew material version.", "ref-md-v2")
        with store.transaction() as db:
            material = store.get(db, markdown_id.json()["id"], "exam-material")
        store.path(material["path"]).unlink()
        unavailable = client.get(f"/api/v1/evidence/{evidence['id']}").json()
        assert unavailable["available"] is False
        assert unavailable["unavailableReason"] == "EVIDENCE_SOURCE_UNAVAILABLE"
        assert unavailable["sourceUrl"] is None


def test_cross_exam_snapshot_is_not_retrievable_from_another_submission(tmp_path):
    kb = make_kb(tmp_path)
    with TestClient(create_app(tmp_path, knowledge_base_factory=lambda: kb)) as client:
        other_exam = client.post(
            "/api/v1/exams",
            headers={"Idempotency-Key": "other-exam"},
            json={"title": "Other", "subject": "Math", "maxScore": 10, "passingScore": 5},
        ).json()
        upload_material(client, other_exam["id"], "reference.md", b"# Other\n\nPrivate reference.", "other-ref")
        other_snapshot_response = client.post(
            f"/api/v1/exams/{other_exam['id']}/knowledge-snapshots",
            headers={"Idempotency-Key": "other-index"},
        )
        assert other_snapshot_response.status_code == 202
        other_snapshot = settled_exam_index(
            client, other_exam["id"], other_snapshot_response.json()["snapshotId"]
        )
        assert other_snapshot["status"] == "ready"

        submission, _document, _text = seed_approved_document(client.app.state.store)
        response = client.post(
            f"/api/v1/submissions/{submission['id']}/retrievals",
            headers={"Idempotency-Key": "cross-exam"},
            json={
                "revision": submission["revision"],
                "answerSetRevisionId": "not-read-after-cross-exam-check",
                "knowledgeSnapshotId": other_snapshot["id"],
                "questionId": "q1",
            },
        )
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "NOT_FOUND"


def test_negative_query_returns_no_evidence_in_the_api(tmp_path):
    kb = make_kb(tmp_path)
    app = create_app(tmp_path, knowledge_base_factory=lambda: kb)
    store = app.state.store
    with TestClient(app) as client:
        exam = client.post(
            "/api/v1/exams",
            headers={"Idempotency-Key": "negative-exam"},
            json={"title": "Negative retrieval", "subject": "Math", "maxScore": 4, "passingScore": 2},
        ).json()
        upload_material(
            client,
            exam["id"],
            "reference.md",
            b"# Gradient descent\n\nWeights update against the loss derivative.",
            "negative-reference",
        )
        questions = [
            {
                "id": "q1",
                "number": 1,
                "prompt": "Lịch thi cuối kỳ diễn ra khi nào?",
                "answer": "Không có thông tin về lịch thi trong tài liệu tham khảo.",
                "maxScore": 4,
                "criteria": [{"id": "c1", "description": "Trả lời đúng", "maxScore": 4}],
            }
        ]
        rubric_id = publish_rubric(client, exam["id"], single=True, questions=questions)
        index_response = client.post(
            f"/api/v1/exams/{exam['id']}/knowledge-snapshots",
            headers={"Idempotency-Key": "negative-index"},
        )
        assert index_response.status_code == 202
        snapshot = settled_exam_index(client, exam["id"], index_response.json()["snapshotId"])
        assert snapshot["status"] == "ready"

        markdown = "Câu 1: Lịch thi cuối kỳ diễn ra khi nào?"
        submission, document, _ = seed_approved_document(
            store, exam_id=exam["id"], markdown=markdown
        )
        answer_set = client.put(
            f"/api/v1/submissions/{submission['id']}/answer-sets",
            headers={"Idempotency-Key": "negative-answer"},
            json={
                "revision": submission["revision"],
                "documentSnapshotId": document["id"],
                "contentHash": document["contentHash"],
                "rubricRevisionId": rubric_id,
                "questions": [
                    {
                        "questionId": "q1",
                        "spans": [{"start": markdown.index("Lịch"), "end": len(markdown)}],
                    }
                ],
            },
        )
        assert answer_set.status_code == 201, answer_set.text
        current = client.get(f"/api/v1/submissions/{submission['id']}").json()
        response = client.post(
            f"/api/v1/submissions/{submission['id']}/retrievals",
            headers={"Idempotency-Key": "negative-retrieval"},
            json={
                "revision": current["revision"],
                "answerSetRevisionId": answer_set.json()["id"],
                "knowledgeSnapshotId": snapshot["id"],
                "questionId": "q1",
            },
        )
        assert response.status_code == 202
        result = settled_retrieval(client, submission["id"], response.json()["retrievalId"])
        assert result["status"] == "noEvidence"
        assert result["candidateCount"] > 0
        assert result["rejectedCandidateCount"] > 0
        assert result["evidenceIds"] == []
