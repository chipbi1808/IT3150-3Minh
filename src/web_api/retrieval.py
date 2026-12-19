"""Snapshot-scoped retrieval attempts and version-pinned evidence records."""

from datetime import datetime, timezone
import math
import re
import unicodedata

from fastapi import APIRouter, Header, Query
from fastapi.responses import FileResponse

from .dto import RetrievalInput
from .exams import read_exam
from .knowledge_index import _manifest, _source_rows
from .store import WebError, digest, fingerprint, uid

TOP_K = 5
MIN_SIMILARITY = 0.35
MIN_CONTENT_TERM_OVERLAP = 1
MAX_CONTEXT_CHARS = 12_000
MAX_QUERY_CHARS = 20_000
_TOKEN = re.compile(r"[a-z0-9]+")
_STOP_WORDS = set(
    "a an and as at be by can do for from how in is it of on or that the this to "
    "using what when where which who why with hoc co khong la va nhu the nao gi "
    "cho mot cac tren duoc giua voi cua ve tai bang theo trong tu khi can den bao "
    "so vay neu sao phai khong duoc thi lich cuoi ky nhan phong mon tin chi dang ky "
    "huong dan mot cac sinh vien ma so cua co la de ra vao va voi tren duoi dien chinh dau"
    .split()
)


def _now():
    return datetime.now(timezone.utc).isoformat()


def _public(value):
    return {key: item for key, item in value.items() if not key.startswith("_")}


def _terms(text):
    normalized = unicodedata.normalize("NFD", (text or "").lower().replace("đ", "d"))
    folded = "".join(char for char in normalized if unicodedata.category(char) != "Mn")
    return {word for word in _TOKEN.findall(folded) if len(word) > 1 and word not in _STOP_WORDS}


def _has_lexical_support(query, text):
    return bool(_terms(query) & _terms(text))


def _locator(chunk):
    if isinstance(chunk.get("page"), int):
        return {"kind": "pdfPage", "page": chunk["page"], "section": chunk["section"]}
    return {"kind": "section", "section": chunk["section"]}


def _unavailable(evidence, reason):
    return {
        **_public(evidence),
        "available": False,
        "unavailableReason": reason,
        "quote": None,
        "sourceUrl": None,
    }


def retrieval_router(store, jobs, knowledge_base_factory=None):
    router = APIRouter()

    def kb_factory():
        if knowledge_base_factory is not None:
            return knowledge_base_factory()
        from src.rag.config import get_config
        from src.rag.knowledge_base import KnowledgeBase

        return KnowledgeBase(config=get_config(chroma_path=store.root / "chroma"))

    def read_inputs(db, submission_id, body):
        sub = store.get(db, submission_id, "submission")
        if sub["revision"] != body.revision:
            raise WebError("STALE_REVISION", 409)
        exam = read_exam(store, db, sub["examId"])
        snapshot = store.get(db, body.knowledgeSnapshotId, "knowledge-snapshot")
        if snapshot["examId"] != exam["id"]:
            raise WebError("NOT_FOUND", 404)
        if (
            snapshot["status"] != "ready"
            or not exam.get("retrievalReady")
            or exam.get("currentKnowledgeSnapshotId") != snapshot["id"]
            or exam.get("currentKnowledgeManifestHash") != snapshot["manifestHash"]
        ):
            raise WebError("KNOWLEDGE_SNAPSHOT_STALE", 409)
        current_sources = _source_rows(store, db, exam["id"])
        if fingerprint(_manifest(exam["id"], current_sources, snapshot["manifest"]["config"])) != snapshot["manifestHash"]:
            raise WebError("KNOWLEDGE_SNAPSHOT_STALE", 409)

        answer_set = None
        legacy = None
        if body.answerSetRevisionId:
            answer_set = store.get(db, body.answerSetRevisionId, "answer-set-revision")
            if answer_set["submissionId"] != submission_id or answer_set["examId"] != exam["id"]:
                raise WebError("NOT_FOUND", 404)
            if sub.get("currentAnswerSetRevisionId") != answer_set["id"]:
                raise WebError("ANSWER_SET_STALE", 409)
            if (
                answer_set["documentSnapshotId"] != sub.get("currentDocumentSnapshotId")
                or answer_set["rubricRevisionId"] != exam.get("rubricRevision")
                or answer_set["rubricRevisionHash"] != exam.get("rubricRevisionHash")
            ):
                raise WebError("ANSWER_SET_STALE", 409)
            question_mapping = next(
                (item for item in answer_set["questions"] if item["questionId"] == body.questionId),
                None,
            )
            rubric_id = answer_set["rubricRevisionId"]
        else:
            # Compatibility path for the documented one-question whole-document map.
            legacy = sub.get("answerMap")
            if (
                not legacy
                or legacy.get("selectorKind") != "whole_document"
                or legacy.get("questionId") != body.questionId
                or legacy.get("documentSnapshotId") != sub.get("currentDocumentSnapshotId")
                or legacy.get("examRevisionId") != exam.get("revision")
                or len(exam.get("questions", [])) != 1
            ):
                raise WebError("ANSWER_SET_REQUIRED", 409)
            question_mapping = {
                "questionId": body.questionId,
                "selectorKind": "whole_document",
                "noAnswer": False,
                "spans": [],
            }
            rubric_id = exam.get("rubricRevision")

        rubric = store.get(db, rubric_id, "rubric-revision") if rubric_id else None
        if not rubric or rubric["examId"] != exam["id"] or rubric["hash"] != exam.get("rubricRevisionHash"):
            raise WebError("RUBRIC_NOT_READY", 409)
        question = next((item for item in rubric["questions"] if item["id"] == body.questionId), None)
        if question is None or question_mapping is None:
            raise WebError("UNKNOWN_QUESTION", 422)

        document_id = answer_set["documentSnapshotId"] if answer_set else legacy["documentSnapshotId"]
        document = store.get(db, document_id, "document")
        if document["submissionId"] != submission_id:
            raise WebError("DOCUMENT_OWNERSHIP_MISMATCH", 409)
        raw = store.path(document["path"]).read_bytes()
        actual_hash = digest(raw)
        expected_hash = answer_set["documentContentHash"] if answer_set else document["contentHash"]
        if actual_hash != document["contentHash"] or actual_hash != expected_hash:
            raise WebError("DOCUMENT_HASH_MISMATCH", 409)
        try:
            markdown = raw.decode("utf-8", errors="strict")
        except UnicodeDecodeError:
            raise WebError("DOCUMENT_ENCODING_INVALID", 409) from None

        if answer_set:
            answer_parts = []
            for span in question_mapping["spans"]:
                start, end = span["start"], span["end"]
                if start < 0 or end <= start or end > len(markdown):
                    raise WebError("ANSWER_SET_CORRUPT", 409)
                excerpt = markdown[start:end]
                if excerpt != span["text"] or digest(excerpt.encode("utf-8")) != span["textHash"]:
                    raise WebError("ANSWER_SET_CORRUPT", 409)
                answer_parts.append(excerpt)
        elif question_mapping["selectorKind"] == "whole_document":
            answer_parts = [markdown]
        else:
            answer_parts = []
        query = None if question_mapping["noAnswer"] else "\n".join([question["prompt"], *answer_parts]).strip()
        if query and len(query) > MAX_QUERY_CHARS:
            raise WebError("RETRIEVAL_QUERY_TOO_LARGE", 413)
        return {
            "submission": sub,
            "exam": exam,
            "snapshot": snapshot,
            "answerSet": answer_set,
            "question": question,
            "mapping": question_mapping,
            "document": document,
            "query": query,
        }

    def execute(identity):
        try:
            with store.transaction() as db:
                attempt = store.get(db, identity, "retrieval-run")
                snapshot = store.get(db, attempt["knowledgeSnapshotId"], "knowledge-snapshot")
                source_records = []
                for source in snapshot["manifest"]["sources"]:
                    material = store.get(db, source["materialId"], "exam-material")
                    if (
                        material["examId"] != attempt["examId"]
                        or material["kind"] != "reference"
                        or material["sha256"] != source["sha256"]
                    ):
                        raise WebError("SOURCE_VERSION_UNAVAILABLE", 409)
                    source_records.append((source, material))

            for source, material in source_records:
                path = store.path(material["path"])
                if digest(path.read_bytes()) != source["sha256"]:
                    raise WebError("SOURCE_VERSION_UNAVAILABLE", 409)

            kb = kb_factory()
            if kb._embedding_name() != snapshot["manifest"]["config"]["embeddingModel"]:
                raise WebError("EMBEDDING_CONFIG_MISMATCH", 409)
            index_info = kb._collection_info(snapshot["_collectionName"])
            if index_info["generation_id"] != snapshot["generationId"]:
                raise WebError("KNOWLEDGE_SNAPSHOT_UNAVAILABLE", 409)
            hits = kb.retrieve(
                snapshot["_collectionName"],
                attempt["_query"],
                top_k=TOP_K,
                doc_type="tai_lieu",
            )
            sources_by_hash = {}
            materials_by_id = {material["id"]: material for _, material in source_records}
            for source, _material in source_records:
                sources_by_hash.setdefault(source["sha256"], source["materialId"])

            selected = []
            context_chars = 0
            rejected = 0
            for hit in hits:
                score = hit.get("score")
                text = hit.get("text")
                if (
                    not isinstance(score, (int, float))
                    or not math.isfinite(float(score))
                    or float(score) < MIN_SIMILARITY
                    or not isinstance(text, str)
                    or not _has_lexical_support(attempt["_query"], text)
                ):
                    rejected += 1
                    continue
                chunk = kb.get_chunk(snapshot["_collectionName"], hit["chunk_id"])
                if (
                    chunk is None
                    or chunk["chunk_id"] != hit["chunk_id"]
                    or chunk["text"] != text
                    or digest(chunk["text"].encode("utf-8")) != digest(text.encode("utf-8"))
                    or chunk["doc_type"] != "tai_lieu"
                ):
                    rejected += 1
                    continue
                source_hash = chunk["source_sha256"]
                source_id = sources_by_hash.get(source_hash)
                if source_id is None:
                    rejected += 1
                    continue
                material = materials_by_id[source_id]
                locator = _locator(chunk)
                header = f"[sourceHash:{source_hash} chunk:{chunk['chunk_id']}]\n"
                added_chars = len(header) + len(text) + 2
                if context_chars + added_chars > MAX_CONTEXT_CHARS:
                    rejected += 1
                    continue
                selected.append(
                    {
                        "materialId": source_id,
                        "material": material,
                        "sourceHash": source_hash,
                        "chunk": chunk,
                        "score": float(score),
                        "locator": locator,
                        "contextText": header + text,
                        "charCount": added_chars,
                    }
                )
                context_chars += added_chars

            context = "\n\n".join(item["contextText"] for item in selected)
            now = _now()
            with store.transaction() as db:
                attempt = store.get(db, identity, "retrieval-run")
                sub = store.get(db, attempt["submissionId"], "submission")
                exam = read_exam(store, db, sub["examId"])
                if attempt.get("answerSetRevisionId"):
                    answer_is_stale = (
                        sub.get("currentAnswerSetRevisionId") != attempt["answerSetRevisionId"]
                    )
                else:
                    answer_is_stale = (
                        sub.get("currentAnswerSetRevisionId") is not None
                        or fingerprint(sub.get("answerMap")) != attempt["answerSetHash"]
                    )
                is_stale = (
                    sub.get("revision") != attempt["revision"]
                    or answer_is_stale
                    or sub.get("currentDocumentSnapshotId") != attempt["documentSnapshotId"]
                    or exam.get("currentKnowledgeSnapshotId") != attempt["knowledgeSnapshotId"]
                    or exam.get("currentKnowledgeManifestHash") != attempt["knowledgeManifestHash"]
                    or exam.get("rubricRevision") != attempt["rubricRevisionId"]
                    or exam.get("rubricRevisionHash") != attempt["rubricRevisionHash"]
                )
                evidence_ids = []
                for item in selected:
                    chunk = item["chunk"]
                    evidence_id = uid()
                    quote_hash = digest(chunk["text"].encode("utf-8"))
                    evidence = {
                        "id": evidence_id,
                        "examId": attempt["examId"],
                        "submissionId": attempt["submissionId"],
                        "retrievalId": identity,
                        "knowledgeSnapshotId": attempt["knowledgeSnapshotId"],
                        "knowledgeManifestHash": attempt["knowledgeManifestHash"],
                        "sourceId": item["materialId"],
                        "sourceHash": item["sourceHash"],
                        "sourceName": item["material"]["filename"],
                        "chunkId": chunk["chunk_id"],
                        "score": item["score"],
                        "quoteHash": quote_hash,
                        "locator": item["locator"],
                        "createdAt": now,
                        "_quote": chunk["text"],
                    }
                    store.save(db, "evidence", evidence)
                    evidence_ids.append(evidence_id)
                attempt.update(
                    status="completed" if selected else "noEvidence",
                    evidenceIds=evidence_ids,
                    candidateCount=len(hits),
                    rejectedCandidateCount=rejected,
                    contextCharacters=len(context),
                    contextHash=digest(context.encode("utf-8")) if context else None,
                    isStale=is_stale,
                    _context=context,
                    job={"type": "retrieval", "status": "complete", "errorCode": None},
                    updatedAt=now,
                )
                store.save(db, "retrieval-run", attempt)
        except Exception as exc:
            code = exc.code if isinstance(exc, WebError) else "RETRIEVAL_FAILED"
            with store.transaction() as db:
                try:
                    attempt = store.get(db, identity, "retrieval-run")
                except WebError:
                    return
                attempt.update(
                    status="failed",
                    evidenceIds=[],
                    isStale=False,
                    job={"type": "retrieval", "status": "failed", "errorCode": code},
                    updatedAt=_now(),
                )
                store.save(db, "retrieval-run", attempt)

    @router.post("/api/v1/submissions/{submission_id}/retrievals", status_code=202)
    def start(
        submission_id: str,
        body: RetrievalInput,
        idempotency_key: str = Header("", alias="Idempotency-Key"),
    ):
        signature = fingerprint({"submissionId": submission_id, **body.model_dump()})
        with store.transaction() as db:
            previous = store.replay(db, f"retrieval:{submission_id}", idempotency_key, signature)
            if previous:
                return {"retrievalId": previous, "pollUrl": f"/api/v1/submissions/{submission_id}/retrievals/{previous}"}
            jobs.busy(db)
            inputs = read_inputs(db, submission_id, body)
            identity = uid()
            now = _now()
            no_answer = inputs["query"] is None
            query_hash = digest(inputs["query"].encode("utf-8")) if inputs["query"] else None
            policy = {
                "topK": TOP_K,
                "minSimilarity": MIN_SIMILARITY,
                "minimumContentTermOverlap": MIN_CONTENT_TERM_OVERLAP,
                "maxContextChars": MAX_CONTEXT_CHARS,
                "version": "lexical-support-v1",
            }
            answer_set_hash = (
                inputs["answerSet"]["hash"]
                if inputs["answerSet"]
                else fingerprint(inputs["mapping"])
            )
            document_id = inputs["document"]["id"]
            input_fingerprint = fingerprint(
                {
                    "submissionId": submission_id,
                    "submissionRevision": body.revision,
                    "answerSetRevisionId": inputs["answerSet"]["id"] if inputs["answerSet"] else None,
                    "answerSetHash": answer_set_hash,
                    "documentSnapshotId": document_id,
                    "documentContentHash": inputs["document"]["contentHash"],
                    "rubricRevisionId": inputs["exam"]["rubricRevision"],
                    "rubricRevisionHash": inputs["exam"]["rubricRevisionHash"],
                    "knowledgeSnapshotId": inputs["snapshot"]["id"],
                    "knowledgeManifestHash": inputs["snapshot"]["manifestHash"],
                    "questionId": body.questionId,
                    "queryHash": query_hash,
                    "policy": policy,
                }
            )
            attempt = {
                "id": identity,
                "examId": inputs["exam"]["id"],
                "submissionId": submission_id,
                "questionId": body.questionId,
                "revision": body.revision,
                "answerSetRevisionId": inputs["answerSet"]["id"] if inputs["answerSet"] else None,
                "answerSetHash": answer_set_hash,
                "documentSnapshotId": document_id,
                "documentContentHash": inputs["document"]["contentHash"],
                "knowledgeSnapshotId": inputs["snapshot"]["id"],
                "knowledgeManifestHash": inputs["snapshot"]["manifestHash"],
                "rubricRevisionId": inputs["exam"]["rubricRevision"],
                "rubricRevisionHash": inputs["exam"]["rubricRevisionHash"],
                "inputFingerprint": input_fingerprint,
                "status": "noAnswer" if no_answer else "running",
                "policy": policy,
                "queryHash": query_hash,
                "evidenceIds": [],
                "candidateCount": 0,
                "rejectedCandidateCount": 0,
                "contextCharacters": 0,
                "isStale": False,
                "job": {"type": "retrieval", "status": "complete" if no_answer else "running", "errorCode": None},
                "createdAt": now,
                "updatedAt": now,
                "_query": inputs["query"],
                "_collectionName": inputs["snapshot"]["_collectionName"],
            }
            store.save(db, "retrieval-run", attempt)
            store.claim(db, f"retrieval:{submission_id}", idempotency_key, signature, identity)
        if not no_answer:
            try:
                if jobs.executor is None:
                    raise RuntimeError("job executor is unavailable")
                jobs.executor.submit(execute, identity)
            except Exception:
                with store.transaction() as db:
                    attempt = store.get(db, identity, "retrieval-run")
                    attempt.update(status="failed", job={"type": "retrieval", "status": "failed", "errorCode": "RETRIEVAL_EXECUTOR_UNAVAILABLE"})
                    store.save(db, "retrieval-run", attempt)
                raise WebError("RETRIEVAL_EXECUTOR_UNAVAILABLE", 503) from None
        return {"retrievalId": identity, "pollUrl": f"/api/v1/submissions/{submission_id}/retrievals/{identity}"}

    @router.get("/api/v1/submissions/{submission_id}/retrievals")
    def list_retrievals(
        submission_id: str,
        page: int = Query(1, ge=1),
        page_size: int = Query(20, ge=1, le=100, alias="pageSize"),
    ):
        with store.transaction() as db:
            store.get(db, submission_id, "submission")
            rows = [item for item in store.list(db, "retrieval-run") if item["submissionId"] == submission_id]
        start_index = (page - 1) * page_size
        return {
            "data": [_public(item) for item in rows[start_index : start_index + page_size]],
            "pagination": {"page": page, "pageSize": page_size, "totalItems": len(rows)},
        }

    @router.get("/api/v1/submissions/{submission_id}/retrievals/{identity}")
    def get_retrieval(submission_id: str, identity: str):
        with store.transaction() as db:
            store.get(db, submission_id, "submission")
            attempt = store.get(db, identity, "retrieval-run")
            if attempt["submissionId"] != submission_id:
                raise WebError("NOT_FOUND", 404)
            return _public(attempt)

    @router.get("/api/v1/evidence/{identity}")
    def get_evidence(identity: str):
        with store.transaction() as db:
            evidence = store.get(db, identity, "evidence")
            snapshot = store.get(db, evidence["knowledgeSnapshotId"], "knowledge-snapshot")
            if snapshot["examId"] != evidence["examId"]:
                raise WebError("NOT_FOUND", 404)
            source = next(
                (
                    item
                    for item in snapshot["manifest"]["sources"]
                    if item["materialId"] == evidence["sourceId"]
                    and item["sha256"] == evidence["sourceHash"]
                ),
                None,
            )
            if source is None:
                return _unavailable(evidence, "EVIDENCE_SOURCE_UNAVAILABLE")
            try:
                material = store.get(db, evidence["sourceId"], "exam-material")
            except WebError:
                return _unavailable(evidence, "EVIDENCE_SOURCE_UNAVAILABLE")
            if material["examId"] != evidence["examId"] or material["kind"] != "reference":
                return _unavailable(evidence, "EVIDENCE_SOURCE_UNAVAILABLE")
            try:
                material_path = store.path(material["path"])
            except WebError:
                return _unavailable(evidence, "EVIDENCE_SOURCE_UNAVAILABLE")
            collection_name = snapshot["_collectionName"]
            expected_generation = snapshot["generationId"]

        try:
            source_bytes = material_path.read_bytes()
        except OSError:
            return _unavailable(evidence, "EVIDENCE_SOURCE_UNAVAILABLE")
        if digest(source_bytes) != evidence["sourceHash"]:
            return _unavailable(evidence, "EVIDENCE_SOURCE_UNAVAILABLE")
        try:
            kb = kb_factory()
            info = kb._collection_info(collection_name)
            if info["generation_id"] != expected_generation:
                return _unavailable(evidence, "EVIDENCE_SNAPSHOT_UNAVAILABLE")
            chunk = kb.get_chunk(collection_name, evidence["chunkId"])
            quote = (chunk or {}).get("text")
            if (
                chunk is None
                or chunk["source_sha256"] != evidence["sourceHash"]
                or chunk["doc_type"] != "tai_lieu"
                or chunk["chunk_id"] != evidence["chunkId"]
                or digest(quote.encode("utf-8")) != evidence["quoteHash"]
                or quote != evidence["_quote"]
                or _locator(chunk) != evidence["locator"]
                or material["filename"] != evidence["sourceName"]
            ):
                return _unavailable(evidence, "EVIDENCE_SNAPSHOT_UNAVAILABLE")
        except Exception:
            return _unavailable(evidence, "EVIDENCE_SNAPSHOT_UNAVAILABLE")
        return {
            **_public(evidence),
            "available": True,
            "unavailableReason": None,
            "quote": quote,
            "sourceUrl": f"/api/v1/exams/{evidence['examId']}/materials/{evidence['sourceId']}/file",
        }

    return router
