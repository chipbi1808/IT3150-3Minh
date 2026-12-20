"""Server-side retrieval + grading workflow orchestration (U14)."""

from datetime import datetime, timezone

from fastapi import APIRouter, Header

from src.grading.adapter import GradingAdapter, QuestionGradingInput
from src.grading.grader import Grader
from src.grading.llm import StructuredLLM, UnknownOutcomeError
from .exams import read_exam
from .grading_freshness import is_stale as _shared_is_stale
from .grading_runs import (
    _config_snapshot,
    _grade_fingerprint,
    _locator,
    _no_answer_result,
    _prompt_hash,
    build_grading_result,
)
from .knowledge_index import _manifest, _source_rows
from .retrieval import (
    MAX_CONTEXT_CHARS,
    MAX_QUERY_CHARS,
    MIN_CONTENT_TERM_OVERLAP,
    MIN_SIMILARITY,
    TOP_K,
    select_supported_chunks,
)
from .store import WebError, digest, fingerprint, uid


def _now():
    return datetime.now(timezone.utc).isoformat()


def reconcile_grading_workflows_on_startup(store, db):
    now = _now()
    for gw in store.list(db, "grading-workflow"):
        if gw.get("status") != "running":
            continue
        gr_id = gw.get("gradingRunId")
        if gr_id:
            try:
                gr = store.get(db, gr_id, "grading-run")
                if gr.get("status") == "complete":
                    gw.update(status="complete", errorCode=None, updatedAt=now)
                    store.save(db, "grading-workflow", gw)
                    continue
            except WebError:
                pass
        gw.update(status="approved_grading_unknown", errorCode="PROCESS_INTERRUPTED", updatedAt=now)
        store.save(db, "grading-workflow", gw)


def _check_pins_fresh(store, db, gw):
    sub = store.get(db, gw["submissionId"], "submission")
    exam = read_exam(store, db, gw["examId"])
    if (
        not sub.get("active", True)
        or sub.get("status") != "OCR_APPROVED"
        or sub.get("hasUnpublishedChanges")
        or sub.get("revision") != gw["submissionRevision"]
        or sub.get("currentDocumentSnapshotId") != gw["documentSnapshotId"]
        or sub.get("currentAnswerSetRevisionId") != gw["answerSetRevisionId"]
        or exam.get("rubricRevision") != gw["rubricRevisionId"]
        or exam.get("rubricRevisionHash") != gw["rubricRevisionHash"]
        or exam.get("gradingMode") != gw["gradingMode"]
        or exam.get("gradingModeRevision") != gw["gradingModeRevision"]
    ):
        raise WebError("GRADING_INPUT_STALE", 409)
    rubric = store.get(db, gw["rubricRevisionId"], "rubric-revision")
    document = store.get(db, gw["documentSnapshotId"], "document")
    answer_set = store.get(db, gw["answerSetRevisionId"], "answer-set-revision")
    raw = store.path(document["path"]).read_bytes()
    if digest(raw) != gw["documentContentHash"] or answer_set["hash"] != gw["answerSetHash"]:
        raise WebError("GRADING_INPUT_STALE", 409)
    knowledge = None
    source_records = []
    if gw["gradingMode"] == "rag":
        knowledge = store.get(db, gw["knowledgeSnapshotId"], "knowledge-snapshot")
        sources = _source_rows(store, db, exam["id"])
        if (
            not exam.get("retrievalReady")
            or exam.get("currentKnowledgeSnapshotId") != gw["knowledgeSnapshotId"]
            or knowledge["manifestHash"] != gw["knowledgeManifestHash"]
            or fingerprint(_manifest(exam["id"], sources, knowledge["manifest"]["config"])) != knowledge["manifestHash"]
        ):
            raise WebError("KNOWLEDGE_SNAPSHOT_STALE", 409)
        for source in knowledge["manifest"]["sources"]:
            material = store.get(db, source["materialId"], "exam-material")
            if digest(store.path(material["path"]).read_bytes()) != source["sha256"]:
                raise WebError("SOURCE_VERSION_UNAVAILABLE", 409)
            source_records.append((source, material))
    return sub, exam, rubric, document, answer_set, raw.decode("utf-8"), knowledge, source_records


def execute_grading_workflow(
    store,
    gw_id: str,
    *,
    knowledge_base_factory=None,
    grading_adapter_factory=None,
):
    def kb_factory():
        if knowledge_base_factory is not None:
            return knowledge_base_factory()
        from src.rag.config import get_config
        from src.rag.knowledge_base import KnowledgeBase

        return KnowledgeBase(config=get_config(chroma_path=store.root / "chroma"))

    def adapter_factory():
        if grading_adapter_factory is not None:
            return grading_adapter_factory()
        return GradingAdapter(Grader(StructuredLLM()))

    try:
        with store.transaction() as db:
            gw = store.get(db, gw_id, "grading-workflow")
            sub, exam, rubric, document, answer_set, markdown, knowledge, source_records = _check_pins_fresh(store, db, gw)

        use_rag = gw["gradingMode"] == "rag"
        kb = kb_factory() if use_rag else None
        retrieval_ids_map: dict[str, str] = {}
        evidence_by_qid: dict[str, list[dict]] = {}
        retrieval_fp_by_qid: dict[str, str | None] = {}

        if use_rag:
            policy = {
                "topK": TOP_K,
                "minSimilarity": MIN_SIMILARITY,
                "minimumContentTermOverlap": MIN_CONTENT_TERM_OVERLAP,
                "maxContextChars": MAX_CONTEXT_CHARS,
                "version": "lexical-support-v1",
            }
            for question in rubric["questions"]:
                qid = question["id"]
                mapping = next(item for item in answer_set["questions"] if item["questionId"] == qid)
                answer_parts = [markdown[s["start"] : s["end"]] for s in mapping["spans"]]
                query = None if mapping["noAnswer"] else "\n".join([question["prompt"], *answer_parts]).strip()
                if query and len(query) > MAX_QUERY_CHARS:
                    raise WebError("RETRIEVAL_QUERY_TOO_LARGE", 413)
                ret_id = uid()
                now = _now()
                query_hash = digest(query.encode("utf-8")) if query else None
                ret_fp = fingerprint(
                    {
                        "submissionId": sub["id"],
                        "submissionRevision": sub["revision"],
                        "answerSetRevisionId": answer_set["id"],
                        "answerSetHash": answer_set["hash"],
                        "documentSnapshotId": document["id"],
                        "documentContentHash": document["contentHash"],
                        "rubricRevisionId": rubric["id"],
                        "rubricRevisionHash": rubric["hash"],
                        "knowledgeSnapshotId": knowledge["id"],
                        "knowledgeManifestHash": knowledge["manifestHash"],
                        "questionId": qid,
                        "queryHash": query_hash,
                        "policy": policy,
                    }
                )
                if query is None:
                    ret_record = {
                        "id": ret_id,
                        "examId": exam["id"],
                        "submissionId": sub["id"],
                        "questionId": qid,
                        "revision": sub["revision"],
                        "answerSetRevisionId": answer_set["id"],
                        "answerSetHash": answer_set["hash"],
                        "documentSnapshotId": document["id"],
                        "documentContentHash": document["contentHash"],
                        "knowledgeSnapshotId": knowledge["id"],
                        "knowledgeManifestHash": knowledge["manifestHash"],
                        "rubricRevisionId": rubric["id"],
                        "rubricRevisionHash": rubric["hash"],
                        "inputFingerprint": ret_fp,
                        "status": "noAnswer",
                        "policy": policy,
                        "queryHash": None,
                        "evidenceIds": [],
                        "candidateCount": 0,
                        "rejectedCandidateCount": 0,
                        "contextCharacters": 0,
                        "isStale": False,
                        "job": {"type": "retrieval", "status": "complete", "errorCode": None},
                        "createdAt": now,
                        "updatedAt": now,
                    }
                    with store.transaction() as db:
                        store.save(db, "retrieval-run", ret_record)
                    evidence_by_qid[qid] = []
                else:
                    selected, candidate_count, rejected, _truncated = select_supported_chunks(
                        kb, knowledge, source_records, query
                    )
                    context = "\n\n".join(item["contextText"] for item in selected)
                    ev_ids = []
                    ev_inputs = []
                    with store.transaction() as db:
                        for item in selected:
                            chunk = item["chunk"]
                            ev_id = uid()
                            ev_record = {
                                "id": ev_id,
                                "examId": exam["id"],
                                "submissionId": sub["id"],
                                "retrievalId": ret_id,
                                "knowledgeSnapshotId": knowledge["id"],
                                "knowledgeManifestHash": knowledge["manifestHash"],
                                "sourceId": item["materialId"],
                                "sourceHash": item["sourceHash"],
                                "sourceName": item["material"]["filename"],
                                "chunkId": chunk["chunk_id"],
                                "score": item["score"],
                                "quoteHash": digest(chunk["text"].encode("utf-8")),
                                "locator": item["locator"],
                                "createdAt": now,
                                "_quote": chunk["text"],
                            }
                            store.save(db, "evidence", ev_record)
                            ev_ids.append(ev_id)
                            ev_inputs.append(
                                {
                                    "id": ev_id,
                                    "chunkId": chunk["chunk_id"],
                                    "sourceId": item["materialId"],
                                    "sourceHash": item["sourceHash"],
                                    "sourceName": item["material"]["filename"],
                                    "score": item["score"],
                                    "locator": item["locator"],
                                    "quote": chunk["text"],
                                    "doc_type": chunk["doc_type"],
                                }
                            )
                        ret_record = {
                            "id": ret_id,
                            "examId": exam["id"],
                            "submissionId": sub["id"],
                            "questionId": qid,
                            "revision": sub["revision"],
                            "answerSetRevisionId": answer_set["id"],
                            "answerSetHash": answer_set["hash"],
                            "documentSnapshotId": document["id"],
                            "documentContentHash": document["contentHash"],
                            "knowledgeSnapshotId": knowledge["id"],
                            "knowledgeManifestHash": knowledge["manifestHash"],
                            "rubricRevisionId": rubric["id"],
                            "rubricRevisionHash": rubric["hash"],
                            "inputFingerprint": ret_fp,
                            "status": "completed" if selected else "noEvidence",
                            "policy": policy,
                            "queryHash": query_hash,
                            "evidenceIds": ev_ids,
                            "candidateCount": candidate_count,
                            "rejectedCandidateCount": rejected,
                            "contextCharacters": len(context),
                            "contextHash": digest(context.encode("utf-8")) if context else None,
                            "isStale": False,
                            "job": {"type": "retrieval", "status": "complete", "errorCode": None},
                            "createdAt": now,
                            "updatedAt": now,
                        }
                        store.save(db, "retrieval-run", ret_record)
                    evidence_by_qid[qid] = ev_inputs
                retrieval_ids_map[qid] = ret_id
                retrieval_fp_by_qid[qid] = ret_fp

        # Recheck freshness right before creating & executing grading-run.
        with store.transaction() as db:
            gw = store.get(db, gw_id, "grading-workflow")
            sub, exam, rubric, document, answer_set, markdown, knowledge, _ = _check_pins_fresh(store, db, gw)
            adapter = adapter_factory()
            config = _config_snapshot(adapter)
            input_values = []
            no_answers = {}
            for question in rubric["questions"]:
                qid = question["id"]
                mapping = next(item for item in answer_set["questions"] if item["questionId"] == qid)
                spans = mapping.get("spans", [])
                answer = "\n".join(markdown[s["start"] : s["end"]] for s in spans)
                no_answer = bool(mapping.get("noAnswer"))
                val = QuestionGradingInput.from_official(
                    question=question,
                    answer=answer,
                    answer_spans=spans,
                    no_answer=no_answer,
                    rubric_revision=rubric,
                    answer_set_revision_id=answer_set["id"],
                    answer_set_hash=answer_set["hash"],
                    document_snapshot_id=document["id"],
                    document_content_hash=document["contentHash"],
                    knowledge_snapshot_id=knowledge["id"] if knowledge else None,
                    knowledge_manifest_hash=knowledge["manifestHash"] if knowledge else None,
                    retrieval_id=retrieval_ids_map.get(qid),
                    input_fingerprint=retrieval_fp_by_qid.get(qid),
                    grading_mode=gw["gradingMode"],
                    grading_mode_revision=gw["gradingModeRevision"],
                    evidence=evidence_by_qid.get(qid, []),
                )
                input_values.append(val)
                no_answers[qid] = no_answer

            run_fp = _grade_fingerprint(input_values, config)
            gr_id = uid()
            now = _now()
            gr = {
                "id": gr_id,
                "examId": exam["id"],
                "examRevision": exam["revision"],
                "gradingMode": gw["gradingMode"],
                "gradingModeRevision": gw["gradingModeRevision"],
                "submissionId": sub["id"],
                "revision": sub["revision"],
                "answerSetRevisionId": answer_set["id"],
                "answerSetHash": answer_set["hash"],
                "answerMapHash": None,
                "documentSnapshotId": document["id"],
                "documentContentHash": document["contentHash"],
                "rubricRevisionId": rubric["id"],
                "rubricRevisionHash": rubric["hash"],
                "knowledgeSnapshotId": knowledge["id"] if knowledge else None,
                "knowledgeManifestHash": knowledge["manifestHash"] if knowledge else None,
                "retrievalIds": retrieval_ids_map,
                "inputFingerprint": run_fp,
                "gradingConfig": config,
                "promptHash": _prompt_hash(gw["gradingMode"]),
                "status": "running",
                "questions": [
                    {
                        "questionId": item.question_id,
                        "retrievalId": retrieval_ids_map.get(item.question_id),
                        "status": "pending",
                        "attempts": [],
                        "result": None,
                        "errorCode": None,
                    }
                    for item in input_values
                ],
                "isStale": False,
                "job": {"type": "grading", "status": "running", "errorCode": None},
                "createdAt": now,
                "updatedAt": now,
                "_inputs": {item.question_id: item.snapshot() for item in input_values},
                "_noAnswers": no_answers,
            }
            store.save(db, "grading-run", gr)
            gw["retrievalIds"] = list(retrieval_ids_map.values())
            gw["gradingRunId"] = gr_id
            gw["updatedAt"] = now
            store.save(db, "grading-workflow", gw)

        # Execute question grading outside any DB transaction.
        unknown_hit = False
        failed_hit = False
        error_code = None
        for q_input in input_values:
            qid = q_input.question_id
            with store.transaction() as db:
                cur = store.get(db, gr_id, "grading-run")
                q_row = next(item for item in cur["questions"] if item["questionId"] == qid)
                q_row.update(
                    status="running",
                    errorCode=None,
                    attempts=[
                        *q_row["attempts"],
                        {"number": len(q_row["attempts"]) + 1, "status": "dispatching", "startedAt": _now(), "finishedAt": None, "errorCode": None},
                    ],
                )
                cur.update(activeQuestionId=qid, updatedAt=_now())
                store.save(db, "grading-run", cur)

            if no_answers.get(qid):
                res = _no_answer_result(q_input)
                q_status, q_err, raw_resp = "noAnswer", None, None
            elif not q_input.answer.strip():
                res = {"totalScore": None, "maxScore": str(q_input.max_score), "criteria": [], "feedback": "", "issues": ["EMPTY_ANSWER_NOT_CONFIRMED"]}
                q_status, q_err, raw_resp = "needs_review", "EMPTY_ANSWER_NOT_CONFIRMED", None
            elif q_input.grading_mode == "rag" and not q_input.evidence:
                res = {"totalScore": None, "maxScore": str(q_input.max_score), "criteria": [], "feedback": "", "issues": ["NO_EVIDENCE"]}
                q_status, q_err, raw_resp = "needs_review", "NO_EVIDENCE", None
            else:
                try:
                    outcome = adapter.grade(q_input, retry_unknown=False)
                    res, q_status = build_grading_result(q_input, outcome)
                    q_err, raw_resp = None, outcome.execution.raw_response
                except UnknownOutcomeError:
                    res, q_status, q_err, raw_resp = None, "unknown_outcome", "GRADING_PROVIDER_UNKNOWN_OUTCOME", None
                    unknown_hit = True
                    error_code = q_err
                except Exception:
                    res, q_status, q_err, raw_resp = None, "error", "GRADING_FAILED", None
                    failed_hit = True
                    error_code = q_err

            with store.transaction() as db:
                cur = store.get(db, gr_id, "grading-run")
                q_row = next(item for item in cur["questions"] if item["questionId"] == qid)
                q_row.update(status=q_status, result=res, errorCode=q_err)
                q_row["attempts"][-1].update(status=q_status, finishedAt=_now(), errorCode=q_err)
                if raw_resp is not None:
                    q_row["_rawResponse"] = raw_resp
                cur.update(activeQuestionId=None, updatedAt=_now())
                store.save(db, "grading-run", cur)

            if unknown_hit or failed_hit:
                break

        with store.transaction() as db:
            cur = store.get(db, gr_id, "grading-run")
            if unknown_hit:
                final_run_status = "unknown_outcome"
                gw_status = "approved_grading_unknown"
            elif failed_hit:
                final_run_status = "partial" if any(q["status"] in ("complete", "needs_review", "noAnswer") for q in cur["questions"]) else "failed"
                gw_status = "approved_grading_failed"
            else:
                final_run_status = "complete"
                gw_status = "complete"
            stale_now = bool(cur.get("isStale") or _shared_is_stale(store, db, cur))
            cur["status"] = final_run_status
            cur["job"].update(status=final_run_status, errorCode=error_code)
            cur["isStale"] = stale_now
            cur["updatedAt"] = _now()
            store.save(db, "grading-run", cur)

            gw = store.get(db, gw_id, "grading-workflow")
            if gw.get("status") != "cancelled":
                if stale_now and final_run_status == "complete":
                    gw.update(status="stale", errorCode="GRADING_INPUT_STALE", updatedAt=_now())
                else:
                    gw.update(status=gw_status, errorCode=error_code, updatedAt=_now())
                store.save(db, "grading-workflow", gw)
    except WebError as exc:
        terminal = "stale" if exc.code in ("GRADING_INPUT_STALE", "KNOWLEDGE_SNAPSHOT_STALE") else "approved_grading_failed"
        with store.transaction() as db:
            try:
                gw = store.get(db, gw_id, "grading-workflow")
            except WebError:
                return
            gw.update(status=terminal, errorCode=exc.code, updatedAt=_now())
            store.save(db, "grading-workflow", gw)
    except Exception:
        with store.transaction() as db:
            try:
                gw = store.get(db, gw_id, "grading-workflow")
            except WebError:
                return
            gw.update(status="approved_grading_failed", errorCode="GRADING_FAILED", updatedAt=_now())
            store.save(db, "grading-workflow", gw)


def dispatch_next_grading_workflow(store, jobs, *, knowledge_base_factory=None, grading_adapter_factory=None) -> bool:
    """Claim one queued grading-workflow and submit it onto the shared single-worker executor."""
    with store.transaction() as db:
        if hasattr(jobs, "busy"):
            try:
                jobs.busy(db)
            except WebError:
                return False
        queued = [
            item for item in store.list(db, "grading-workflow")
            if item.get("status") == "queued"
        ]
        if not queued:
            return False
        target = None
        for candidate in reversed(queued):
            try:
                _check_pins_fresh(store, db, candidate)
            except WebError as exc:
                candidate["status"] = "stale" if exc.code in ("GRADING_INPUT_STALE", "KNOWLEDGE_SNAPSHOT_STALE", "SOURCE_VERSION_UNAVAILABLE") else "approved_grading_failed"
                candidate["errorCode"] = exc.code
                candidate["updatedAt"] = _now()
                store.save(db, "grading-workflow", candidate)
                continue
            target = candidate
            break
        if target is None:
            return False
        target["status"] = "running"
        target["updatedAt"] = _now()
        store.save(db, "grading-workflow", target)
        gw_id = target["id"]
    if jobs.executor is None:
        return False
    jobs.executor.submit(
        execute_grading_workflow,
        store,
        gw_id,
        knowledge_base_factory=knowledge_base_factory,
        grading_adapter_factory=grading_adapter_factory,
    )
    return True


def workflow_grading_router(store):
    router = APIRouter()

    @router.get("/api/v1/grading-workflows/{workflow_id}")
    def get_grading_workflow(workflow_id: str):
        with store.transaction() as db:
            return store.get(db, workflow_id, "grading-workflow")

    @router.get("/api/v1/submissions/{submission_id}/grading-workflows")
    def list_grading_workflows(submission_id: str):
        with store.transaction() as db:
            store.get(db, submission_id, "submission")
            rows = [
                item for item in store.list(db, "grading-workflow")
                if item.get("submissionId") == submission_id
            ]
        return {"data": rows, "latest": rows[0] if rows else None}

    @router.post("/api/v1/grading-workflows/{workflow_id}/retry")
    def retry_grading_workflow(
        workflow_id: str,
        idempotency_key: str = Header("", alias="Idempotency-Key"),
    ):
        scope = f"grading-wf-retry:{workflow_id}"
        signature = fingerprint({"workflowId": workflow_id})
        with store.transaction() as db:
            prior = store.replay(db, scope, idempotency_key, signature)
            if prior:
                return store.get(db, prior, "grading-workflow")
            gw = store.get(db, workflow_id, "grading-workflow")
            if gw["status"] not in ("approved_grading_failed", "approved_grading_unknown"):
                raise WebError("WORKFLOW_STATE_CONFLICT", 409)
            gw.update(status="queued", errorCode=None, updatedAt=_now())
            store.save(db, "grading-workflow", gw)
            store.claim(db, scope, idempotency_key, signature, workflow_id)
            return gw

    return router
