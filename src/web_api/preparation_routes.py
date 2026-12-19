"""Routes and background orchestration for exam preparation sources & runs (U18, U21, U22)."""

from datetime import datetime, timezone
from decimal import Decimal
import json
import os
from typing import Literal

from fastapi import APIRouter, File, Form, Header, UploadFile
from pydantic import BaseModel, ConfigDict, Field

from src.grading.llm import (
    CacheMissError,
    CallBudgetExceeded,
    ContextLimitExceeded,
    LLMOutputError,
    StructuredLLM,
    UnknownOutcomeError,
)
from .dto import Input
from .exam_preparation import analyze_preparation_sources
from .exam_source_extraction import extract_exam_source
from .exams import read_exam, rubric_issues, validate_rubric
from .reference_context import build_question_references, load_reference_snapshot, verify_source_bytes
from .rubric_generation import _config, _prompt_spec
from .store import WebError, fingerprint, uid


def _now():
    return datetime.now(timezone.utc).isoformat()


class EditedQuestionInput(Input):
    id: str = Field(pattern=r"^[A-Za-z0-9._-]{1,80}$")
    number: int = Field(ge=1)
    prompt: str = Field(min_length=1, max_length=4000)
    maxScore: float | None = Field(default=None, gt=0, le=1000)
    answer: str = Field(default="", max_length=4000)


class PreparationRunInput(Input):
    sourceIds: list[str] = Field(default_factory=list, max_length=20)
    examText: str = Field(default="", max_length=200000)
    answerText: str = Field(default="", max_length=200000)
    questions: list[EditedQuestionInput] | None = None
    autoGenerateRubric: bool = True
    useReferences: bool = False


def reconcile_preparation_runs_on_startup(store, db):
    now = _now()
    for item in store.list(db, "preparation-run"):
        if item.get("status") == "running":
            item.update(status="unknown_outcome", errorCode="PROCESS_INTERRUPTED", updatedAt=now)
            store.save(db, "preparation-run", item)


def preparation_router(store, jobs, *, llm_factory=None, knowledge_base_factory=None):
    router = APIRouter()

    def provider():
        return llm_factory() if llm_factory else StructuredLLM()

    def kb_factory():
        if knowledge_base_factory is not None:
            return knowledge_base_factory()
        from src.rag.config import get_config
        from src.rag.knowledge_base import KnowledgeBase

        return KnowledgeBase(config=get_config(chroma_path=store.root / "chroma"))

    def _run_rubric_generation_sync(exam_id: str, prep_run_id: str, questions_for_rubric: list[dict], use_references: bool):
        llm = provider()
        output_cls, sys_prompt, prompt_tpl = _prompt_spec(use_references)
        with store.transaction() as db:
            exam = read_exam(store, db, exam_id)
            check = {"questions": [{**q, "criteria": [{"id": "check", "description": "check", "maxScore": q["maxScore"]}]} for q in questions_for_rubric]}
            validate_rubric(json.dumps(check).encode("utf-8"), exam["maxScore"])
            if use_references:
                snapshot, sources = load_reference_snapshot(store, db, exam)
                references_meta = {
                    "requested": True,
                    "snapshotId": snapshot["id"],
                    "manifestHash": snapshot["manifestHash"],
                    "referencesHash": None,
                    "sourceCount": len(sources),
                }
                stage = "retrieving"
            else:
                references_meta = {
                    "requested": False,
                    "snapshotId": None,
                    "manifestHash": None,
                    "referencesHash": None,
                    "sourceCount": 0,
                }
                stage = "generating"
            gen_id = uid()
            gen_run = {
                "id": gen_id,
                "examId": exam_id,
                "questions": questions_for_rubric,
                "maxScore": exam["maxScore"],
                "baseRubricRevisionId": exam.get("rubricRevision"),
                "attemptNumber": 1,
                "model": llm.model_name,
                "promptHash": fingerprint({"system": sys_prompt, "prompt": prompt_tpl.template}),
                "schemaHash": fingerprint(output_cls.model_json_schema()),
                "config": _config(llm),
                "status": "running",
                "stage": stage,
                "result": None,
                "validationIssues": [],
                "references": references_meta,
                "referenceEvidence": {},
                "criterionEvidence": {},
                "referenceNotes": [],
                "_dispatched": True,
                "job": {"type": "rubric-generation", "status": "running", "errorCode": None},
                "createdAt": _now(),
                "updatedAt": _now(),
            }
            store.save(db, "rubric-generation-run", gen_run)
            prep = store.get(db, prep_run_id, "preparation-run")
            prep["rubricGenerationRunId"] = gen_id
            prep["updatedAt"] = _now()
            store.save(db, "preparation-run", prep)

        ref_bundle = None
        ref_notes = []
        criterion_evidence = {}
        ref_evidence_public = {}
        try:
            if use_references:
                with store.transaction() as db:
                    exam = read_exam(store, db, exam_id)
                    snapshot, source_records = load_reference_snapshot(store, db, exam)
                verify_source_bytes(store, source_records)
                kb = kb_factory()
                ref_bundle = build_question_references(kb, snapshot, source_records, questions_for_rubric)
                ref_notes = list(ref_bundle["notes"])
                ref_evidence_public = {
                    qid: [{k: v for k, v in entry.items() if k != "text"} for entry in entries]
                    for qid, entries in ref_bundle["byQuestion"].items()
                }
            prompt_args = {"questions": json.dumps(questions_for_rubric, ensure_ascii=False)}
            if use_references and ref_bundle is not None:
                prompt_args["references"] = ref_bundle["promptText"]
            draft = llm.predict(output_cls, prompt_tpl, system=sys_prompt, refresh=False, retry_unknown=False, **prompt_args)
            raw = draft.model_dump(mode="json")
            expected = {q["id"]: q for q in questions_for_rubric}
            got = {q["id"]: q for q in raw["questions"]}
            if set(expected) != set(got):
                raise WebError("GENERATED_QUESTIONS_CHANGED", 422)
            merged = [
                {
                    "id": q["id"],
                    "number": q["number"],
                    "prompt": q["prompt"].strip(),
                    "answer": (q["answer"] if q["answer"].strip() else got[q["id"]]["answer"]).strip(),
                    "maxScore": float(Decimal(str(q["maxScore"]))),
                    "criteria": [
                        {"id": c["id"], "description": c["description"].strip(), "maxScore": float(Decimal(str(c["maxScore"])))}
                        for c in got[q["id"]]["criteria"]
                    ],
                }
                for q in questions_for_rubric
            ]
            validation_issues = rubric_issues(merged, exam["maxScore"])
            result = {"questions": merged}
            status, stage_out, code = "complete", "complete", None
        except UnknownOutcomeError:
            result, validation_issues, status, stage_out, code = None, [], "unknown_outcome", "unknown_outcome", "RUBRIC_PROVIDER_UNKNOWN_OUTCOME"
        except (ContextLimitExceeded, CallBudgetExceeded, LLMOutputError, CacheMissError, WebError) as exc:
            result, validation_issues, status, stage_out = None, [], "failed", "failed"
            code = exc.code if isinstance(exc, WebError) else exc.__class__.__name__.upper()

        with store.transaction() as db:
            current = store.get(db, gen_id, "rubric-generation-run")
            current.update(
                status=status,
                stage=stage_out,
                result=result,
                validationIssues=validation_issues,
                referenceEvidence=ref_evidence_public,
                criterionEvidence=criterion_evidence,
                referenceNotes=ref_notes,
                updatedAt=_now(),
            )
            current["job"].update(status=status, errorCode=code)
            store.save(db, "rubric-generation-run", current)
        return gen_id, status, code

    def execute_preparation(run_id: str):
        try:
            with store.transaction() as db:
                prep = store.get(db, run_id, "preparation-run")
                exam = read_exam(store, db, prep["examId"])
                if prep.get("_editedQuestions") is not None:
                    questions = [
                        {
                            "id": q["id"],
                            "number": q["number"],
                            "prompt": q["prompt"],
                            "maxScore": q["maxScore"],
                            "answer": q.get("answer", ""),
                            "answerSource": "teacher_source" if q.get("answer") else "",
                            "missingFields": ["maxScore"] if q.get("maxScore") is None else [],
                            "provenance": None,
                        }
                        for q in prep["_editedQuestions"]
                    ]
                    issues = []
                    if any(q["maxScore"] is None for q in questions):
                        issues.append({"code": "MISSING_SCORE", "questionNumber": None, "detail": "Còn câu chưa có điểm."})
                    elif sum(Decimal(str(q["maxScore"])) for q in questions) != Decimal(str(exam["maxScore"])):
                        issues.append({"code": "SCORE_SUM_MISMATCH", "questionNumber": None, "detail": "Tổng điểm các câu chưa khớp thang điểm kỳ thi."})
                else:
                    sources = []
                    for sid in prep.get("sourceIds", []):
                        src = store.get(db, sid, "preparation-source")
                        if src["examId"] != exam["id"]:
                            raise WebError("NOT_FOUND", 404)
                        sources.append(src)
                    if prep.get("examText", "").strip():
                        sources.append(
                            {
                                "id": "inline-exam",
                                "role": "exam",
                                "filename": "Văn bản đề đã dán",
                                "text": prep["examText"],
                                "segments": [],
                            }
                        )
                    if prep.get("answerText", "").strip():
                        sources.append(
                            {
                                "id": "inline-answer",
                                "role": "answer",
                                "filename": "Văn bản đáp án đã dán",
                                "text": prep["answerText"],
                                "segments": [],
                            }
                        )
                    analysis = analyze_preparation_sources(sources, exam_max_score=exam.get("maxScore", 10))
                    questions = analysis["questions"]
                    issues = analysis["issues"]

                prep["questions"] = questions
                prep["issues"] = issues
                if issues or not prep.get("autoGenerateRubric"):
                    prep["status"] = "needs_structure_review" if issues else "complete"
                    prep["updatedAt"] = _now()
                    store.save(db, "preparation-run", prep)
                    return

            questions_for_rubric = [
                {
                    "id": q["id"],
                    "number": q["number"],
                    "prompt": q["prompt"],
                    "maxScore": float(q["maxScore"]),
                    "answer": q.get("answer", ""),
                }
                for q in questions
            ]
            _gen_id, gen_status, gen_code = _run_rubric_generation_sync(
                exam["id"], run_id, questions_for_rubric, bool(prep.get("useReferences"))
            )
            with store.transaction() as db:
                current = store.get(db, run_id, "preparation-run")
                current["status"] = gen_status
                current["errorCode"] = gen_code
                current["updatedAt"] = _now()
                store.save(db, "preparation-run", current)
        except WebError as exc:
            with store.transaction() as db:
                prep = store.get(db, run_id, "preparation-run")
                prep.update(status="failed", errorCode=exc.code, updatedAt=_now())
                store.save(db, "preparation-run", prep)
        except Exception:
            with store.transaction() as db:
                prep = store.get(db, run_id, "preparation-run")
                prep.update(status="failed", errorCode="PREPARATION_FAILED", updatedAt=_now())
                store.save(db, "preparation-run", prep)

    @router.post("/api/v1/exams/{exam_id}/preparation-sources", status_code=201)
    def upload_source(
        exam_id: str,
        role: Literal["exam", "answer", "combined"] = Form("exam"),
        file: UploadFile = File(...),
        idempotency_key: str = Header("", alias="Idempotency-Key"),
    ):
        if os.environ.get("WORKFLOW_DOCUMENT_IMPORT_ENABLED", "1") != "1":
            raise WebError("FEATURE_DISABLED", 503)
        raw = file.file.read()
        extracted = extract_exam_source(file.filename or "", raw)
        scope = f"prep-source:{exam_id}"
        signature = fingerprint({"examId": exam_id, "role": role, "filename": extracted["filename"], "sha256": extracted["sha256"]})
        with store.transaction() as db:
            read_exam(store, db, exam_id)
            prior = store.replay(db, scope, idempotency_key, signature)
            if prior:
                return store.get(db, prior, "preparation-source")
            identity = uid()
            source_record = {
                "id": identity,
                "examId": exam_id,
                "role": role,
                "filename": extracted["filename"],
                "mediaType": extracted["mediaType"],
                "size": extracted["size"],
                "sha256": extracted["sha256"],
                "pageCount": extracted["pageCount"],
                "text": extracted["text"],
                "segments": extracted["segments"],
                "warnings": extracted["warnings"],
                "createdAt": _now(),
            }
            store.save(db, "preparation-source", source_record)
            store.claim(db, scope, idempotency_key, signature, identity)
            return source_record

    @router.get("/api/v1/exams/{exam_id}/preparation-sources")
    def list_sources(exam_id: str):
        with store.transaction() as db:
            read_exam(store, db, exam_id)
            rows = [
                item for item in store.list(db, "preparation-source")
                if item.get("examId") == exam_id
            ]
        return {"data": rows}

    @router.delete("/api/v1/exams/{exam_id}/preparation-sources/{source_id}")
    def delete_source(exam_id: str, source_id: str):
        with store.transaction() as db:
            read_exam(store, db, exam_id)
            src = store.get(db, source_id, "preparation-source")
            if src["examId"] != exam_id:
                raise WebError("NOT_FOUND", 404)
            store.delete(db, source_id, "preparation-source")
            for prep in store.list(db, "preparation-run"):
                if prep.get("examId") == exam_id and source_id in (prep.get("sourceIds") or []):
                    prep["stale"] = True
                    store.save(db, "preparation-run", prep)
        return {"deleted": True, "sourceId": source_id}

    @router.post("/api/v1/exams/{exam_id}/preparation-runs", status_code=202)
    def start_preparation(
        exam_id: str,
        body: PreparationRunInput,
        idempotency_key: str = Header("", alias="Idempotency-Key"),
    ):
        scope = f"prep-run:{exam_id}"
        signature = fingerprint({"examId": exam_id, **body.model_dump()})
        with store.transaction() as db:
            read_exam(store, db, exam_id)
            prior = store.replay(db, scope, idempotency_key, signature)
            if prior:
                return {"preparationRunId": prior, "pollUrl": f"/api/v1/exams/{exam_id}/preparation-runs/{prior}"}
            jobs.busy(db)
            if not body.sourceIds and not body.examText.strip() and not body.questions:
                raise WebError("PREPARATION_INPUT_EMPTY", 422)
            for sid in body.sourceIds:
                src = store.get(db, sid, "preparation-source")
                if src["examId"] != exam_id:
                    raise WebError("NOT_FOUND", 404)
            identity = uid()
            now = _now()
            prep = {
                "id": identity,
                "examId": exam_id,
                "sourceIds": body.sourceIds,
                "examText": body.examText,
                "answerText": body.answerText,
                "autoGenerateRubric": body.autoGenerateRubric,
                "useReferences": body.useReferences,
                "questions": [],
                "issues": [],
                "rubricGenerationRunId": None,
                "status": "running",
                "errorCode": None,
                "stale": False,
                "_editedQuestions": [q.model_dump() for q in body.questions] if body.questions else None,
                "createdAt": now,
                "updatedAt": now,
            }
            store.save(db, "preparation-run", prep)
            store.claim(db, scope, idempotency_key, signature, identity)
        if jobs.executor is None:
            raise WebError("PREPARATION_EXECUTOR_UNAVAILABLE", 503)
        jobs.executor.submit(execute_preparation, identity)
        return {"preparationRunId": identity, "pollUrl": f"/api/v1/exams/{exam_id}/preparation-runs/{identity}"}

    @router.get("/api/v1/exams/{exam_id}/preparation-runs/{run_id}")
    def get_preparation_run(exam_id: str, run_id: str):
        with store.transaction() as db:
            read_exam(store, db, exam_id)
            prep = store.get(db, run_id, "preparation-run")
            if prep["examId"] != exam_id:
                raise WebError("NOT_FOUND", 404)
            return {k: v for k, v in prep.items() if not k.startswith("_")}

    return router
