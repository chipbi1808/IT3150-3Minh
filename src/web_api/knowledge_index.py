"""Durable, explicit builds of exam-reference knowledge snapshots."""

from datetime import datetime, timezone
import hashlib

from fastapi import APIRouter, Header, Query

from .exams import read_exam
from .store import WebError, digest, fingerprint, uid

MAX_SOURCES = 50
MAX_TOTAL_BYTES = 100 * 1024 * 1024
MAX_SOURCE_BYTES = 30 * 1024 * 1024
MAX_PAGES_PER_SOURCE = 500
MAX_CHUNKS_PER_GENERATION = 10_000
BUILD_DEADLINE_SECONDS = 300


def _now():
    return datetime.now(timezone.utc).isoformat()


def _public(snapshot):
    return {key: value for key, value in snapshot.items() if not key.startswith("_")}


def _source_rows(store, db, exam_id):
    rows = [
        item
        for item in store.list(db, "exam-material")
        if item["examId"] == exam_id and item["kind"] == "reference"
    ]
    rows.sort(key=lambda item: item["id"])
    return rows


def _config_manifest(kb):
    config = kb.config
    return {
        "embeddingModel": kb._embedding_name(),
        "chunking": config.chunking,
        "chunkSize": config.chunk_size,
        "chunkOverlap": config.chunk_overlap,
        "parserVersion": 1,
        "chunkerVersion": 1,
        "limits": {
            "maxSources": MAX_SOURCES,
            "maxSourceBytes": MAX_SOURCE_BYTES,
            "maxTotalBytes": MAX_TOTAL_BYTES,
            "maxPagesPerSource": MAX_PAGES_PER_SOURCE,
            "maxChunks": MAX_CHUNKS_PER_GENERATION,
            "deadlineSeconds": BUILD_DEADLINE_SECONDS,
        },
    }


def _manifest(exam_id, sources, config):
    return {
        "schemaVersion": 1,
        "examId": exam_id,
        "sources": [
            {
                "materialId": item["id"],
                "sha256": item["sha256"],
                "role": "reference",
            }
            for item in sources
        ],
        "config": config,
    }


def knowledge_index_router(store, jobs, knowledge_base_factory=None):
    router = APIRouter()

    def kb_factory():
        if knowledge_base_factory is not None:
            return knowledge_base_factory()
        from src.rag.config import get_config
        from src.rag.knowledge_base import KnowledgeBase

        return KnowledgeBase(config=get_config(chroma_path=store.root / "chroma"))

    def create_snapshot(exam_id, key, retry_of=None):
        # Constructing the KB opens only the local persistent store; the model remains lazy.
        kb = kb_factory()
        config = _config_manifest(kb)
        with store.transaction() as db:
            exam = read_exam(store, db, exam_id)
            sources = _source_rows(store, db, exam_id)
            if not sources:
                raise WebError("NO_REFERENCE_SOURCES", 409)
            if len(sources) > MAX_SOURCES or sum(item["size"] for item in sources) > MAX_TOTAL_BYTES:
                raise WebError("INDEX_RESOURCE_LIMIT", 413)
            if any(item["size"] > MAX_SOURCE_BYTES for item in sources):
                raise WebError("INDEX_RESOURCE_LIMIT", 413)
            manifest = _manifest(exam_id, sources, config)
            manifest_hash = fingerprint(manifest)
            if retry_of:
                previous = store.get(db, retry_of, "knowledge-snapshot")
                if previous["examId"] != exam_id:
                    raise WebError("NOT_FOUND", 404)
                if previous["job"]["status"] not in ("failed", "interrupted"):
                    raise WebError("RETRY_NOT_ALLOWED", 409)
                if previous["manifestHash"] != manifest_hash:
                    raise WebError("SOURCE_SET_CHANGED", 409)
            signature = fingerprint({"manifestHash": manifest_hash, "retryOf": retry_of})
            scope = f"knowledge-index:{exam_id}"
            previous_id = store.replay(db, scope, key, signature)
            if previous_id:
                return previous_id
            jobs.busy(db)
            identity = uid()
            # Chroma limits collection names to 63 characters; the generated name is 60.
            collection = "i" + hashlib.sha256(f"{exam_id}:{identity}".encode()).hexdigest()[:59]
            now = _now()
            snapshot = {
                "id": identity,
                "examId": exam_id,
                "manifest": manifest,
                "manifestHash": manifest_hash,
                "generationId": None,
                "status": "building",
                "attemptOf": retry_of,
                "sourceErrors": [],
                "job": {"type": "knowledge-index", "status": "running", "errorCode": None},
                "createdAt": now,
                "updatedAt": now,
                "_collectionName": collection,
            }
            store.save(db, "knowledge-snapshot", snapshot)
            store.claim(db, scope, key, signature, identity)
        try:
            if jobs.executor is None:
                raise RuntimeError("job executor is unavailable")
            jobs.executor.submit(build_snapshot, identity)
        except Exception:
            with store.transaction() as db:
                snapshot = store.get(db, identity, "knowledge-snapshot")
                snapshot["status"] = "failed"
                snapshot["job"].update(status="failed", errorCode="INDEX_EXECUTOR_UNAVAILABLE")
                snapshot["updatedAt"] = _now()
                store.save(db, "knowledge-snapshot", snapshot)
            raise WebError("INDEX_EXECUTOR_UNAVAILABLE", 503) from None
        return identity

    def build_snapshot(identity):
        collection_created = False
        published = False
        kb = None
        snapshot = None
        try:
            with store.transaction() as db:
                snapshot = store.get(db, identity, "knowledge-snapshot")
                source_rows = []
                for source in snapshot["manifest"]["sources"]:
                    item = store.get(db, source["materialId"], "exam-material")
                    if item["examId"] != snapshot["examId"] or item["kind"] != "reference":
                        raise WebError("SOURCE_SET_CHANGED", 409)
                    source_rows.append(item)
            kb = kb_factory()
            if _config_manifest(kb) != snapshot["manifest"]["config"]:
                raise WebError("EMBEDDING_CONFIG_MISMATCH", 409)
            paths = []
            total_bytes = 0
            for source, item in zip(snapshot["manifest"]["sources"], source_rows):
                path = store.path(item["path"])
                size = path.stat().st_size
                total_bytes += size
                if size > MAX_SOURCE_BYTES or total_bytes > MAX_TOTAL_BYTES:
                    raise WebError("INDEX_RESOURCE_LIMIT", 413)
                if digest(path.read_bytes()) != source["sha256"] or item["sha256"] != source["sha256"]:
                    raise WebError("MATERIAL_HASH_MISMATCH", 409)
                paths.append(path)
            info = kb.create_collection(
                snapshot["_collectionName"], chunking=snapshot["manifest"]["config"]["chunking"]
            )
            collection_created = True
            snapshot["generationId"] = info["generation_id"]
            with store.transaction() as db:
                current = store.get(db, identity, "knowledge-snapshot")
                current["generationId"] = info["generation_id"]
                current["updatedAt"] = _now()
                store.save(db, "knowledge-snapshot", current)

            reports = kb.add_documents(
                snapshot["_collectionName"],
                paths,
                doc_type="tai_lieu",
                max_file_bytes=MAX_SOURCE_BYTES,
                max_pages=MAX_PAGES_PER_SOURCE,
                max_chunks=MAX_CHUNKS_PER_GENERATION,
                deadline_seconds=BUILD_DEADLINE_SECONDS,
            )
            if len(reports) != len(paths) or any(report.get("status") not in ("added", "skipped") for report in reports):
                source_errors = [
                    {
                        "materialId": source["materialId"],
                        "errorCode": "INDEX_SOURCE_FAILED",
                    }
                    for source, report in zip(snapshot["manifest"]["sources"], reports)
                    if report.get("status") == "error"
                ]
                if not source_errors:
                    source_errors = [
                        {"materialId": source["materialId"], "errorCode": "INDEX_SOURCE_FAILED"}
                        for source in snapshot["manifest"]["sources"][len(reports):]
                    ]
                raise IndexBuildError("INDEX_SOURCE_FAILED", source_errors)

            indexed = kb.manifest(snapshot["_collectionName"])
            expected_hashes = {source["sha256"] for source in snapshot["manifest"]["sources"]}
            actual_hashes = {doc["sha256"] for doc in indexed["documents"]}
            if actual_hashes != expected_hashes or not indexed["chunk_ids"]:
                raise WebError("INDEX_MANIFEST_MISMATCH", 409)
            if (
                indexed["embedding_model"] != snapshot["manifest"]["config"]["embeddingModel"]
                or indexed["chunking"] != snapshot["manifest"]["config"]["chunking"]
                or indexed["chunk_size"] != snapshot["manifest"]["config"]["chunkSize"]
                or indexed["chunk_overlap"] != snapshot["manifest"]["config"]["chunkOverlap"]
            ):
                raise WebError("INDEX_CONFIG_MISMATCH", 409)

            with store.transaction() as db:
                current = store.get(db, identity, "knowledge-snapshot")
                exam = read_exam(store, db, current["examId"])
                current_sources = _source_rows(store, db, current["examId"])
                current_manifest = _manifest(
                    current["examId"], current_sources, current["manifest"]["config"]
                )
                if fingerprint(current_manifest) != current["manifestHash"]:
                    raise WebError("SOURCE_SET_CHANGED", 409)
                current.update(
                    status="ready",
                    indexedManifest={
                        "generationId": indexed["generation_id"],
                        "embeddingModel": indexed["embedding_model"],
                        "chunking": indexed["chunking"],
                        "chunkSize": indexed["chunk_size"],
                        "chunkOverlap": indexed["chunk_overlap"],
                        "documents": indexed["documents"],
                        "chunks": len(indexed["chunk_ids"]),
                    },
                    job={"type": "knowledge-index", "status": "complete", "errorCode": None},
                    updatedAt=_now(),
                )
                exam["currentKnowledgeSnapshotId"] = identity
                exam["currentKnowledgeManifestHash"] = current["manifestHash"]
                exam["retrievalReady"] = True
                store.save(db, "knowledge-snapshot", current)
                store.save(db, "exam", exam)
            published = True
        except IndexBuildError as exc:
            _fail_snapshot(store, identity, exc.code, exc.source_errors)
        except Exception as exc:
            code = exc.code if isinstance(exc, WebError) else "INDEX_BUILD_FAILED"
            _fail_snapshot(store, identity, code)
        finally:
            if collection_created and not published and kb is not None:
                try:
                    kb.delete_collection(snapshot["_collectionName"])
                except Exception:
                    pass

    @router.post("/api/v1/exams/{exam_id}/knowledge-snapshots", status_code=202)
    def build(exam_id: str, idempotency_key: str = Header("", alias="Idempotency-Key")):
        identity = create_snapshot(exam_id, idempotency_key)
        return {"snapshotId": identity, "pollUrl": f"/api/v1/exams/{exam_id}/knowledge-snapshots/{identity}"}

    @router.post("/api/v1/exams/{exam_id}/knowledge-snapshots/{snapshot_id}/retries", status_code=202)
    def retry(exam_id: str, snapshot_id: str, idempotency_key: str = Header("", alias="Idempotency-Key")):
        identity = create_snapshot(exam_id, idempotency_key, retry_of=snapshot_id)
        return {"snapshotId": identity, "pollUrl": f"/api/v1/exams/{exam_id}/knowledge-snapshots/{identity}"}

    @router.get("/api/v1/exams/{exam_id}/knowledge-snapshots")
    def list_snapshots(
        exam_id: str,
        page: int = Query(1, ge=1),
        page_size: int = Query(20, ge=1, le=100, alias="pageSize"),
    ):
        with store.transaction() as db:
            read_exam(store, db, exam_id)
            snapshots = [item for item in store.list(db, "knowledge-snapshot") if item["examId"] == exam_id]
        start = (page - 1) * page_size
        return {
            "data": [_public(item) for item in snapshots[start : start + page_size]],
            "pagination": {"page": page, "pageSize": page_size, "totalItems": len(snapshots)},
        }

    @router.get("/api/v1/exams/{exam_id}/knowledge-snapshots/{snapshot_id}")
    def get_snapshot(exam_id: str, snapshot_id: str):
        with store.transaction() as db:
            read_exam(store, db, exam_id)
            snapshot = store.get(db, snapshot_id, "knowledge-snapshot")
            if snapshot["examId"] != exam_id:
                raise WebError("NOT_FOUND", 404)
            return _public(snapshot)

    return router


class IndexBuildError(Exception):
    def __init__(self, code, source_errors):
        self.code = code
        self.source_errors = source_errors
        super().__init__(code)


def _fail_snapshot(store, identity, code, source_errors=None):
    with store.transaction() as db:
        try:
            snapshot = store.get(db, identity, "knowledge-snapshot")
        except WebError:
            return
        snapshot.update(
            status="failed",
            sourceErrors=source_errors or [],
            job={"type": "knowledge-index", "status": "failed", "errorCode": code},
            updatedAt=_now(),
        )
        store.save(db, "knowledge-snapshot", snapshot)
