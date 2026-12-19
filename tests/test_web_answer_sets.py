import json

from fastapi.testclient import TestClient

from src.web_api.app import create_app
from src.web_api.store import digest, uid
from tests.test_web_documents import run_ocr, services
from tests.test_web_ocr_jobs import settled


def official_questions(*, single=False):
    if single:
        return [
            {
                "id": "one",
                "number": 1,
                "prompt": "Giải phương trình.",
                "answer": "x = 2.",
                "maxScore": 4,
                "criteria": [{"id": "O1", "description": "Nghiệm đúng", "maxScore": 4}],
            }
        ]
    return [
        {
            "id": "q1",
            "number": 1,
            "prompt": "Giải câu một.",
            "answer": "Lập luận và kết quả đúng.",
            "maxScore": 6,
            "criteria": [
                {"id": "A1", "description": "Lập luận", "maxScore": 2},
                {"id": "A2", "description": "Kết quả", "maxScore": 4},
            ],
        },
        {
            "id": "q2",
            "number": 2,
            "prompt": "Giải câu hai.",
            "answer": "Có lời giải đúng.",
            "maxScore": 4,
            "criteria": [{"id": "B1", "description": "Lời giải", "maxScore": 4}],
        },
    ]


def publish_rubric(client, exam_id="exam-demo", *, single=False, key=None, questions=None):
    questions = questions or official_questions(single=single)
    response = client.post(
        f"/api/v1/exams/{exam_id}/materials?kind=rubric",
        headers={"Idempotency-Key": key or f"rubric-{exam_id}"},
        files={"file": ("official.json", json.dumps({"questions": questions}, ensure_ascii=False).encode(), "application/json")},
    )
    assert response.status_code == 201, response.text
    return client.get(f"/api/v1/exams/{exam_id}").json()["rubricRevision"]


def create_one_question_exam(client):
    response = client.post(
        "/api/v1/exams",
        headers={"Idempotency-Key": "single-exam"},
        json={"title": "Một câu", "subject": "Toán", "maxScore": 4, "passingScore": 2},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def seed_approved_document(store, exam_id="exam-demo", markdown=None):
    markdown = markdown or (
        "--- TRANG 1 ---\nCâu 1: nghiệm x 🧮 ≥ 0.\n"
        "--- TRANG 2 ---\nLập luận tiếp theo.\n"
        "--- TRANG 3 ---\nKết luận $x^2 = 4$."
    )
    raw = markdown.encode("utf-8")
    document_id = uid()
    submission_id = uid()
    relative = f"submissions/{submission_id}/approved.md"
    path = store.path(relative)
    path.parent.mkdir(parents=True)
    path.write_bytes(raw)
    with store.transaction() as db:
        exam = store.get(db, exam_id, "exam")
        document = {
            "id": document_id,
            "submissionId": submission_id,
            "runId": uid(),
            "sourceKind": "reviewed_restoration",
            "reviewRevision": 1,
            "contentHash": digest(raw),
            "sourceHash": "a" * 64,
            "sourceFingerprint": "b" * 64,
            "approvedAt": "2026-12-15T08:00:00+00:00",
            "approvedBy": "local-user",
            "examRevisionId": exam["revision"],
            "path": relative,
            "downloadUrl": f"/api/v1/documents/{document_id}",
        }
        submission = {
            "id": submission_id,
            "examId": exam_id,
            "studentId": "student-" + submission_id[:8],
            "studentName": "Sinh viên demo",
            "status": "OCR_APPROVED",
            "revision": 7,
            "pages": [],
            "currentRunId": None,
            "currentDocumentSnapshotId": document_id,
            "currentAnswerSetRevisionId": None,
            "answerMap": None,
            "active": True,
        }
        store.save(db, "document", document)
        store.save(db, "submission", submission)
    return submission, document, markdown


def answer_body(submission, document, rubric_id, text, *, q1=None, q2=None):
    q1 = q1 or [{"start": text.index("x 🧮 ≥ 0"), "end": text.index("x 🧮 ≥ 0") + len("x 🧮 ≥ 0")}]
    q2 = q2 or {"noAnswer": True, "spans": []}
    return {
        "revision": submission["revision"],
        "documentSnapshotId": document["id"],
        "contentHash": document["contentHash"],
        "rubricRevisionId": rubric_id,
        "questions": [
            {"questionId": "q1", "spans": q1},
            {"questionId": "q2", **q2},
        ],
    }


def test_answer_set_pins_unicode_spans_no_answer_history_and_idempotency(tmp_path):
    app = create_app(tmp_path)
    store = app.state.store
    with TestClient(app) as client:
        rubric_id = publish_rubric(client)
        sub, document, text = seed_approved_document(store)
        first_phrase = "x 🧮 ≥ 0"
        second_phrase = "$x^2 = 4$."
        body = answer_body(
            sub,
            document,
            rubric_id,
            text,
            q1=[
                {"start": text.index(first_phrase), "end": text.index(first_phrase) + len(first_phrase)},
                {"start": text.index(second_phrase), "end": text.index(second_phrase) + len(second_phrase)},
            ],
        )
        first_response = client.put(
            f"/api/v1/submissions/{sub['id']}/answer-sets",
            headers={"Idempotency-Key": "answer-set-first"},
            json=body,
        )
        assert first_response.status_code == 201, first_response.text
        first = first_response.json()
        assert first["rubricRevisionId"] == rubric_id
        assert first["documentContentHash"] == document["contentHash"]
        q1 = first["questions"][0]
        assert [span["text"] for span in q1["spans"]] == [first_phrase, second_phrase]
        assert all(len(span["textHash"]) == 64 for span in q1["spans"])
        assert first["questions"][1]["noAnswer"] is True
        assert first["questions"][1]["noAnswerConfirmedBy"] == "local-user"
        assert first["questions"][1]["noAnswerConfirmedAt"]
        assert "path" not in first and "apiKey" not in first

        replay = client.put(
            f"/api/v1/submissions/{sub['id']}/answer-sets",
            headers={"Idempotency-Key": "answer-set-first"},
            json=body,
        )
        assert replay.status_code == 201 and replay.json() == first

        updated_sub = client.get(f"/api/v1/submissions/{sub['id']}").json()
        replacement_body = answer_body(updated_sub, document, rubric_id, text)
        replacement = client.put(
            f"/api/v1/submissions/{sub['id']}/answer-sets",
            headers={"Idempotency-Key": "answer-set-second"},
            json=replacement_body,
        )
        assert replacement.status_code == 201, replacement.text
        second = replacement.json()
        assert second["revisionNumber"] == 2 and second["hash"] != first["hash"]
        assert client.get(f"/api/v1/submissions/{sub['id']}/answer-sets/{first['id']}").json() == first
        listed = client.get(f"/api/v1/submissions/{sub['id']}/answer-sets").json()
        assert listed["currentRevisionId"] == second["id"]
        assert [item["id"] for item in listed["data"]] == [second["id"], first["id"]]
        revised_rubric = official_questions()
        revised_rubric[0]["prompt"] = "Giải câu một, bản sửa."
        publish_rubric(client, key="rubric-demo-replacement", questions=revised_rubric)
        after_rubric_change = client.get(f"/api/v1/submissions/{sub['id']}/answer-sets").json()
        assert after_rubric_change["currentRevisionId"] is None
        assert [item["id"] for item in after_rubric_change["data"]] == [second["id"], first["id"]]
        stale = client.put(
            f"/api/v1/submissions/{sub['id']}/answer-sets",
            headers={"Idempotency-Key": "stale-answer-set"},
            json=body,
        )
        assert stale.status_code == 409 and stale.json()["error"]["code"] == "STALE_REVISION"


def test_answer_set_rejects_hash_range_missing_question_and_unconfirmed_overlap(tmp_path):
    app = create_app(tmp_path)
    store = app.state.store
    with TestClient(app) as client:
        rubric_id = publish_rubric(client)
        sub, document, text = seed_approved_document(store)
        body = answer_body(sub, document, rubric_id, text)

        bad_hash = {**body, "contentHash": "0" * 64}
        response = client.put(
            f"/api/v1/submissions/{sub['id']}/answer-sets",
            headers={"Idempotency-Key": "bad-hash"},
            json=bad_hash,
        )
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "DOCUMENT_HASH_MISMATCH"

        outside = answer_body(
            sub,
            document,
            rubric_id,
            text,
            q1=[{"start": len(text) - 1, "end": len(text) + 10}],
        )
        response = client.put(
            f"/api/v1/submissions/{sub['id']}/answer-sets",
            headers={"Idempotency-Key": "outside-span"},
            json=outside,
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "INVALID_ANSWER_SPAN"

        missing = {**body, "questions": body["questions"][:1]}
        response = client.put(
            f"/api/v1/submissions/{sub['id']}/answer-sets",
            headers={"Idempotency-Key": "missing-question"},
            json=missing,
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "ANSWER_SET_INCOMPLETE"

        start = text.index("Câu 1:")
        overlap = {
            **body,
            "questions": [
                {"questionId": "q1", "spans": [{"start": start, "end": start + 15}]},
                {"questionId": "q2", "spans": [{"start": start + 5, "end": start + 20}]},
            ],
        }
        response = client.put(
            f"/api/v1/submissions/{sub['id']}/answer-sets",
            headers={"Idempotency-Key": "overlap"},
            json=overlap,
        )
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "ANSWER_SPANS_OVERLAP"

        confirmed = {
            **overlap,
            "questions": [
                {**overlap["questions"][0], "overlapConfirmed": True},
                {**overlap["questions"][1], "overlapConfirmed": True},
            ],
        }
        response = client.put(
            f"/api/v1/submissions/{sub['id']}/answer-sets",
            headers={"Idempotency-Key": "confirmed-overlap"},
            json=confirmed,
        )
        assert response.status_code == 201, response.text
        assert all(question["overlapConfirmed"] for question in response.json()["questions"])


def test_whole_document_is_legacy_only_for_single_question(tmp_path):
    app = create_app(tmp_path)
    store = app.state.store
    with TestClient(app) as client:
        exam_id = create_one_question_exam(client)
        rubric_id = publish_rubric(client, exam_id, single=True)
        sub, document, text = seed_approved_document(store, exam_id, "Bản làm có tiếng Việt: x = 2. 🧮")
        legacy_body = {
            "revision": sub["revision"],
            "documentSnapshotId": document["id"],
            "contentHash": document["contentHash"],
            "questionId": "one",
            "selectorKind": "whole_document",
        }
        legacy = client.put(f"/api/v1/submissions/{sub['id']}/answer-map", json=legacy_body)
        assert legacy.status_code == 200, legacy.text
        listed = client.get(f"/api/v1/submissions/{sub['id']}/answer-sets").json()
        assert listed["legacyWholeDocument"]["selectorKind"] == "whole_document"

        new_sub = client.get(f"/api/v1/submissions/{sub['id']}").json()
        new_body = {
            "revision": new_sub["revision"],
            "documentSnapshotId": document["id"],
            "contentHash": document["contentHash"],
            "rubricRevisionId": rubric_id,
            "questions": [{"questionId": "one", "selectorKind": "whole_document"}],
        }
        saved = client.put(
            f"/api/v1/submissions/{sub['id']}/answer-sets",
            headers={"Idempotency-Key": "whole-document-single"},
            json=new_body,
        )
        assert saved.status_code == 201, saved.text
        assert saved.json()["questions"][0]["selectorKind"] == "whole_document"
        assert saved.json()["questions"][0]["spans"] == [
            {"start": 0, "end": len(text), "text": text, "textHash": digest(text.encode())}
        ]

        multi_sub, multi_doc, _ = seed_approved_document(store)
        multi_id = publish_rubric(client)
        multi_body = {
            "revision": multi_sub["revision"],
            "documentSnapshotId": multi_doc["id"],
            "contentHash": multi_doc["contentHash"],
            "rubricRevisionId": multi_id,
            "questions": [
                {"questionId": "q1", "selectorKind": "whole_document"},
                {"questionId": "q2", "noAnswer": True},
            ],
        }
        rejected = client.put(
            f"/api/v1/submissions/{multi_sub['id']}/answer-sets",
            headers={"Idempotency-Key": "whole-document-multi"},
            json=multi_body,
        )
        assert rejected.status_code == 422
        assert rejected.json()["error"]["code"] == "WHOLE_DOCUMENT_REQUIRES_SINGLE_QUESTION"


def test_approving_a_new_document_keeps_old_answer_set_as_history(tmp_path, monkeypatch):
    capture, restore, _provider = services(monkeypatch)
    app = create_app(tmp_path, capture=capture, restore=restore)
    with TestClient(app) as client:
        rubric_id = publish_rubric(client)
        saved, run = run_ocr(client)
        start = client.post(
            f"/api/v1/ocr-runs/{run['id']}/restorations",
            json={"revision": run["revision"]},
            headers={"Idempotency-Key": "restore-answer-set"},
        )
        assert start.status_code == 202, start.text
        done = settled(client, run["id"])
        source_hash = done["restoration"]["sha256"]
        review_url = f"/api/v1/ocr-runs/{run['id']}/document-review"
        first_markdown = "Câu 1: nghiệm x = 2.\nCâu 2: không có bài làm."
        approved = client.put(
            review_url,
            json={"revision": 0, "sourceHash": source_hash, "markdown": first_markdown, "approved": True},
        )
        assert approved.status_code == 200, approved.text
        snapshot = approved.json()["snapshot"]
        sub = client.get(f"/api/v1/submissions/{saved['id']}").json()
        start_index = first_markdown.index("x = 2.")
        body = {
            "revision": sub["revision"],
            "documentSnapshotId": snapshot["id"],
            "contentHash": snapshot["contentHash"],
            "rubricRevisionId": rubric_id,
            "questions": [
                {"questionId": "q1", "spans": [{"start": start_index, "end": start_index + len("x = 2.")}]},
                {"questionId": "q2", "noAnswer": True},
            ],
        }
        mapped = client.put(
            f"/api/v1/submissions/{saved['id']}/answer-sets",
            headers={"Idempotency-Key": "approved-answer-set"},
            json=body,
        )
        assert mapped.status_code == 201, mapped.text
        revision = mapped.json()

        changed = client.put(
            review_url,
            json={
                "revision": 1,
                "sourceHash": source_hash,
                "markdown": "Câu 1: x=2; văn bản đã được duyệt lại.",
                "approved": True,
            },
        )
        assert changed.status_code == 200, changed.text
        current_sub = client.get(f"/api/v1/submissions/{saved['id']}").json()
        history = client.get(f"/api/v1/submissions/{saved['id']}/answer-sets").json()
        assert current_sub["currentAnswerSetRevisionId"] is None
        assert history["currentRevisionId"] is None
        assert history["data"] == [revision]
        assert client.get(f"/api/v1/submissions/{saved['id']}/answer-sets/{revision['id']}").json() == revision
