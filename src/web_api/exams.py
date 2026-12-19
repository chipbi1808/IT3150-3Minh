"""Durable exam setup and files needed by the OCR demo."""

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
import json
import re

from fastapi import APIRouter, File, Header, Query, UploadFile
from fastapi.responses import FileResponse

from .dto import EXAM, ExamInput
from .store import WebError, digest, fingerprint, uid

MAX_REFERENCE = 30 * 1024 * 1024
MAX_RUBRIC = 1024 * 1024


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


def read_exam(store, db, exam_id):
    return store.get(db, exam_id, "exam")


def validate_rubric(data, max_score):
    try:
        rubric = json.loads(data)
        if not isinstance(rubric, dict):
            raise ValueError
        questions = rubric["questions"]
        if not isinstance(questions, list) or not questions:
            raise ValueError
        maximum = Decimal(str(max_score))
        if not maximum.is_finite() or maximum <= 0:
            raise ValueError
        question_numbers = set()
        total = Decimal(0)
        normalized = []
        for item in questions:
            if not isinstance(item, dict):
                raise ValueError
            number = item["number"]
            prompt = item["prompt"]
            criteria = item["criteria"]
            if (
                isinstance(number, bool)
                or not isinstance(number, int)
                or number < 1
                or number in question_numbers
                or not isinstance(prompt, str)
                or not prompt.strip()
                or len(prompt) > 4000
                or not isinstance(criteria, list)
                or not criteria
            ):
                raise ValueError
            question_numbers.add(number)
            question_score = Decimal(str(item["maxScore"]))
            criterion_total = Decimal(0)
            clean_criteria = []
            criterion_ids = set()
            for criterion in criteria:
                if not isinstance(criterion, dict):
                    raise ValueError
                description = criterion["description"]
                score = Decimal(str(criterion["maxScore"]))
                criterion_id = criterion.get("id")
                if criterion_id is None:
                    criterion_id = uid()
                if (
                    not isinstance(description, str)
                    or not description.strip()
                    or len(description) > 4000
                    or not isinstance(criterion_id, str)
                    or not re.fullmatch(r"[A-Za-z0-9._-]{1,80}", criterion_id)
                    or criterion_id in criterion_ids
                    or not score.is_finite()
                    or score <= 0
                    or score > maximum
                ):
                    raise ValueError
                criterion_ids.add(criterion_id)
                criterion_total += score
                clean_criteria.append(
                    {"id": criterion_id, "description": description.strip(), "maxScore": float(score)}
                )
            if (
                not question_score.is_finite()
                or question_score <= 0
                or question_score > maximum
                or question_score != criterion_total
            ):
                raise ValueError
            total += question_score
            normalized.append(
                {
                    "id": f"q{number}",
                    "number": number,
                    "prompt": prompt.strip(),
                    "maxScore": float(question_score),
                    "criteria": clean_criteria,
                }
            )
        if total != maximum:
            raise ValueError
        return normalized
    except (KeyError, TypeError, ValueError, InvalidOperation, json.JSONDecodeError):
        raise WebError("INVALID_RUBRIC", 422) from None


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
        questions = validate_rubric(raw, exam["maxScore"]) if kind == "rubric" else None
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
                store.save(db, "exam-material", item)
                current["materials"].append({k: v for k, v in item.items() if k != "path"})
                if questions is not None:
                    current["questions"] = questions
                    current["rubricRevision"] = uid()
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
