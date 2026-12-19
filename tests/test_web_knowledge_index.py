import hashlib
import json
import time
from io import BytesIO

from fastapi.testclient import TestClient
import pytest
from PIL import Image

from rag_tests.support import HashEmbedding, RagConfig
from src.rag.knowledge_base import CollectionNotFoundError, KnowledgeBase
from src.web_api.app import create_app
from src.web_api.store import Store
from tests.test_web_submissions import upload


def reference(client, content, *, key, name="reference.md"):
    return client.post(
        "/api/v1/exams/exam-demo/materials?kind=reference",
        headers={"Idempotency-Key": key},
        files={"file": (name, content, "application/octet-stream")},
    )


def rubric(client):
    value = {
        "questions": [
            {
                "number": 1,
                "prompt": "Tính tích phân",
                "maxScore": 10,
                "criteria": [{"id": "c1", "description": "Lời giải đúng", "maxScore": 10}],
            }
        ]
    }
    return client.post(
        "/api/v1/exams/exam-demo/materials?kind=rubric",
        headers={"Idempotency-Key": "rubric"},
        files={"file": ("rubric.json", json.dumps(value).encode(), "application/json")},
    )


def make_kb(root):
    config = RagConfig(
        embedding_model="test-hash-embedding",
        chroma_path=root / "chroma",
        knowledge_dir=root / "knowledge",
        chunking="heading",
        chunk_size=128,
        chunk_overlap=16,
        top_k=3,
    )
    return KnowledgeBase(config=config, embed_model=HashEmbedding())


def text_pdf():
    pymupdf = pytest.importorskip("pymupdf")
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_text((60, 80), "Tài liệu tham khảo có lớp văn bản để lập chỉ mục.")
    content = doc.tobytes()
    doc.close()
    return content


def scanned_pdf():
    pymupdf = pytest.importorskip("pymupdf")
    image_data = BytesIO()
    Image.new("RGB", (100, 100), "white").save(image_data, format="PNG")
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_image(page.rect, stream=image_data.getvalue())
    content = doc.tobytes()
    doc.close()
    return content


def settled(client, snapshot_id):
    for _ in range(500):
        response = client.get(f"/api/v1/exams/exam-demo/knowledge-snapshots/{snapshot_id}")
        assert response.status_code == 200, response.text
        snapshot = response.json()
        if snapshot["job"]["status"] != "running":
            return snapshot
        time.sleep(0.01)
    raise AssertionError("knowledge index job did not finish")


def start(client, key="index"):
    return client.post(
        "/api/v1/exams/exam-demo/knowledge-snapshots",
        headers={"Idempotency-Key": key},
    )


def test_build_pins_only_reference_sources_and_publishes_complete_generation(tmp_path):
    kb = make_kb(tmp_path)
    content = "# Tích phân\n\nNguyên hàm và định lý cơ bản của giải tích.".encode()
    with TestClient(create_app(tmp_path, knowledge_base_factory=lambda: make_kb(tmp_path))) as client:
        first = reference(client, content, key="ref-1")
        duplicate = reference(client, content, key="ref-2", name="copy.md")
        text_source = reference(
            client,
            "Tệp văn bản thuần cũng được lập chỉ mục.".encode(),
            key="ref-txt",
            name="plain.txt",
        )
        pdf_source = reference(client, text_pdf(), key="ref-pdf", name="source.pdf")
        official_rubric = rubric(client)
        submission = upload(client).json()
        assert all(item.status_code == 201 for item in (first, duplicate, text_source, pdf_source, official_rubric))

        response = start(client)
        assert response.status_code == 202, response.text
        snapshot_id = response.json()["snapshotId"]
        snapshot = settled(client, snapshot_id)

        assert snapshot["status"] == "ready"
        assert snapshot["job"] == {"type": "knowledge-index", "status": "complete", "errorCode": None}
        assert len(snapshot["manifest"]["sources"]) == 4
        assert {source["role"] for source in snapshot["manifest"]["sources"]} == {"reference"}
        assert {source["materialId"] for source in snapshot["manifest"]["sources"]} == {
            first.json()["id"], duplicate.json()["id"], text_source.json()["id"], pdf_source.json()["id"]
        }
        assert submission["id"] not in {source["materialId"] for source in snapshot["manifest"]["sources"]}
        assert len(snapshot["indexedManifest"]["documents"]) == 3
        assert {doc["sha256"] for doc in snapshot["indexedManifest"]["documents"]} == {
            first.json()["sha256"], text_source.json()["sha256"], pdf_source.json()["sha256"]
        }
        assert snapshot["indexedManifest"]["chunks"] > 0
        assert "_collectionName" not in snapshot
        assert "path" not in str(snapshot)
        exam = client.get("/api/v1/exams/exam-demo").json()
        assert exam["currentKnowledgeSnapshotId"] == snapshot_id
        assert exam["currentKnowledgeManifestHash"] == snapshot["manifestHash"]
        assert exam["retrievalReady"] is True

        history = client.get("/api/v1/exams/exam-demo/knowledge-snapshots").json()
        assert history["pagination"]["totalItems"] == 1
        assert history["data"][0]["id"] == snapshot_id
        collection = "i" + hashlib.sha256(f"exam-demo:{snapshot_id}".encode()).hexdigest()[:59]
        assert kb._get(collection).count() > 0

def test_partial_generation_is_removed_and_explicit_retry_uses_new_collection(tmp_path):
    kb = make_kb(tmp_path)
    content_a = b"# A\n\nNoi dung da index mot phan."
    content_b = b"# B\n\nNoi dung phai duoc index khi retry."
    failed_once = {"value": False}

    class FailAfterFirstDocument:
        def __getattr__(self, name):
            return getattr(kb, name)

        def add_documents(self, collection, paths, **kwargs):
            paths = list(paths)
            if not failed_once["value"]:
                failed_once["value"] = True
                reports = kb.add_documents(collection, paths[:1], **kwargs)
                reports.append({"status": "error", "file_name": paths[1].name, "error": "injected"})
                return reports
            return kb.add_documents(collection, paths, **kwargs)

    factory = lambda: FailAfterFirstDocument()
    with TestClient(create_app(tmp_path, knowledge_base_factory=factory)) as client:
        a = reference(client, content_a, key="ref-a", name="a.md").json()
        b = reference(client, content_b, key="ref-b", name="b.md").json()
        first = start(client, "build-1")
        assert first.status_code == 202
        failed = settled(client, first.json()["snapshotId"])
        assert failed["status"] == "failed"
        assert failed["job"]["errorCode"] == "INDEX_SOURCE_FAILED"
        expected_failed_source = sorted((a["id"], b["id"]))[1]
        assert {item["materialId"] for item in failed["sourceErrors"]} == {expected_failed_source}
        # Internal Chroma names are deliberately absent from the API response.
        old_collection = "i" + hashlib.sha256(f"exam-demo:{failed['id']}".encode()).hexdigest()[:59]
        assert "_collectionName" not in failed

        retry = client.post(
            f"/api/v1/exams/exam-demo/knowledge-snapshots/{failed['id']}/retries",
            headers={"Idempotency-Key": "retry-1"},
        )
        assert retry.status_code == 202, retry.text
        ready = settled(client, retry.json()["snapshotId"])
        assert ready["status"] == "ready"
        assert ready["id"] != failed["id"]
        assert ready["attemptOf"] == failed["id"]
        assert ready["manifestHash"] == failed["manifestHash"]
        assert len(ready["indexedManifest"]["documents"]) == 2
        with pytest.raises(CollectionNotFoundError):
            kb._get(old_collection)


def test_empty_reference_fails_without_publishing_and_rubric_is_not_a_source(tmp_path):
    kb = make_kb(tmp_path)
    with TestClient(create_app(tmp_path, knowledge_base_factory=lambda: kb)) as client:
        assert rubric(client).status_code == 201
        assert start(client).status_code == 409
        assert client.post(
            "/api/v1/exams/exam-demo/materials?kind=reference",
            headers={"Idempotency-Key": "empty"},
            files={"file": ("empty.md", b"   \n", "text/markdown")},
        ).status_code == 201
        response = start(client, "empty-index")
        assert response.status_code == 202
        failed = settled(client, response.json()["snapshotId"])
        assert failed["status"] == "failed"
        assert failed["job"]["errorCode"] == "INDEX_SOURCE_FAILED"
        assert failed["sourceErrors"][0]["materialId"]
        assert client.get("/api/v1/exams/exam-demo").json()["retrievalReady"] is False
        assert kb.list_collections() == []


def test_embedding_config_mismatch_fails_before_creating_a_collection(tmp_path):
    calls = 0

    def factory():
        nonlocal calls
        calls += 1
        kb = make_kb(tmp_path)
        if calls >= 2:
            config = RagConfig(
                embedding_model="changed-test-embedding",
                chroma_path=tmp_path / "chroma",
                knowledge_dir=tmp_path / "knowledge",
                chunking="heading",
                chunk_size=128,
                chunk_overlap=16,
                top_k=3,
            )
            return KnowledgeBase(config=config, embed_model=HashEmbedding(model_name="changed-test-embedding"))
        return kb

    with TestClient(create_app(tmp_path, knowledge_base_factory=factory)) as client:
        reference(client, b"# References\n\nA valid text source.", key="ref")
        response = start(client, "model-change")
        assert response.status_code == 202
        failed = settled(client, response.json()["snapshotId"])
        assert failed["status"] == "failed"
        assert failed["job"]["errorCode"] == "EMBEDDING_CONFIG_MISMATCH"
        assert KnowledgeBase(config=make_kb(tmp_path).config, embed_model=HashEmbedding()).list_collections() == []


@pytest.mark.parametrize(
    ("filename", "content"),
    [
        ("corrupt.pdf", b"%PDF-this is not a valid PDF"),
        ("scanned.pdf", scanned_pdf()),
    ],
)
def test_corrupt_or_scanned_pdf_fails_closed(tmp_path, filename, content):
    kb = make_kb(tmp_path)
    with TestClient(create_app(tmp_path, knowledge_base_factory=lambda: kb)) as client:
        item = reference(client, content, key="bad-pdf", name=filename)
        assert item.status_code == 201, item.text
        response = start(client, "bad-pdf-index")
        assert response.status_code == 202
        failed = settled(client, response.json()["snapshotId"])
        assert failed["status"] == "failed"
        assert failed["job"]["errorCode"] == "INDEX_SOURCE_FAILED"
        assert failed["sourceErrors"] == [
            {"materialId": item.json()["id"], "errorCode": "INDEX_SOURCE_FAILED"}
        ]
        assert kb.list_collections() == []


def test_oversized_source_is_rejected_before_persisting_an_index_intent(tmp_path):
    from src.web_api.knowledge_index import MAX_SOURCE_BYTES

    with TestClient(create_app(tmp_path, knowledge_base_factory=lambda: make_kb(tmp_path))) as client:
        item = reference(client, b"# Reference\n\nSmall source.", key="ref").json()
        store = Store(tmp_path)
        with store.transaction() as db:
            saved = store.get(db, item["id"], "exam-material")
            saved["size"] = MAX_SOURCE_BYTES + 1
            store.save(db, "exam-material", saved)

        response = start(client, "oversized-index")
        assert response.status_code == 413
        assert response.json()["error"]["code"] == "INDEX_RESOURCE_LIMIT"
        history = client.get("/api/v1/exams/exam-demo/knowledge-snapshots").json()
        assert history["pagination"]["totalItems"] == 0


def test_shared_busy_lock_and_startup_reconciliation_do_not_resume_model_work(tmp_path):
    entered = False
    kb = make_kb(tmp_path)

    class BlocksBuild:
        def __getattr__(self, name):
            return getattr(kb, name)

        def add_documents(self, collection, paths, **kwargs):
            nonlocal entered
            entered = True
            time.sleep(0.15)
            return kb.add_documents(collection, paths, **kwargs)

    with TestClient(create_app(tmp_path, knowledge_base_factory=lambda: BlocksBuild())) as client:
        reference(client, b"# A\n\nReference content.", key="ref")
        first = start(client, "build-1")
        assert first.status_code == 202
        for _ in range(100):
            if entered:
                break
            time.sleep(0.01)
        assert entered
        busy = start(client, "build-2")
        assert busy.status_code == 409
        assert busy.json()["error"]["code"] == "JOB_BUSY"
        snapshot_id = first.json()["snapshotId"]

    # Simulate process death after a durable "running" intent but before job completion.
    store = Store(tmp_path)
    with store.transaction() as db:
        snapshot = store.get(db, snapshot_id, "knowledge-snapshot")
        snapshot["status"] = "building"
        snapshot["job"]["status"] = "running"
        store.save(db, "knowledge-snapshot", snapshot)

    with TestClient(create_app(tmp_path, knowledge_base_factory=lambda: kb)) as client:
        recovered = client.get(
            f"/api/v1/exams/exam-demo/knowledge-snapshots/{snapshot_id}"
        ).json()
        assert recovered["status"] == "interrupted"
        assert recovered["job"]["errorCode"] == "PROCESS_INTERRUPTED"
        assert start(client, "after-restart").status_code == 202
