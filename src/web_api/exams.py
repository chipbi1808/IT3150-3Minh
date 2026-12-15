"""Durable exam setup and files needed by the OCR demo."""

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
import json
import re

from fastapi import APIRouter, File, Header, Query, UploadFile
from fastapi.responses import FileResponse

from .dto import EXAM, ExamInput, RubricRevision
from .store import WebError, digest, fingerprint, uid

MAX_REFERENCE = 30 * 1024 * 1024
MAX_RUBRIC = 1024 * 1024
MAX_SCORE_FRACTION_DIGITS = 4
DECIMAL_POLICY = {"maxFractionDigits": MAX_SCORE_FRACTION_DIGITS, "rounding": "reject", "sum": "exact"}


def ensure_seed_exam(store):
    with store.transaction() as db:
        try:
            store.get(db, EXAM["id"], "exam")
        except WebError as exc:
            if exc.status != 404:
                raise
            store.save(
                db,
                "exam",
                {
                    **EXAM,
                    "createdAt": datetime.now(timezone.utc).isoformat(),
                    "revisionNumber": 1,
                },
            )
        ensure_legacy_rubric_revisions(store, db)


def read_exam(store, db, exam_id):
    return store.get(db, exam_id, "exam")


def _score(value):
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        raise ValueError
    score = Decimal(str(value))
    if not score.is_finite():
        raise ValueError
    digits = max(0, -score.normalize().as_tuple().exponent)
    if digits > MAX_SCORE_FRACTION_DIGITS:
        raise ValueError
    return score


def _decimal_text(value):
    return format(value.normalize(), "f")


def _reject_json_constant(_value):
    raise ValueError


def validate_rubric(data, max_score):
    try:
        rubric = json.loads(data, parse_float=Decimal, parse_constant=_reject_json_constant)
        if not isinstance(rubric, dict) or set(rubric) != {"questions"}:
            raise ValueError
        questions = rubric["questions"]
        if not isinstance(questions, list) or not questions:
            raise ValueError
        maximum = _score(max_score)
        if not maximum.is_finite() or maximum <= 0:
            raise ValueError
        question_numbers = set()
        question_ids = set()
        total = Decimal(0)
        public_questions = []
        revision_questions = []
        for item in questions:
            if not isinstance(item, dict) or set(item) - {"id", "number", "prompt", "answer", "maxScore", "criteria"}:
                raise ValueError
            number = item["number"]
            prompt = item["prompt"]
            criteria = item["criteria"]
            question_id = item.get("id", f"q{number}")
            answer = item.get("answer", "")
            if (
                isinstance(number, bool)
                or not isinstance(number, int)
                or number < 1
                or number in question_numbers
                or not isinstance(question_id, str)
                or not re.fullmatch(r"[A-Za-z0-9._-]{1,80}", question_id)
                or question_id in question_ids
                or not isinstance(prompt, str)
                or not prompt.strip()
                or len(prompt) > 4000
                or not isinstance(answer, str)
                or len(answer) > 4000
                or not isinstance(criteria, list)
                or not criteria
            ):
                raise ValueError
            question_numbers.add(number)
            question_ids.add(question_id)
            question_score = _score(item["maxScore"])
            criterion_total = Decimal(0)
            public_criteria = []
            revision_criteria = []
            criterion_ids = set()
            for criterion in criteria:
                if not isinstance(criterion, dict) or set(criterion) - {"id", "description", "maxScore"}:
                    raise ValueError
                description = criterion["description"]
                score = _score(criterion["maxScore"])
                if (
                    not isinstance(description, str)
                    or not description.strip()
                    or len(description) > 4000
                    or not score.is_finite()
                    or score <= 0
                    or score > maximum
                ):
                    raise ValueError
                criterion_id = criterion.get("id")
                if criterion_id is None:
                    identity = f"{question_id}\0{description.strip()}"
                    criterion_id = f"auto-{digest(identity.encode())[:16]}"
                if (
                    not isinstance(criterion_id, str)
                    or not re.fullmatch(r"[A-Za-z0-9._-]{1,80}", criterion_id)
                    or criterion_id in criterion_ids
                ):
                    raise ValueError
                criterion_ids.add(criterion_id)
                criterion_total += score
                public_criteria.append({"id": criterion_id, "description": description.strip(), "maxScore": float(score)})
                revision_criteria.append({"id": criterion_id, "description": description.strip(), "maxScore": _decimal_text(score)})
            if (
                not question_score.is_finite()
                or question_score <= 0
                or question_score > maximum
                or question_score != criterion_total
            ):
                raise ValueError
            total += question_score
            question = {
                "id": question_id,
                "number": number,
                "prompt": prompt.strip(),
                "answer": answer.strip(),
                "maxScore": float(question_score),
                "criteria": public_criteria,
            }
            public_questions.append(question)
            revision_questions.append({
                **question,
                "maxScore": _decimal_text(question_score),
                "criteria": revision_criteria,
            })
        if total != maximum:
            raise ValueError
        return {
            "questions": public_questions,
            "revisionQuestions": revision_questions,
            "maxScore": _decimal_text(maximum),
        }
    except (KeyError, TypeError, ValueError, InvalidOperation, json.JSONDecodeError, UnicodeDecodeError):
        raise WebError("INVALID_RUBRIC", 422) from None


def _make_rubric_revision(exam, validated, revision_number, source_material_id, source_hash):
    content = {
        "schemaVersion": 1,
        "examId": exam["id"],
        "maxScore": validated["maxScore"],
        "decimalPolicy": DECIMAL_POLICY,
        "questions": validated["revisionQuestions"],
    }
    revision = {
        **content,
        "id": uid(),
        "revisionNumber": revision_number,
        "hash": fingerprint(content),
        "sourceMaterialId": source_material_id,
        "sourceHash": source_hash,
        "createdAt": datetime.now(timezone.utc).isoformat(),
    }
    # Keep the persisted resource inside the public DTO contract, with no paths or secrets.
    return RubricRevision.model_validate(revision).model_dump(mode="json") | {
        "createdAt": revision["createdAt"]
    }


def ensure_legacy_rubric_revisions(store, db):
    """Add a snapshot pointer for old validated rubrics without rewriting OCR artifacts."""
    for exam in store.list(db, "exam"):
        questions = exam.get("questions")
        if not isinstance(questions, list) or not questions or not all(
            isinstance(question, dict) and isinstance(question.get("criteria"), list)
            for question in questions
        ):
            continue
        current_id = exam.get("rubricRevision")
        if current_id:
            try:
                existing = store.get(db, current_id, "rubric-revision")
                if existing.get("examId") == exam["id"]:
                    continue
            except WebError as exc:
                if exc.status != 404:
                    raise
        legacy_source = json.dumps({"questions": questions}, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        try:
            validated = validate_rubric(legacy_source, exam["maxScore"])
        except (WebError, KeyError, TypeError):
            continue
        try:
            revision_number = max(1, int(exam.get("rubricRevisionNumber", 0)))
        except (TypeError, ValueError):
            revision_number = 1
        revision = _make_rubric_revision(
            exam,
            validated,
            revision_number,
            None,
            digest(legacy_source),
        )
        store.save(db, "rubric-revision", revision)
        exam["rubricRevision"] = revision["id"]
        exam["rubricRevisionHash"] = revision["hash"]
        exam["rubricRevisionNumber"] = revision["revisionNumber"]
        store.save(db, "exam", exam)


def exams_router(store):
    router = APIRouter()

    @router.get("/api/v1/exams")
    def list_exams():
        with store.transaction() as db:
            return {"data": store.list(db, "exam")}

    @router.post("/api/v1/exams", status_code=201)
    def create_exam(body: ExamInput, idempotency_key: str = Header("", alias="Idempotency-Key")):
        value = body.model_dump()
        value["title"] = value["title"].strip()
        value["subject"] = value["subject"].strip()
        if not value["title"] or not value["subject"]:
            raise WebError("INVALID_EXAM", 422)
        if value["passingScore"] > value["maxScore"]:
            raise WebError("PASSING_SCORE_EXCEEDS_MAXIMUM", 422)
        signature = fingerprint(value)
        with store.transaction() as db:
            previous = store.replay(db, "exam-create", idempotency_key, signature)
            if previous:
                return store.get(db, previous, "exam")
            now = datetime.now(timezone.utc).isoformat()
            exam = {
                "id": uid(),
                **value,
                "revision": 1,
                "revisionNumber": 1,
                "rubricRevision": None,
                "rubricRevisionHash": None,
                "rubricRevisionNumber": 0,
                "questions": [],
                "materials": [],
                "createdAt": now,
                "updatedAt": now,
                "retrievalReady": False,
            }
            store.save(db, "exam", exam)
            store.claim(db, "exam-create", idempotency_key, signature, exam["id"])
            return exam

    @router.get("/api/v1/exams/{exam_id}")
    def get_exam(exam_id: str):
        with store.transaction() as db:
            return read_exam(store, db, exam_id)

    @router.get("/api/v1/exams/{exam_id}/rubric-revisions")
    def list_rubric_revisions(
        exam_id: str,
        page: int = Query(1, ge=1),
        page_size: int = Query(20, ge=1, le=100, alias="pageSize"),
    ):
        with store.transaction() as db:
            read_exam(store, db, exam_id)
            revisions = [
                value
                for value in store.list(db, "rubric-revision")
                if value["examId"] == exam_id
            ]
        revisions.sort(key=lambda value: value["revisionNumber"])
        start = (page - 1) * page_size
        return {
            "data": revisions[start : start + page_size],
            "pagination": {"page": page, "pageSize": page_size, "totalItems": len(revisions)},
        }

    @router.get("/api/v1/exams/{exam_id}/rubric-revisions/{revision_id}")
    def get_rubric_revision(exam_id: str, revision_id: str):
        with store.transaction() as db:
            read_exam(store, db, exam_id)
            revision = store.get(db, revision_id, "rubric-revision")
            if revision["examId"] != exam_id:
                raise WebError("NOT_FOUND", 404)
            return revision

    @router.get("/api/v1/exams/{exam_id}/materials")
    def list_materials(exam_id: str):
        with store.transaction() as db:
            read_exam(store, db, exam_id)
            return {
                "data": [
                    {k: v for k, v in item.items() if k != "path"}
                    for item in store.list(db, "exam-material")
                    if item["examId"] == exam_id
                ]
            }

    @router.post("/api/v1/exams/{exam_id}/materials", status_code=201)
    def upload_material(
        exam_id: str,
        kind: str = Query(pattern="^(reference|rubric)$"),
        file: UploadFile = File(...),
        idempotency_key: str = Header("", alias="Idempotency-Key"),
    ):
        with store.transaction() as db:
            exam = read_exam(store, db, exam_id)
        filename = "".join(
            char for char in Path(file.filename or "").name
            if ord(char) >= 32 and ord(char) != 127
        ).strip()[:180]
        suffix = Path(filename).suffix.lower()
        allowed = {".pdf", ".txt", ".md"} if kind == "reference" else {".json"}
        limit = MAX_REFERENCE if kind == "reference" else MAX_RUBRIC
        if not filename or suffix not in allowed:
            raise WebError("INVALID_MATERIAL", 422)
        raw = file.file.read(limit + 1)
        if not raw or len(raw) > limit:
            raise WebError("INVALID_MATERIAL", 422)
        if suffix == ".pdf" and not raw.startswith(b"%PDF-"):
            raise WebError("INVALID_PDF", 400)
        if suffix in {".txt", ".md", ".json"}:
            try:
                raw.decode("utf-8", errors="strict")
            except UnicodeDecodeError:
                raise WebError("INVALID_TEXT_ENCODING", 422) from None
        validated_rubric = validate_rubric(raw, exam["maxScore"]) if kind == "rubric" else None
        signature = fingerprint(
            {"examId": exam_id, "kind": kind, "filename": filename, "sha256": digest(raw)}
        )
        identity = uid()
        relative = f"exams/{exam_id}/materials/{identity}{suffix}"
        path = store.path(relative)
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with store.transaction() as db:
                current = read_exam(store, db, exam_id)
                previous = store.replay(db, f"material:{exam_id}", idempotency_key, signature)
                if previous:
                    return {
                        k: v for k, v in store.get(db, previous, "exam-material").items()
                        if k != "path"
                    }
                path.write_bytes(raw)
                item = {
                    "id": identity,
                    "examId": exam_id,
                    "kind": kind,
                    "filename": filename,
                    "mediaType": file.content_type or "application/octet-stream",
                    "size": len(raw),
                    "sha256": digest(raw),
                    "status": "stored" if kind == "reference" else "validated",
                    "downloadUrl": f"/api/v1/exams/{exam_id}/materials/{identity}/file",
                    "createdAt": datetime.now(timezone.utc).isoformat(),
                    "path": relative,
                }
                if validated_rubric is not None:
                    # Revalidate against the exam inside the write transaction so a concurrent
                    # exam change cannot publish a snapshot for a stale maximum score.
                    validated_rubric = validate_rubric(raw, current["maxScore"])
                    rubric_revision = _make_rubric_revision(
                        current,
                        validated_rubric,
                        int(current.get("rubricRevisionNumber", 0)) + 1,
                        identity,
                        digest(raw),
                    )
                    item["rubricRevisionId"] = rubric_revision["id"]
                    item["rubricRevisionHash"] = rubric_revision["hash"]
                    store.save(db, "rubric-revision", rubric_revision)
                store.save(db, "exam-material", item)
                current["materials"].append({k: v for k, v in item.items() if k != "path"})
                if validated_rubric is not None:
                    current["questions"] = validated_rubric["questions"]
                    current["rubricRevision"] = rubric_revision["id"]
                    current["rubricRevisionHash"] = rubric_revision["hash"]
                    current["rubricRevisionNumber"] = rubric_revision["revisionNumber"]
                elif kind == "reference":
                    # Keep the prior generation for history, but do not advertise it
                    # as current after the exam's reference source set changes.
                    current["retrievalReady"] = False
                current["revisionNumber"] = current.get("revisionNumber", 1) + 1
                current["revision"] = (
                    f"exam-demo-v{current['revisionNumber']}"
                    if exam_id == "exam-demo"
                    else current["revisionNumber"]
                )
                current["updatedAt"] = datetime.now(timezone.utc).isoformat()
                store.save(db, "exam", current)
                store.claim(db, f"material:{exam_id}", idempotency_key, signature, identity)
                return {k: v for k, v in item.items() if k != "path"}
        except BaseException:
            path.unlink(missing_ok=True)
            raise

    @router.get("/api/v1/exams/{exam_id}/materials/{material_id}/file")
    def download_material(exam_id: str, material_id: str):
        with store.transaction() as db:
            read_exam(store, db, exam_id)
            item = store.get(db, material_id, "exam-material")
            if item["examId"] != exam_id:
                raise WebError("NOT_FOUND", 404)
            path = store.path(item["path"])
            if digest(path.read_bytes()) != item["sha256"]:
                raise WebError("MATERIAL_HASH_MISMATCH", 409)
        return FileResponse(path, media_type="application/octet-stream", filename=item["filename"])

    return router
