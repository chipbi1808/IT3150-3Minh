"""Immutable teacher review revisions and explicitly committed final scores."""

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, Header, Query

from .dto import GradeFinalizeInput, GradeReviewInput
from .exams import read_exam
from .grading_freshness import is_stale, require_reviewable, result_fingerprint
from .grading_runs import _config_snapshot, _prompt_hash
from .store import WebError, fingerprint, uid


def _now():
    return datetime.now(timezone.utc).isoformat()


def _decimal(text):
    try:
        value = Decimal(text)
    except (InvalidOperation, TypeError):
        raise WebError("INVALID_REVIEW_SCORE", 422) from None
    digits = max(0, -value.normalize().as_tuple().exponent)
    if not value.is_finite() or value < 0 or digits > 4:
        raise WebError("INVALID_REVIEW_SCORE", 422)
    return value


def _text(value):
    return format(value.normalize(), "f")


def _public(value):
    return {key: item for key, item in value.items() if not key.startswith("_")}


def _current_reviews(store, db, submission_id, run_id):
    values = [
        item
        for item in store.list(db, "grade-review")
        if item["submissionId"] == submission_id and item["gradingRunId"] == run_id
    ]
    return sorted(values, key=lambda item: item["revisionNumber"], reverse=True)


def _run_config(adapter):
    return _config_snapshot(adapter)


def grade_reviews_router(store, *, grading_adapter_factory=None, knowledge_base_factory=None):
    router = APIRouter()

    def adapter_factory():
        if grading_adapter_factory is not None:
            return grading_adapter_factory()
        from src.grading.adapter import GradingAdapter
        from src.grading.grader import Grader
        from src.grading.llm import StructuredLLM

        return GradingAdapter(Grader(StructuredLLM()))

    def kb_factory():
        if knowledge_base_factory is not None:
            return knowledge_base_factory()
        from src.rag.config import get_config
        from src.rag.knowledge_base import KnowledgeBase

        return KnowledgeBase(config=get_config(chroma_path=store.root / "chroma"))

    def run_context(db, run_id):
        run = store.get(db, run_id, "grading-run")
        mode = run.get("gradingMode", "rag")
        return {
            "current_prompt_hash": _prompt_hash(mode),
            "knowledge_base": kb_factory() if mode == "rag" else None,
        }

    def stale(run, *, result_hash=None):
        adapter = adapter_factory()
        current_config = _run_config(adapter) if adapter is not None else None
        with store.transaction() as db:
            changed = is_stale(
                store,
                db,
                run,
                current_grading_config=current_config,
                **run_context(db, run["id"]),
            )
        return bool(changed or (result_hash is not None and result_hash != result_fingerprint(run)))

    def validate_review_body(body, sub, run, rubric):
        if body.runOutputFingerprint != result_fingerprint(run):
            raise WebError("GRADING_RESULT_STALE", 409)
        question_inputs = {item.questionId: item for item in body.questions}
        question_runs = {item["questionId"]: item for item in run["questions"]}
        if set(question_inputs) != {item["id"] for item in rubric["questions"]} or set(question_runs) != set(question_inputs):
            raise WebError("GRADE_REVIEW_QUESTION_SET_INVALID", 422)

        issues_by_key = {}
        for question_run in run["questions"]:
            result = question_run.get("result") or {}
            for index, message in enumerate(result.get("issues", [])):
                issues_by_key[(question_run["questionId"], index)] = message
        supplied_issues = {(item.questionId, item.issueIndex): item for item in body.issues}
        if set(supplied_issues) - set(issues_by_key):
            raise WebError("GRADE_REVIEW_ISSUE_NOT_FOUND", 422)

        normalized_issues = []
        for key, message in issues_by_key.items():
            value = supplied_issues.get(key)
            resolved = bool(value and value.resolved)
            rationale = value.rationale.strip() if value else ""
            if resolved and not rationale:
                raise WebError("GRADE_REVIEW_RESOLUTION_REQUIRED", 422)
            normalized_issues.append(
                {
                    "questionId": key[0],
                    "issueIndex": key[1],
                    "issue": message,
                    "resolved": resolved,
                    "rationale": rationale,
                }
            )

        normalized_questions = []
        total_final = Decimal(0)
        total_ai = Decimal(0)
        final_complete = True
        ai_complete = True
        for rubric_question in rubric["questions"]:
            question_id = rubric_question["id"]
            question_input = question_inputs[question_id]
            question_run = question_runs[question_id]
            requested = {item.criterionId: item for item in question_input.criteria}
            official = {item["id"]: item for item in rubric_question["criteria"]}
            if set(requested) != set(official):
                raise WebError("GRADE_REVIEW_CRITERION_SET_INVALID", 422)
            result = question_run.get("result") or {}
            ai_rows = {item["criterionId"]: item for item in result.get("criteria", [])}
            if not set(ai_rows).issubset(official):
                raise WebError("GRADING_RESULT_CRITERIA_INVALID", 409)

            normalized_criteria = []
            question_final = Decimal(0)
            question_ai = Decimal(0)
            question_final_complete = True
            question_ai_complete = True
            for criterion in rubric_question["criteria"]:
                criterion_id = criterion["id"]
                maximum = Decimal(criterion["maxScore"])
                ai_value = ai_rows.get(criterion_id)
                # Keep the original proposal in the run. Invalid model scores
                # need a reasoned human replacement, rather than blocking repair.
                ai_score = None
                if ai_value is not None:
                    try:
                        candidate = _decimal(ai_value["score"])
                        if candidate <= maximum:
                            ai_score = candidate
                    except WebError:
                        pass
                request_value = requested[criterion_id]
                final_score = ai_score
                rationale = request_value.rationale.strip()
                origin = "ai"
                if request_value.score is not None:
                    proposed = _decimal(request_value.score)
                    if proposed > maximum:
                        raise WebError("INVALID_REVIEW_SCORE", 422)
                    if ai_score is None:
                        if not rationale:
                            raise WebError("MANUAL_GRADE_PROVENANCE_REQUIRED", 422)
                        origin = "manual"
                    elif proposed != ai_score:
                        if not rationale:
                            raise WebError("GRADE_OVERRIDE_REASON_REQUIRED", 422)
                        origin = "override"
                    else:
                        origin = "confirmed"
                    final_score = proposed
                if final_score is None:
                    question_final_complete = False
                else:
                    question_final += final_score
                if ai_score is None:
                    question_ai_complete = False
                else:
                    question_ai += ai_score
                normalized_criteria.append(
                    {
                        "criterionId": criterion_id,
                        "maxScore": _text(maximum),
                        "aiScore": _text(ai_score) if ai_score is not None else None,
                        "finalScore": _text(final_score) if final_score is not None else None,
                        "origin": origin if final_score is not None else "missing",
                        "rationale": rationale,
                        "comment": (ai_value or {}).get("comment", ""),
                        "evidenceIds": (ai_value or {}).get("evidenceIds", []),
                        "answerQuotes": (ai_value or {}).get("answerQuotes", []),
                    }
                )
            if question_final_complete:
                if question_final > Decimal(rubric_question["maxScore"]):
                    raise WebError("GRADE_REVIEW_TOTAL_INVALID", 422)
            else:
                final_complete = False
            if question_ai_complete:
                total_ai += question_ai
            else:
                ai_complete = False
            if question_final_complete:
                total_final += question_final
            normalized_questions.append(
                {
                    "questionId": question_id,
                    "questionNumber": rubric_question["number"],
                    "maxScore": rubric_question["maxScore"],
                    "aiScore": _text(question_ai) if question_ai_complete else None,
                    "finalScore": _text(question_final) if question_final_complete else None,
                    "criteria": normalized_criteria,
                }
            )

        unresolved = any(not item["resolved"] for item in normalized_issues)
        review_status = "ready" if final_complete and not unresolved else "draft"
        return {
            "questions": normalized_questions,
            "issues": normalized_issues,
            "status": review_status,
            "aiScore": _text(total_ai) if ai_complete else None,
            "finalScore": _text(total_final) if final_complete else None,
            "maxScore": rubric["maxScore"],
            "hasUnresolvedIssues": unresolved,
        }

    @router.get("/api/v1/submissions/{submission_id}/grading-runs/{run_id}/reviews")
    def history(submission_id: str, run_id: str, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100, alias="pageSize")):
        with store.transaction() as db:
            sub = store.get(db, submission_id, "submission")
            run = store.get(db, run_id, "grading-run")
            if run["submissionId"] != submission_id or run["examId"] != sub["examId"]:
                raise WebError("NOT_FOUND", 404)
            rows = _current_reviews(store, db, submission_id, run_id)
        start = (page - 1) * page_size
        data = []
        for item in rows[start : start + page_size]:
            value = _public(item)
            value["isStale"] = stale(run, result_hash=item["runOutputFingerprint"])
            data.append(value)
        return {"data": data, "pagination": {"page": page, "pageSize": page_size, "totalItems": len(rows)}}

    @router.put("/api/v1/submissions/{submission_id}/grading-runs/{run_id}/reviews", status_code=201)
    def save_review(submission_id: str, run_id: str, body: GradeReviewInput, idempotency_key: str = Header("", alias="Idempotency-Key")):
        adapter = adapter_factory()
        if adapter is None:
            raise WebError("GRADING_ADAPTER_UNAVAILABLE", 503)
        config = _run_config(adapter)
        signature = fingerprint({"submissionId": submission_id, "runId": run_id, **body.model_dump(mode="json")})
        scope = f"grade-review:{run_id}"
        with store.transaction() as db:
            previous = store.replay(db, scope, idempotency_key, signature)
            if previous:
                return {"reviewId": previous, "revisionNumber": store.get(db, previous, "grade-review")["revisionNumber"]}
            store.get(db, submission_id, "submission")
            sub, run = require_reviewable(
                store, db, submission_id, run_id, body.submissionRevision,
                current_grading_config=config, **run_context(db, run_id),
            )
            exam = read_exam(store, db, sub["examId"])
            rubric = store.get(db, exam["rubricRevision"], "rubric-revision")
            normalized = validate_review_body(body, sub, run, rubric)
            current = _current_reviews(store, db, submission_id, run_id)
            current_revision = current[0]["revisionNumber"] if current else 0
            if body.reviewRevision != current_revision:
                raise WebError("GRADE_REVIEW_REVISION_STALE", 409)
            now = _now()
            identity = uid()
            review = {
                "id": identity,
                "submissionId": submission_id,
                "examId": sub["examId"],
                "gradingRunId": run_id,
                "revisionNumber": current_revision + 1,
                "submissionRevision": body.submissionRevision,
                "runInputFingerprint": run["inputFingerprint"],
                "runOutputFingerprint": body.runOutputFingerprint,
                "rubricRevisionId": run["rubricRevisionId"],
                "rubricRevisionHash": run["rubricRevisionHash"],
                **normalized,
                "actor": "local-reviewer",
                "createdAt": now,
                "updatedAt": now,
            }
            store.save(db, "grade-review", review)
            store.claim(db, scope, idempotency_key, signature, identity)
        return {"reviewId": identity, "revisionNumber": review["revisionNumber"]}

    @router.post("/api/v1/submissions/{submission_id}/grading-runs/{run_id}/finalizations", status_code=201)
    def finalize(submission_id: str, run_id: str, body: GradeFinalizeInput, idempotency_key: str = Header("", alias="Idempotency-Key")):
        adapter = adapter_factory()
        if adapter is None:
            raise WebError("GRADING_ADAPTER_UNAVAILABLE", 503)
        config = _run_config(adapter)
        signature = fingerprint({"submissionId": submission_id, "runId": run_id, **body.model_dump(mode="json")})
        scope = f"grade-finalization:{run_id}"
        with store.transaction() as db:
            previous = store.replay(db, scope, idempotency_key, signature)
            if previous:
                return {"finalizationId": previous}
            sub, run = require_reviewable(
                store, db, submission_id, run_id, body.submissionRevision,
                current_grading_config=config, **run_context(db, run_id),
            )
            if body.runOutputFingerprint != result_fingerprint(run):
                raise WebError("GRADING_RESULT_STALE", 409)
            review = store.get(db, body.reviewId, "grade-review")
            if (
                review.get("runOutputFingerprint") != result_fingerprint(run)
                or review.get("runInputFingerprint") != run["inputFingerprint"]
            ):
                raise WebError("GRADING_RESULT_STALE", 409)
            if (
                review["submissionId"] != submission_id
                or review["gradingRunId"] != run_id
                or review["revisionNumber"] != body.reviewRevision
                or review["status"] != "ready"
                or review["hasUnresolvedIssues"]
            ):
                raise WebError("GRADE_REVIEW_NOT_FINALIZABLE", 409)
            current_review = _current_reviews(store, db, submission_id, run_id)
            if not current_review or current_review[0]["id"] != review["id"]:
                raise WebError("GRADE_REVIEW_REVISION_STALE", 409)
            prior_finalizations = [
                item for item in store.list(db, "grade-finalization")
                if item["submissionId"] == submission_id
                and item["gradingRunId"] == run_id
                and item["reviewId"] == review["id"]
                and item["runInputFingerprint"] == run["inputFingerprint"]
                and item["runOutputFingerprint"] == body.runOutputFingerprint
            ]
            if prior_finalizations:
                previous_id = prior_finalizations[0]["id"]
                store.claim(db, scope, idempotency_key, signature, previous_id)
                return {"finalizationId": previous_id}

            identity = uid()
            now = _now()
            finalization = {
                "id": identity,
                "submissionId": submission_id,
                "examId": sub["examId"],
                "gradingRunId": run_id,
                "runInputFingerprint": run["inputFingerprint"],
                "runOutputFingerprint": body.runOutputFingerprint,
                "reviewId": review["id"],
                "reviewRevision": review["revisionNumber"],
                "rubricRevisionId": run["rubricRevisionId"],
                "rubricRevisionHash": run["rubricRevisionHash"],
                "answerSetRevisionId": run.get("answerSetRevisionId"),
                "documentSnapshotId": run["documentSnapshotId"],
                "documentContentHash": run["documentContentHash"],
                "gradingMode": run.get("gradingMode", "rag"),
                "gradingModeRevision": run.get("gradingModeRevision", 0),
                "knowledgeSnapshotId": run["knowledgeSnapshotId"],
                "knowledgeManifestHash": run["knowledgeManifestHash"],
                "aiScore": review["aiScore"],
                "finalScore": review["finalScore"],
                "maxScore": review["maxScore"],
                "questions": review["questions"],
                "actor": "local-reviewer",
                "createdAt": now,
            }
            finalization["hash"] = fingerprint(finalization)
            store.save(db, "grade-finalization", finalization)
            grade_revision = sub.get("gradeRevision", 0) + 1
            sub.update(
                gradeRevision=grade_revision,
                currentFinalizationId=identity,
                aiScore=review["aiScore"],
                finalScore=review["finalScore"],
            )
            store.save(db, "submission", sub)
            store.claim(db, scope, idempotency_key, signature, identity)
        return {"finalizationId": identity}

    @router.get("/api/v1/submissions/{submission_id}/grade-finalizations")
    def finalization_history(submission_id: str, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100, alias="pageSize")):
        with store.transaction() as db:
            sub = store.get(db, submission_id, "submission")
            rows = sorted(
                (item for item in store.list(db, "grade-finalization") if item["submissionId"] == submission_id),
                key=lambda item: item["createdAt"], reverse=True,
            )
        start = (page - 1) * page_size
        data = []
        for item in rows[start : start + page_size]:
            value = _public(item)
            try:
                with store.transaction() as db:
                    run = store.get(db, item["gradingRunId"], "grading-run")
                value["isStale"] = stale(run, result_hash=item["runOutputFingerprint"])
            except WebError:
                value["isStale"] = True
            value["isCurrent"] = sub.get("currentFinalizationId") == item["id"] and not value["isStale"]
            data.append(value)
        return {"data": data, "pagination": {"page": page, "pageSize": page_size, "totalItems": len(rows)}}

    return router
