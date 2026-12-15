"""End-to-end grading: exam.md -> retrieve -> rubric -> grade -> validate -> grading.json + feedback.md."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from src.contracts.io import output_path, write_bytes_exclusive, write_json_exclusive
from src.grading.adapter import GradingAdapter, QuestionGradingInput
from src.grading.grader import Grader
from src.grading.llm import LLMError, StructuredLLM, UnknownOutcomeError
from src.grading.validator import STATUS_OK, STATUS_REVIEW
from src.pipeline.exam_parser import Exam, QuestionAnswer, parse_exam
from src.rubric.generator import RubricGenerator

log = logging.getLogger(__name__)

STATUS_ERROR = "error"


def grade_exam(
    exam_path: str | Path,
    collection: str | None = None,
    out_dir: str | Path = "outputs",
    kb=None,
    llm: StructuredLLM | None = None,
    top_k: int | None = None,
    refresh_rubric: bool = False,
) -> dict:
    """Grade one exam.md and write an immutable run under the resolved output root.

    `collection` defaults to the exam's `collection:` metadata line.
    A failing question is reported with status "error" and the rest still run;
    after an API failure (quota, network) no further real calls are attempted.
    """
    exam = parse_exam(exam_path)
    collection = collection or exam.meta.get("collection")
    if not collection:
        raise ValueError("no collection given and the exam has no 'collection:' metadata line")
    output_root = Path(out_dir).expanduser()
    output_root.mkdir(parents=True, exist_ok=True)
    output_root = output_root.resolve(strict=True)
    if kb is None:
        from src.rag.knowledge_base import KnowledgeBase

        kb = KnowledgeBase()
    llm = llm or StructuredLLM()
    rubrics = RubricGenerator(llm, kb=kb)
    grader = Grader(llm)

    questions: list[dict] = []
    api_failure: str | None = None
    for qa in exam.questions:
        if api_failure:
            questions.append(_error_entry(qa, f"skipped after API failure: {api_failure}"))
            continue
        try:
            questions.append(_grade_question(qa, collection, kb, rubrics, grader, top_k, refresh_rubric))
        except UnknownOutcomeError as exc:
            api_failure = f"{type(exc).__name__}: {exc}"
            questions.append(_error_entry(qa, api_failure))
        except LLMError as exc:
            questions.append(_error_entry(qa, f"{type(exc).__name__}: {exc}"))
        except (ValueError, LookupError):
            # Missing collection / embedding mismatch: same for every question, stop here.
            raise
        except Exception as exc:  # API / network error after retries
            log.exception("grading %s failed", qa.id)
            api_failure = f"{type(exc).__name__}: {exc}"
            questions.append(_error_entry(qa, api_failure))

    run_id = uuid4().hex
    run_relative = f"run-{run_id}"
    out = output_path(output_root, run_relative)
    out.mkdir(exist_ok=False)
    report = _report(exam, collection, llm, questions, run_id)
    write_json_exclusive(output_path(output_root, f"{run_relative}/grading.json"), report)
    write_bytes_exclusive(
        output_path(output_root, f"{run_relative}/feedback.md"),
        render_feedback(report).encode("utf-8"),
    )
    report["output_dir"] = str(out)
    return report


def _grade_question(qa: QuestionAnswer, collection, kb, rubrics: RubricGenerator, grader: Grader, top_k, refresh):
    hits = kb.retrieve(collection, qa.question, top_k=top_k)
    record = rubrics.get(collection, qa, hits, refresh=refresh)
    outcome = GradingAdapter(grader).grade(QuestionGradingInput.from_cli(qa, record.rubric, hits))
    grade = outcome.execution.grade
    if record.issues:
        grade = grade.model_copy(
            update={
                "status": STATUS_REVIEW,
                "issues": list(dict.fromkeys([*grade.issues, *record.issues])),
            }
        )
    rubric_snapshot = outcome.inputs.snapshot()
    return {
        "id": qa.id,
        "question": qa.question,
        "max_score": qa.max_score,
        "answer": qa.answer,
        "status": grade.status,
        "total_score": grade.total_score,
        "criteria": [
            {
                "id": c.id,
                "description": c.description,
                "points": c.points,
                "score": s.score,
                "comment": s.comment,
                "evidence": s.evidence,
                "answer_quotes": s.answer_quotes,
            }
            for s, c in zip(grade.criteria, record.rubric.criteria, strict=True)
        ],
        "feedback": grade.feedback,
        "issues": grade.issues,
        "rubric": {
            "source": record.source,
            "file": str(rubrics.cache_path(collection, qa)),
            "notes": record.rubric.notes,
            "issues": record.issues,
            "revision_snapshot": {
                "revision_id": rubric_snapshot["rubric_revision_id"],
                "revision_hash": rubric_snapshot["rubric_revision_hash"],
                "criteria": rubric_snapshot["criteria"],
                "notes": rubric_snapshot["rubric_notes"],
                "official_answer": rubric_snapshot["official_answer"],
            },
        },
        "retrieved": [
            {
                **{k: h.get(k) for k in ("rank", "score", "chunk_id", "file_name", "page", "section", "doc_type")},
                "text": h.get("text"),
            }
            for h in hits
        ],
        "input_fingerprint": outcome.inputs.fingerprint,
        "grading_input": rubric_snapshot,
        "raw_response": outcome.execution.raw_response,
        "grading_config": _grading_config_snapshot(grader.llm),
    }


def _error_entry(qa: QuestionAnswer, error: str) -> dict:
    return {
        "id": qa.id,
        "question": qa.question,
        "max_score": qa.max_score,
        "answer": qa.answer,
        "status": STATUS_ERROR,
        "total_score": None,
        "criteria": [],
        "feedback": "",
        "issues": [error],
    }


def _report(exam: Exam, collection: str, llm: StructuredLLM, questions: list[dict], run_id: str) -> dict:
    statuses = {q["status"] for q in questions}
    status = STATUS_ERROR if STATUS_ERROR in statuses else STATUS_REVIEW if STATUS_REVIEW in statuses else STATUS_OK
    graded = [q for q in questions if q["total_score"] is not None]
    return {
        "exam_id": exam.exam_id,
        "exam_file": str(exam.path),
        "student_id": exam.meta.get("student_id"),
        "student_name": exam.meta.get("student_name"),
        "meta": exam.meta,
        "collection": collection,
        "run_id": run_id,
        "model": llm.model_name,
        "graded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "status": status,
        "total_score": round(sum(q["total_score"] for q in graded), 4) if graded else None,
        "max_score": exam.max_score,
        "llm_usage": {"api_calls": llm.calls, "cache_hits": llm.cache_hits},
        "questions": questions,
    }


def render_feedback(report: dict) -> str:
    lines = [f"# Kết quả chấm: {report['exam_id']}", ""]
    if report.get("student_name") or report.get("student_id"):
        lines.append(f"- Sinh viên: {report.get('student_name') or ''} ({report.get('student_id') or '-'})")
    total = report["total_score"]
    lines.append(f"- Tổng điểm: **{_fmt(total)} / {_fmt(report['max_score'])}**")
    if report["status"] != STATUS_OK:
        lines.append("- Lưu ý: một số câu cần giảng viên xem lại, điểm có thể thay đổi.")
    lines.append("")

    for q in report["questions"]:
        title = q["id"].replace("cau_", "Câu ")
        lines += [f"## {title}: {_fmt(q['total_score'])} / {_fmt(q['max_score'])}", ""]
        if q["status"] == STATUS_ERROR:
            lines += ["Chưa chấm được câu này, giảng viên sẽ chấm lại.", ""]
            continue
        if q["status"] == STATUS_REVIEW:
            lines += ["_Điểm câu này đang chờ giảng viên xem lại._", ""]
        lines += ["| Tiêu chí | Điểm | Nhận xét |", "|---|---|---|"]
        for c in q["criteria"]:
            lines.append(f"| {_cell(c['description'])} | {_fmt(c['score'])} / {_fmt(c['points'])} | {_cell(c['comment'])} |")
        lines.append("")
        if q["feedback"]:
            lines += [q["feedback"], ""]
        refs = _references(q)
        if refs:
            lines += ["Tài liệu tham khảo:", *[f"- {r}" for r in refs], ""]
    return "\n".join(lines).rstrip() + "\n"


def _references(q: dict) -> list[str]:
    cited = {e for c in q["criteria"] for e in c["evidence"]}
    out = []
    for h in q.get("retrieved", []):
        if h["chunk_id"] in cited:
            ref = h["file_name"] or h["chunk_id"]
            if h.get("page") is not None:
                ref += f", trang {h['page']}"
            if h.get("section"):
                ref += f", mục \"{h['section']}\""
            out.append(ref)
    return out


def _fmt(x) -> str:
    return "-" if x is None else f"{x:g}"


def _cell(text: str) -> str:
    return " ".join(text.split()).replace("|", "\\|")


def _grading_config_snapshot(llm: StructuredLLM) -> dict:
    config = llm.config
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
