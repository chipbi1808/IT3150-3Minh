"""Durable per-question grading jobs over pinned rubric, answer and evidence inputs."""

from datetime import datetime, timezone
from collections import Counter
from decimal import Decimal
import hashlib

from fastapi import APIRouter, Header, Query

from src.grading.adapter import GradingAdapter, QuestionGradingInput
from src.grading.grader import Grader
from src.grading.llm import StructuredLLM, UnknownOutcomeError
from src.grading.prompts import GRADER_PROMPT, GRADER_SYSTEM, RUBRIC_ONLY_SYSTEM
from src.grading.schemas import GradingResult
from .drafts import has_unpublished_review_text
from .dto import GradingRetryInput, GradingRunInput
from .exams import read_exam
from .grading_freshness import is_stale as _shared_is_stale, result_fingerprint
from .knowledge_index import _manifest, _source_rows
from .store import WebError, digest, fingerprint, uid


def _now():
    return datetime.now(timezone.utc).isoformat()


def _public(value):
    if isinstance(value, dict):
        return {key: _public(item) for key, item in value.items() if not key.startswith("_")}
    if isinstance(value, list):
        return [_public(item) for item in value]
    return value


def _config_snapshot(adapter):
    config = adapter.grader.llm.config
    return {
        "model": config.model,
        "temperature": config.temperature,
        "maxOutputTokens": config.max_output_tokens,
        "maxRetries": config.max_retries,
        "maxCalls": config.max_calls,
        "connectTimeoutSeconds": config.connect_timeout,
        "readTimeoutSeconds": config.read_timeout,
        "jobTimeoutSeconds": config.job_timeout,
        "maxContextTokens": config.max_context_tokens,
        "offline": config.offline,
    }


def _prompt_hash(mode="rag"):
    system = RUBRIC_ONLY_SYSTEM if mode == "rubric_only" else GRADER_SYSTEM
    value = f"{system}\n{GRADER_PROMPT.template}".encode("utf-8")
    return hashlib.sha256(value).hexdigest()


def _grade_fingerprint(inputs, config):
    return fingerprint(
        {
            "schemaVersion": 1,
            "questions": [item.fingerprint for item in inputs],
            "gradingConfig": config,
            "promptHash": _prompt_hash(inputs[0].grading_mode),
            "responseSchemaHash": fingerprint(GradingResult.model_json_schema()),
        }
    )


def _locator(chunk):
    if isinstance(chunk.get("page"), int):
        return {"kind": "pdfPage", "page": chunk["page"], "section": chunk["section"]}
    return {"kind": "section", "section": chunk["section"]}


def grading_runs_router(store, jobs, *, grading_adapter_factory=None, knowledge_base_factory=None):
    router = APIRouter()

    def adapter_factory():
        if grading_adapter_factory is not None:
            return grading_adapter_factory()
        return GradingAdapter(Grader(StructuredLLM()))

    def kb_factory():
        if knowledge_base_factory is not None:
            return knowledge_base_factory()
        from src.rag.config import get_config
        from src.rag.knowledge_base import KnowledgeBase

        return KnowledgeBase(config=get_config(chroma_path=store.root / "chroma"))

    def prepare(submission_id, body, adapter):
        with store.transaction() as db:
            initial_sub = store.get(db, submission_id, "submission")
            initial_exam = read_exam(store, db, initial_sub["examId"])
        use_rag = initial_exam["gradingMode"] == "rag"
        if use_rag and (not body.knowledgeSnapshotId or not body.retrievals):
            raise WebError("RAG_INPUT_REQUIRED", 422)
        kb = kb_factory() if use_rag else None
        config = _config_snapshot(adapter)
        requested = {item.questionId: item.retrievalId for item in body.retrievals}
        with store.transaction() as db:
            sub = store.get(db, submission_id, "submission")
            if sub["revision"] != body.revision:
                raise WebError("STALE_REVISION", 409)
            if not sub.get("active", True):
                raise WebError("SUBMISSION_NOT_ACTIVE", 409)
            if sub.get("status") != "OCR_APPROVED" or sub.get("hasUnpublishedChanges") or has_unpublished_review_text(store, db, sub):
                raise WebError("APPROVED_DOCUMENT_REQUIRED", 409)
            exam = read_exam(store, db, sub["examId"])
            if exam["gradingMode"] != initial_exam["gradingMode"] or exam["gradingModeRevision"] != initial_exam["gradingModeRevision"]:
                raise WebError("GRADING_INPUT_STALE", 409)
            rubric_id = exam.get("rubricRevision")
            if not rubric_id or not exam.get("rubricRevisionHash"):
                raise WebError("RUBRIC_NOT_READY", 409)
            rubric = store.get(db, rubric_id, "rubric-revision")
            if rubric["examId"] != exam["id"] or rubric["hash"] != exam["rubricRevisionHash"]:
                raise WebError("RUBRIC_NOT_READY", 409)
            knowledge_id = body.knowledgeSnapshotId
            knowledge = None
            if not use_rag and (knowledge_id is not None or requested):
                raise WebError("RAG_INPUT_NOT_ALLOWED", 422)
            if use_rag:
                if not knowledge_id or not requested:
                    raise WebError("RAG_INPUT_REQUIRED", 422)
                knowledge = store.get(db, knowledge_id, "knowledge-snapshot")
                if (
                    knowledge["examId"] != exam["id"]
                    or knowledge["status"] != "ready"
                    or exam.get("currentKnowledgeSnapshotId") != knowledge_id
                    or exam.get("currentKnowledgeManifestHash") != knowledge["manifestHash"]
                    or not exam.get("retrievalReady")
                ):
                    raise WebError("KNOWLEDGE_SNAPSHOT_STALE", 409)
                sources = _source_rows(store, db, exam["id"])
                if fingerprint(_manifest(exam["id"], sources, knowledge["manifest"]["config"])) != knowledge["manifestHash"]:
                    raise WebError("KNOWLEDGE_SNAPSHOT_STALE", 409)
                if kb._embedding_name() != knowledge["manifest"]["config"]["embeddingModel"]:
                    raise WebError("EMBEDDING_CONFIG_MISMATCH", 409)
                if kb._collection_info(knowledge["_collectionName"])["generation_id"] != knowledge["generationId"]:
                    raise WebError("KNOWLEDGE_SNAPSHOT_UNAVAILABLE", 409)

            answer_set = None
            legacy = None
            if body.answerSetRevisionId:
                answer_set = store.get(db, body.answerSetRevisionId, "answer-set-revision")
                if (
                    answer_set["submissionId"] != submission_id
                    or answer_set["examId"] != exam["id"]
                    or sub.get("currentAnswerSetRevisionId") != answer_set["id"]
                    or answer_set["documentSnapshotId"] != sub.get("currentDocumentSnapshotId")
                    or answer_set["rubricRevisionId"] != rubric_id
                    or answer_set["rubricRevisionHash"] != rubric["hash"]
                ):
                    raise WebError("ANSWER_SET_STALE", 409)
            elif sub.get("currentAnswerSetRevisionId"):
                raise WebError("ANSWER_SET_STALE", 409)
            else:
                legacy = sub.get("answerMap")
                if (
                    len(rubric["questions"]) != 1
                    or not legacy
                    or legacy.get("selectorKind") != "whole_document"
                    or legacy.get("questionId") != rubric["questions"][0]["id"]
                    or legacy.get("documentSnapshotId") != sub.get("currentDocumentSnapshotId")
                    or legacy.get("examRevisionId") != exam.get("revision")
                ):
                    raise WebError("ANSWER_SET_REQUIRED", 409)

            if sub.get("currentAnswerSetRevisionId") and answer_set is None:
                raise WebError("ANSWER_SET_REQUIRED", 409)
            document = store.get(db, sub.get("currentDocumentSnapshotId", ""), "document")
            # Reference publication changes exam revision without changing OCR.
            # The current approved pointer, bytes, and AnswerSet/rubric pins are
            # checked separately; an old exam label must not force OCR approval again.
            if document["submissionId"] != submission_id:
                raise WebError("DOCUMENT_SNAPSHOT_STALE", 409)
            document_raw = store.path(document["path"]).read_bytes()
            if digest(document_raw) != document["contentHash"]:
                raise WebError("DOCUMENT_HASH_MISMATCH", 409)
            try:
                markdown = document_raw.decode("utf-8", errors="strict")
            except UnicodeDecodeError:
                raise WebError("DOCUMENT_ENCODING_INVALID", 409) from None

            questions = rubric["questions"]
            if use_rag and set(requested) != {item["id"] for item in questions}:
                raise WebError("RETRIEVAL_SET_INCOMPLETE", 422)
            if body.answerSetRevisionId and answer_set["id"] != sub.get("currentAnswerSetRevisionId"):
                raise WebError("ANSWER_SET_STALE", 409)

            pins = {item["sha256"]: item["materialId"] for item in knowledge["manifest"]["sources"]} if knowledge else {}
            input_values = []
            no_answers = {}
            retrieval_ids = {}
            for question in questions:
                question_id = question["id"]
                mapping = (
                    next((item for item in answer_set["questions"] if item["questionId"] == question_id), None)
                    if answer_set else
                    {"questionId": question_id, "selectorKind": "whole_document", "noAnswer": False, "spans": []}
                )
                if mapping is None:
                    raise WebError("ANSWER_SET_INCOMPLETE", 409)
                spans = mapping.get("spans", [])
                answer_parts = []
                for span in spans:
                    start, end = span["start"], span["end"]
                    if start < 0 or end <= start or end > len(markdown):
                        raise WebError("ANSWER_SET_CORRUPT", 409)
                    text = markdown[start:end]
                    if text != span["text"] or digest(text.encode("utf-8")) != span["textHash"]:
                        raise WebError("ANSWER_SET_CORRUPT", 409)
                    answer_parts.append(text)
                answer = markdown if mapping.get("selectorKind") == "whole_document" else "\n".join(answer_parts)
                no_answer = bool(mapping.get("noAnswer"))
                retrieval_id = requested.get(question_id)
                retrieval = None
                evidence_inputs = []
                if use_rag:
                    retrieval = store.get(db, retrieval_id, "retrieval-run")
                    legacy_mapping = {
                        "questionId": question_id,
                        "selectorKind": "whole_document",
                        "noAnswer": False,
                        "spans": [],
                    }
                    expected_answer_hash = answer_set["hash"] if answer_set else fingerprint(legacy_mapping)
                    if (
                        retrieval["examId"] != exam["id"]
                        or retrieval["submissionId"] != submission_id
                        or retrieval["questionId"] != question_id
                        or retrieval["revision"] != body.revision
                        or retrieval["answerSetRevisionId"] != (answer_set["id"] if answer_set else None)
                        or retrieval["answerSetHash"] != expected_answer_hash
                        or retrieval["documentSnapshotId"] != document["id"]
                        or retrieval["documentContentHash"] != document["contentHash"]
                        or retrieval["rubricRevisionId"] != rubric_id
                        or retrieval["rubricRevisionHash"] != rubric["hash"]
                        or retrieval["knowledgeSnapshotId"] != knowledge_id
                        or retrieval["knowledgeManifestHash"] != knowledge["manifestHash"]
                        or retrieval.get("isStale")
                        or retrieval["job"]["status"] != "complete"
                        or retrieval["status"] not in ("completed", "noAnswer", "noEvidence")
                        or (no_answer and retrieval["status"] != "noAnswer")
                        or (not no_answer and retrieval["status"] == "noAnswer")
                    ):
                        raise WebError("RETRIEVAL_INPUT_STALE", 409)

                    evidence_inputs = []
                    for evidence_id in retrieval["evidenceIds"]:
                        evidence = store.get(db, evidence_id, "evidence")
                        material = store.get(db, evidence["sourceId"], "exam-material")
                        source_hash = evidence["sourceHash"]
                        if (
                            evidence["retrievalId"] != retrieval_id
                            or evidence["examId"] != exam["id"]
                            or evidence["submissionId"] != submission_id
                            or evidence["knowledgeSnapshotId"] != knowledge_id
                            or evidence["knowledgeManifestHash"] != knowledge["manifestHash"]
                            or material["examId"] != exam["id"]
                            or material["kind"] != "reference"
                            or material["sha256"] != source_hash
                            or pins.get(source_hash) != material["id"]
                        ):
                            raise WebError("EVIDENCE_PIN_MISMATCH", 409)
                        source_path = store.path(material["path"])
                        if digest(source_path.read_bytes()) != source_hash:
                            raise WebError("SOURCE_VERSION_UNAVAILABLE", 409)
                        chunk = kb.get_chunk(knowledge["_collectionName"], evidence["chunkId"])
                        if (
                            not chunk
                            or chunk["chunk_id"] != evidence["chunkId"]
                            or chunk["source_sha256"] != source_hash
                            or digest(chunk["text"].encode("utf-8")) != evidence["quoteHash"]
                            or chunk["text"] != evidence.get("_quote")
                            or evidence["locator"] != _locator(chunk)
                        ):
                            raise WebError("EVIDENCE_PIN_MISMATCH", 409)
                        evidence_inputs.append(
                            {
                                "id": evidence["id"],
                                "chunkId": evidence["chunkId"],
                                "sourceId": material["id"],
                                "sourceHash": source_hash,
                                "sourceName": material["filename"],
                                "score": evidence["score"],
                                "locator": evidence["locator"],
                                "quote": chunk["text"],
                                "doc_type": chunk["doc_type"],
                            }
                        )

                value = QuestionGradingInput.from_official(
                    question=question,
                    answer=answer,
                    answer_spans=spans,
                    no_answer=no_answer,
                    rubric_revision=rubric,
                    answer_set_revision_id=answer_set["id"] if answer_set else None,
                    answer_set_hash=answer_set["hash"] if answer_set else None,
                    document_snapshot_id=document["id"],
                    document_content_hash=document["contentHash"],
                    knowledge_snapshot_id=knowledge_id,
                    knowledge_manifest_hash=knowledge["manifestHash"] if knowledge else None,
                    retrieval_id=retrieval_id,
                    input_fingerprint=retrieval["inputFingerprint"] if retrieval else None,
                    grading_mode=exam["gradingMode"],
                    grading_mode_revision=exam["gradingModeRevision"],
                    evidence=evidence_inputs,
                )
                input_values.append(value)
                no_answers[question_id] = no_answer
                if use_rag:
                    retrieval_ids[question_id] = retrieval_id

        return input_values, no_answers, retrieval_ids, config

    def _is_stale_in_db(db, run):
        return _shared_is_stale(store, db, run)

    def is_stale(run):
        with store.transaction() as db:
            return _is_stale_in_db(db, run)

    def public_run(run):
        value = {"gradingMode": "rag", "gradingModeRevision": 0, **_public(run)}
        adapter = adapter_factory()
        current_config = _config_snapshot(adapter) if adapter is not None else None
        with store.transaction() as db:
            value["isStale"] = bool(
                value.get("isStale")
                or _shared_is_stale(
                    store,
                    db,
                    run,
                    current_grading_config=current_config,
                    current_prompt_hash=_prompt_hash(run.get("gradingMode", "rag")),
                    knowledge_base=kb_factory() if run.get("gradingMode", "rag") == "rag" else None,
                )
            )
        value["resultFingerprint"] = result_fingerprint(run)
        return value

    def execute(identity, question_ids, retry_unknown_ids, adapter):
        with store.transaction() as db:
            run = store.get(db, identity, "grading-run")
        if _config_snapshot(adapter) != run["gradingConfig"]:
            _finish_job(identity, "failed", "GRADING_CONFIG_CHANGED")
            return
        input_map = run["_inputs"]
        for question_id in question_ids:
            question_input = QuestionGradingInput.model_validate(input_map[question_id])
            no_answer = run["_noAnswers"].get(question_id, False)
            now = _now()
            with store.transaction() as db:
                run = store.get(db, identity, "grading-run")
                question = next(item for item in run["questions"] if item["questionId"] == question_id)
                attempt_number = len(question["attempts"]) + 1
                attempt = {
                    "number": attempt_number,
                    "status": "started",
                    "startedAt": now,
                    "finishedAt": None,
                    "errorCode": None,
                }
                question.update(status="running", errorCode=None, attempts=[*question["attempts"], attempt])
                run.update(activeQuestionId=question_id, status="running", updatedAt=now)
                run["job"].update(status="running", errorCode=None)
                store.save(db, "grading-run", run)

            if no_answer:
                result = _no_answer_result(question_input)
                _save_question(identity, question_id, "noAnswer", result, None, None)
                continue
            if not question_input.answer.strip():
                _save_question(
                    identity,
                    question_id,
                    "needs_review",
                    {"totalScore": None, "maxScore": str(question_input.max_score), "criteria": [], "feedback": "", "issues": ["EMPTY_ANSWER_NOT_CONFIRMED"]},
                    "EMPTY_ANSWER_NOT_CONFIRMED",
                    None,
                )
                continue
            if question_input.grading_mode == "rag" and not question_input.evidence:
                _save_question(
                    identity,
                    question_id,
                    "needs_review",
                    {"totalScore": None, "maxScore": str(question_input.max_score), "criteria": [], "feedback": "", "issues": ["NO_EVIDENCE"]},
                    "NO_EVIDENCE",
                    None,
                )
                continue
            try:
                with store.transaction() as db:
                    current = store.get(db, identity, "grading-run")
                    current_question = next(item for item in current["questions"] if item["questionId"] == question_id)
                    current_question["attempts"][-1]["status"] = "dispatching"
                    store.save(db, "grading-run", current)
                outcome = adapter.grade(question_input, retry_unknown=question_id in retry_unknown_ids)
                result, public_status = build_grading_result(question_input, outcome)
                _save_question(identity, question_id, public_status, result, None, outcome.execution.raw_response)
            except UnknownOutcomeError:
                _save_question(identity, question_id, "unknown_outcome", None, "GRADING_PROVIDER_UNKNOWN_OUTCOME", None)
                _finish_job(identity, "unknown_outcome", "GRADING_PROVIDER_UNKNOWN_OUTCOME")
                return
            except Exception:
                _save_question(identity, question_id, "error", None, "GRADING_FAILED", None)
                _finish_job(identity, "partial", "GRADING_FAILED")
                return
        _finish_job(identity, None, None)

    def _save_question(identity, question_id, status, result, error_code, raw_response):
        with store.transaction() as db:
            run = store.get(db, identity, "grading-run")
            question = next(item for item in run["questions"] if item["questionId"] == question_id)
            question.update(status=status, result=result, errorCode=error_code)
            question["attempts"][-1].update(status=status, finishedAt=_now(), errorCode=error_code)
            if raw_response is not None:
                question["_rawResponse"] = raw_response
            run.update(activeQuestionId=None, isStale=bool(run.get("isStale") or _is_stale_in_db(db, run)), updatedAt=_now())
            store.save(db, "grading-run", run)

    def _finish_job(identity, final_status, error_code):
        with store.transaction() as db:
            run = store.get(db, identity, "grading-run")
            states = [item["status"] for item in run["questions"]]
            successful = {"complete", "needs_review", "noAnswer"}
            if final_status is None:
                if all(state in successful for state in states):
                    final_status = "complete"
                elif any(state in {"unknown_outcome"} for state in states):
                    final_status = "unknown_outcome"
                    error_code = error_code or "GRADING_PROVIDER_UNKNOWN_OUTCOME"
                elif any(state == "error" for state in states):
                    final_status = "partial" if any(state in successful for state in states) else "failed"
                    error_code = error_code or "GRADING_FAILED"
                else:
                    final_status = "partial"
            run["status"] = final_status
            run["job"].update(status=final_status, errorCode=error_code)
            run.update(activeQuestionId=None, isStale=bool(run.get("isStale") or _is_stale_in_db(db, run)), updatedAt=_now())
            store.save(db, "grading-run", run)

    @router.post("/api/v1/submissions/{submission_id}/grading-runs", status_code=202)
    def start(submission_id: str, body: GradingRunInput, idempotency_key: str = Header("", alias="Idempotency-Key")):
        adapter = adapter_factory()
        signature = fingerprint({"submissionId": submission_id, **body.model_dump(mode="json")})
        scope = f"grading:{submission_id}"
        with store.transaction() as db:
            previous = store.replay(db, scope, idempotency_key, signature)
            if previous:
                return {"gradingRunId": previous, "pollUrl": f"/api/v1/submissions/{submission_id}/grading-runs/{previous}"}
            jobs.busy(db)
        inputs, no_answers, retrieval_ids, config = prepare(submission_id, body, adapter)
        run_fingerprint = _grade_fingerprint(inputs, config)
        with store.transaction() as db:
            jobs.busy(db)
            existing = next(
                (
                    item
                    for item in store.list(db, "grading-run")
                    if item["submissionId"] == submission_id
                    and item["inputFingerprint"] == run_fingerprint
                    and not item.get("isStale")
                    and not _is_stale_in_db(db, item)
                ),
                None,
            )
            if existing:
                store.claim(db, scope, idempotency_key, signature, existing["id"])
                return {
                    "gradingRunId": existing["id"],
                    "pollUrl": f"/api/v1/submissions/{submission_id}/grading-runs/{existing['id']}",
                }
            identity = uid()
            now = _now()
            first = inputs[0]
            current_submission = store.get(db, submission_id, "submission")
            current_exam = read_exam(store, db, current_submission["examId"])
            questions = [
                {"questionId": item.question_id, "retrievalId": retrieval_ids.get(item.question_id), "status": "pending", "attempts": [], "result": None, "errorCode": None}
                for item in inputs
            ]
            run = {
                "id": identity,
                "examId": store.get(db, submission_id, "submission")["examId"],
                "examRevision": current_exam["revision"],
                "gradingMode": first.grading_mode,
                "gradingModeRevision": first.grading_mode_revision,
                "submissionId": submission_id,
                "revision": body.revision,
                "answerSetRevisionId": first.answer_set_revision_id,
                "answerSetHash": first.answer_set_hash,
                "answerMapHash": fingerprint(current_submission.get("answerMap")) if not first.answer_set_revision_id else None,
                "documentSnapshotId": first.document_snapshot_id,
                "documentContentHash": first.document_content_hash,
                "rubricRevisionId": first.rubric_revision_id,
                "rubricRevisionHash": first.rubric_revision_hash,
                "knowledgeSnapshotId": first.knowledge_snapshot_id,
                "knowledgeManifestHash": first.knowledge_manifest_hash,
                "retrievalIds": retrieval_ids,
                "inputFingerprint": run_fingerprint,
                "gradingConfig": config,
                "promptHash": _prompt_hash(first.grading_mode),
                "status": "running",
                "questions": questions,
                "isStale": False,
                "job": {"type": "grading", "status": "running", "errorCode": None},
                "createdAt": now,
                "updatedAt": now,
                "_inputs": {item.question_id: item.snapshot() for item in inputs},
                "_noAnswers": no_answers,
            }
            if _is_stale_in_db(db, run):
                raise WebError("GRADING_INPUT_STALE", 409)
            store.save(db, "grading-run", run)
            store.claim(db, scope, idempotency_key, signature, identity)
        try:
            if jobs.executor is None:
                raise RuntimeError("job executor is unavailable")
            jobs.executor.submit(execute, identity, [item.question_id for item in inputs], set(), adapter)
        except Exception:
            _finish_job(identity, "failed", "GRADING_EXECUTOR_UNAVAILABLE")
            raise WebError("GRADING_EXECUTOR_UNAVAILABLE", 503) from None
        return {"gradingRunId": identity, "pollUrl": f"/api/v1/submissions/{submission_id}/grading-runs/{identity}"}

    @router.post("/api/v1/submissions/{submission_id}/grading-runs/{run_id}/retries", status_code=202)
    def retry(submission_id: str, run_id: str, body: GradingRetryInput, idempotency_key: str = Header("", alias="Idempotency-Key")):
        adapter = adapter_factory()
        signature = fingerprint({"submissionId": submission_id, "runId": run_id, **body.model_dump(mode="json")})
        scope = f"grading-retry:{run_id}"
        with store.transaction() as db:
            previous = store.replay(db, scope, idempotency_key, signature)
            if previous:
                return {"gradingRunId": previous, "pollUrl": f"/api/v1/submissions/{submission_id}/grading-runs/{run_id}"}
            jobs.busy(db)
            run = store.get(db, run_id, "grading-run")
            if run["submissionId"] != submission_id:
                raise WebError("NOT_FOUND", 404)
            if run["revision"] != body.revision or _is_stale_in_db(db, run):
                raise WebError("GRADING_INPUT_STALE", 409)
            by_id = {item["questionId"]: item for item in run["questions"]}
            if any(identity not in by_id or by_id[identity]["status"] not in ("pending", "error", "unknown_outcome") for identity in body.questionIds):
                raise WebError("GRADING_RETRY_NOT_ALLOWED", 409)
            retrievals = [
                {"questionId": qid, "retrievalId": run["retrievalIds"][qid]}
                for qid in run["retrievalIds"]
            ]
            input_body = GradingRunInput(
                revision=body.revision,
                answerSetRevisionId=run.get("answerSetRevisionId"),
                knowledgeSnapshotId=run["knowledgeSnapshotId"],
                retrievals=retrievals,
            )
        inputs, no_answers, _retrieval_ids, config = prepare(submission_id, input_body, adapter)
        if config != run["gradingConfig"]:
            raise WebError("GRADING_CONFIG_CHANGED", 409)
        if _grade_fingerprint(inputs, config) != run["inputFingerprint"]:
            raise WebError("GRADING_INPUT_STALE", 409)
        full_inputs = {
            value["question_id"]: QuestionGradingInput.model_validate(value)
            for value in run["_inputs"].values()
        }
        if any(item.fingerprint != full_inputs[item.question_id].fingerprint for item in inputs):
            raise WebError("GRADING_INPUT_STALE", 409)
        retry_unknown_ids = set()
        with store.transaction() as db:
            previous = store.replay(db, scope, idempotency_key, signature)
            if previous:
                return {"gradingRunId": previous, "pollUrl": f"/api/v1/submissions/{submission_id}/grading-runs/{run_id}"}
            jobs.busy(db)
            run = store.get(db, run_id, "grading-run")
            if run["revision"] != body.revision or _is_stale_in_db(db, run):
                raise WebError("GRADING_INPUT_STALE", 409)
            by_id = {item["questionId"]: item for item in run["questions"]}
            if any(identity not in by_id or by_id[identity]["status"] not in ("pending", "error", "unknown_outcome") for identity in body.questionIds):
                raise WebError("GRADING_RETRY_NOT_ALLOWED", 409)
            store.claim(db, scope, idempotency_key, signature, run_id)
            for question_id in body.questionIds:
                question = next(item for item in run["questions"] if item["questionId"] == question_id)
                if question["status"] == "unknown_outcome":
                    retry_unknown_ids.add(question_id)
                question.update(status="pending", errorCode=None)
            run.update(status="running", activeQuestionId=None, updatedAt=_now())
            run["job"].update(status="running", errorCode=None)
            store.save(db, "grading-run", run)
        try:
            if jobs.executor is None:
                raise RuntimeError("job executor is unavailable")
            jobs.executor.submit(execute, run_id, body.questionIds, retry_unknown_ids, adapter)
        except Exception:
            _finish_job(run_id, "failed", "GRADING_EXECUTOR_UNAVAILABLE")
            raise WebError("GRADING_EXECUTOR_UNAVAILABLE", 503) from None
        return {"gradingRunId": run_id, "pollUrl": f"/api/v1/submissions/{submission_id}/grading-runs/{run_id}"}

    @router.get("/api/v1/submissions/{submission_id}/grading-runs")
    def history(submission_id: str, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100, alias="pageSize")):
        with store.transaction() as db:
            store.get(db, submission_id, "submission")
            rows = [item for item in store.list(db, "grading-run") if item["submissionId"] == submission_id]
        start = (page - 1) * page_size
        return {"data": [public_run(item) for item in rows[start:start + page_size]], "pagination": {"page": page, "pageSize": page_size, "totalItems": len(rows)}}

    @router.get("/api/v1/submissions/{submission_id}/grading-runs/{run_id}")
    def get_run(submission_id: str, run_id: str):
        with store.transaction() as db:
            store.get(db, submission_id, "submission")
            run = store.get(db, run_id, "grading-run")
        if run["submissionId"] != submission_id:
            raise WebError("NOT_FOUND", 404)
        return public_run(run)

    return router


def build_grading_result(question_input, outcome):
    grade = outcome.execution.grade
    raw = outcome.execution.raw_response
    response_counts = Counter(item["criterion_id"] for item in (raw or {}).get("criteria", []))
    scored_rows = [item for item in grade.criteria if response_counts[item.criterion_id] == 1]
    criterion_inputs = {item.id: item for item in question_input.criteria}
    evidence_by_chunk = {item.chunk_id: item.evidence_id for item in question_input.evidence}
    result = {
        "totalScore": str(sum((Decimal(str(item.score)) for item in scored_rows), Decimal(0))) if len(scored_rows) == len(question_input.criteria) else None,
        "maxScore": str(grade.max_score),
        "criteria": [
            {
                "criterionId": item.criterion_id,
                "maxScore": str(criterion_inputs[item.criterion_id].max_score) if item.criterion_id in criterion_inputs else "0",
                "score": str(item.score),
                "comment": item.comment,
                "evidenceIds": [
                    evidence_by_chunk[chunk_id]
                    for chunk_id in item.evidence
                    if evidence_by_chunk.get(chunk_id)
                ],
                "chunkIds": item.evidence,
                "answerQuotes": item.answer_quotes,
            }
            for item in scored_rows
        ],
        "feedback": grade.feedback,
        "issues": grade.issues,
    }
    public_status = "complete" if grade.status == "ok" else "needs_review"
    return result, public_status


def _no_answer_result(inputs):
    return {
        "totalScore": "0",
        "maxScore": str(inputs.max_score),
        "criteria": [
            {
                "criterionId": item.id,
                "maxScore": str(item.max_score),
                "score": "0",
                "comment": "Đã xác nhận không có câu trả lời.",
                "evidenceIds": [],
                "chunkIds": [],
                "answerQuotes": [],
            }
            for item in inputs.criteria
        ],
        "feedback": "Câu này đã được xác nhận không có câu trả lời.",
        "issues": [],
    }
