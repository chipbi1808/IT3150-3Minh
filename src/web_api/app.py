"""Loopback-only web API. See docs/frontend_ocr_runbook.md."""

from contextlib import asynccontextmanager
from datetime import datetime, timezone
from io import BytesIO
from PIL import Image
import json
import os
from pathlib import Path
import re
import shutil

from fastapi import FastAPI, File, Form, Header, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response, FileResponse
from pydantic import ValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.exceptions import HTTPException as StarletteHTTPException

from src.ocr_server.uploads import UploadError, validate_image
from .answer_sets import answer_sets_router
from .documents import documents_router
from .drafts import drafts_router
from .gradebook import gradebook_router
from .workflows import workflows_router
from .workflow_batches import workflow_batches_router
from .workflow_config import workflow_config_router
from .exams import ensure_seed_exam, exams_router, read_exam
from .jobs import Jobs
from .knowledge_index import knowledge_index_router
from .grading_runs import grading_runs_router
from .grade_reviews import grade_reviews_router
from .retrieval import retrieval_router
from .rubric_generation import rubric_generation_router
from .mapping_proposals import mapping_proposals_router
from .preparation_routes import preparation_router
from .review_commands import review_commands_router
from .submission_queries import submission_queries_router
from .workflow_grading import workflow_grading_router
from .dto import SubmissionInput
from .pdf_render import MAX_PDF_BYTES, render_pdf
from .store import Store, WebError, digest, fingerprint, uid

MAX_BODY = 64 * 1024 * 1024
MAX_IMAGE = 15 * 1024 * 1024


def error(code, status):
    return JSONResponse(
        {
            "error": {
                "code": code,
                "message": code.replace("_", " ").capitalize(),
                "requestId": uid(),
            }
        },
        status_code=status,
        headers={
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
        },
    )


class BoundaryMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        request = Request(scope)
        origin = request.headers.get("origin")
        allowed = {
            f"http://{host}:{port}"
            for host in ("localhost", "127.0.0.1")
            for port in (5173, 8080)
        }
        if (
            origin
            and origin != str(request.base_url).rstrip("/")
            and origin not in allowed
        ):
            return await error("ORIGIN_NOT_ALLOWED", 403)(scope, receive, send)
        if scope["method"] in ("POST", "PUT", "PATCH"):
            body = bytearray()
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                body.extend(message.get("body", b""))
                if len(body) > MAX_BODY:
                    return await error("BODY_TOO_LARGE", 413)(scope, receive, send)
                if not message.get("more_body", False):
                    break
            first = True

            async def replay():
                nonlocal first
                if first:
                    first = False
                    return {
                        "type": "http.request",
                        "body": bytes(body),
                        "more_body": False,
                    }
                return await receive()

            return await self.app(scope, replay, send)
        return await self.app(scope, receive, send)


def create_app(
    root=None,
    *,
    capture=None,
    restore=None,
    frontend_dist=None,
    knowledge_base_factory=None,
    grading_adapter_factory=None,
    rubric_llm_factory=None,
    mapping_llm_factory=None,
):
    store = Store(root or os.environ.get("WEB_DATA_DIR", "runtime-web"))
    ensure_seed_exam(store)

    jobs = Jobs(
        store,
        capture,
        restore,
        knowledge_base_factory=knowledge_base_factory,
        grading_adapter_factory=grading_adapter_factory,
    )

    @asynccontextmanager
    async def lifespan(app):
        jobs.open()
        try:
            yield
        finally:
            jobs.close()

    app = FastAPI(title="OCR Web Demo", version="1.1.0", lifespan=lifespan)
    app.state.store = store
    app.add_middleware(BoundaryMiddleware)
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"]
    )

    @app.middleware("http")
    async def headers(request, call_next):
        response = await call_next(request)
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "X-Frame-Options": "DENY",
            }
        )
        return response

    @app.exception_handler(Exception)
    async def unexpected_error(request, exc):
        return error("INTERNAL_ERROR", 500)

    @app.exception_handler(WebError)
    async def web_error(request, exc):
        return error(exc.code, exc.status)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request, exc):
        return error(
            "NOT_FOUND" if exc.status_code == 404 else "HTTP_ERROR", exc.status_code
        )

    @app.exception_handler(OSError)
    async def artifact_error(request, exc):
        return error("ARTIFACT_UNAVAILABLE", 409)

    @app.exception_handler(RequestValidationError)
    async def input_error(request, exc):
        return error("INVALID_REQUEST", 422)

    @app.get("/api/v1/health")
    def health():
        return {
            "status": "ready",
            "ocrConfigured": bool(
                os.environ.get("HUNYUAN_OCR_API_URL")
                and os.environ.get("HUNYUAN_OCR_API_TOKEN")
            ),
            "correctionConfigured": bool(os.environ.get("DEEPSEEK_API_KEY")),
        }

    def exam(exam_id: str):
        with store.transaction() as db:
            return read_exam(store, db, exam_id)

    # FastAPI File + Form are multipart, not a JSON body:
    # https://fastapi.tiangolo.com/tutorial/request-forms-and-files/
    @app.post("/api/v1/submissions", status_code=201)
    async def upload(
        metadata: str = Form(...),
        images: list[UploadFile] = File(...),
        idempotency_key: str = Header("", alias="Idempotency-Key"),
    ):
        try:
            value = SubmissionInput.model_validate_json(metadata)
            exam(value.examId)
            if not 1 <= len(images) <= 20:
                raise WebError("INVALID_PAGE_COUNT", 422)
            payloads = []
            for image in images:
                data = await image.read(MAX_IMAGE + 1)
                validate_image(
                    data,
                    image.content_type,
                    {"max_bytes": MAX_IMAGE, "max_pixels": 20_000_000},
                )
                try:
                    with Image.open(BytesIO(data)) as decoded:
                        decoded.load()
                except (OSError, ValueError):
                    raise WebError("INVALID_IMAGE", 400) from None
                payloads.append((image.filename or "image", image.content_type, data))
            signature = fingerprint(
                {
                    "metadata": value.model_dump(),
                    "images": [(n, m, digest(b)) for n, m, b in payloads],
                }
            )
            with store.transaction() as db:
                previous = store.replay(db, "upload", idempotency_key, signature)
                if previous:
                    return store.get(db, previous, "submission")
                if any(
                    row["examId"] == value.examId
                    and row["studentId"] == value.studentId
                    and row.get("active", True)
                    for row in store.list(db, "submission")
                ):
                    raise WebError("DUPLICATE_STUDENT_SUBMISSION", 409)
                identity = uid()
                directory = store.path(f"submissions/{identity}/originals")
                directory.mkdir(parents=True)
                pages = []
                for index, (name, mime, data) in enumerate(payloads, 1):
                    page_id = uid()
                    path = (
                        directory
                        / f"page-{index:04d}.{'png' if mime == 'image/png' else 'jpg'}"
                    )
                    path.write_bytes(data)
                    pages.append(
                        {
                            "id": page_id,
                            "pageNumber": index,
                            "originalName": Path(name).name,
                            "sha256": digest(data),
                            "path": str(path.relative_to(store.root)),
                            "imageUrl": f"/api/v1/submissions/{identity}/pages/{page_id}/image",
                        }
                    )
                submission = {
                    "id": identity,
                    **value.model_dump(),
                    "status": "UPLOADED",
                    "revision": 1,
                    "pages": pages,
                    "currentRunId": None,
                    "currentDocumentSnapshotId": None,
                    "currentAnswerSetRevisionId": None,
                    "answerMap": None,
                    "active": True,
                    "createdAt": datetime.now(timezone.utc).isoformat(),
                }
                store.save(db, "submission", submission)
                store.claim(db, "upload", idempotency_key, signature, identity)
                return submission
        except (ValidationError, json.JSONDecodeError):
            raise WebError("INVALID_METADATA", 422) from None
        except UploadError as exc:
            raise WebError(exc.code, exc.status) from None
        finally:
            for image in images:
                await image.close()

    @app.post("/api/v1/exams/{exam_id}/pdf-submissions", status_code=201)
    def upload_pdf(
        exam_id: str,
        file: UploadFile = File(...),
        studentId: str = Form(""),
        studentName: str = Form(""),
        idempotency_key: str = Header("", alias="Idempotency-Key"),
    ):
        exam(exam_id)
        filename = Path(file.filename or "").name
        if Path(filename).suffix.lower() != ".pdf":
            raise WebError("INVALID_PDF", 415)
        raw = file.file.read(MAX_PDF_BYTES + 1)
        if len(raw) > MAX_PDF_BYTES:
            raise WebError("PDF_TOO_LARGE", 413)
        identifier = studentId.strip() or Path(filename).stem.strip()
        name = studentName.strip()
        if (
            not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,79}", identifier)
            or len(name) > 160
        ):
            raise WebError("INVALID_STUDENT_METADATA", 422)
        if file.content_type not in ("application/pdf", "application/octet-stream"):
            raise WebError("INVALID_PDF", 415)
        signature = fingerprint(
            {
                "examId": exam_id,
                "studentId": identifier,
                "studentName": name,
                "filename": filename,
                "pdfSha256": digest(raw),
            }
        )
        with store.transaction() as db:
            previous = store.replay(db, "upload", idempotency_key, signature)
            if previous:
                return store.get(db, previous, "submission")
        rendered = render_pdf(raw)
        with store.transaction() as db:
            previous = store.replay(db, "upload", idempotency_key, signature)
            if previous:
                return store.get(db, previous, "submission")
            if any(
                row["examId"] == exam_id
                and row["studentId"] == identifier
                and row.get("active", True)
                for row in store.list(db, "submission")
            ):
                raise WebError("DUPLICATE_STUDENT_SUBMISSION", 409)
            identity = uid()
            base = store.path(f"submissions/{identity}")
            directory = base / "originals"
            directory.mkdir(parents=True)
            try:
                pdf_path = directory / "source.pdf"
                pdf_path.write_bytes(raw)
                pages = []
                for index, data in enumerate(rendered, 1):
                    page_id = uid()
                    path = directory / f"page-{index:04d}.jpg"
                    path.write_bytes(data)
                    pages.append(
                        {
                            "id": page_id,
                            "pageNumber": index,
                            "originalName": filename,
                            "sha256": digest(data),
                            "path": str(path.relative_to(store.root)),
                            "imageUrl": f"/api/v1/submissions/{identity}/pages/{page_id}/image",
                        }
                    )
                submission = {
                    "id": identity,
                    "examId": exam_id,
                    "studentId": identifier,
                    "studentName": name or identifier,
                    "status": "UPLOADED",
                    "revision": 1,
                    "pages": pages,
                    "currentRunId": None,
                    "currentDocumentSnapshotId": None,
                    "currentAnswerSetRevisionId": None,
                    "answerMap": None,
                    "active": True,
                    "originalPdf": {
                        "filename": filename,
                        "sha256": digest(raw),
                        "path": str(pdf_path.relative_to(store.root)),
                        "downloadUrl": f"/api/v1/submissions/{identity}/original-pdf",
                    },
                    "createdAt": datetime.now(timezone.utc).isoformat(),
                }
                store.save(db, "submission", submission)
                store.claim(db, "upload", idempotency_key, signature, identity)
                return submission
            except BaseException:
                shutil.rmtree(base, ignore_errors=True)
                raise

    @app.get("/api/v1/submissions/{submission_id}")
    def submission(submission_id: str):
        with store.transaction() as db:
            return store.get(db, submission_id, "submission")

    @app.get("/api/v1/submissions/{submission_id}/pages/{page_id}/image")
    def image(submission_id: str, page_id: str):
        page = next(
            (p for p in submission(submission_id)["pages"] if p["id"] == page_id), None
        )
        if page is None:
            raise WebError("NOT_FOUND", 404)
        data = store.path(page["path"]).read_bytes()
        if digest(data) != page["sha256"]:
            raise WebError("IMAGE_HASH_MISMATCH", 409)
        return Response(
            data,
            media_type="image/png" if page["path"].endswith(".png") else "image/jpeg",
        )

    @app.get("/api/v1/submissions/{submission_id}/original-pdf")
    def original_pdf(submission_id: str):
        with store.transaction() as db:
            sub = store.get(db, submission_id, "submission")
            original = sub.get("originalPdf")
            if not original:
                raise WebError("NOT_FOUND", 404)
            path = store.path(original["path"])
            if digest(path.read_bytes()) != original["sha256"]:
                raise WebError("PDF_HASH_MISMATCH", 409)
        return FileResponse(path, media_type="application/pdf", filename=original["filename"])

    app.include_router(exams_router(store))
    app.include_router(submission_queries_router(store))
    app.include_router(gradebook_router(store))
    app.include_router(workflow_config_router())
    app.include_router(drafts_router(store))
    app.include_router(workflows_router(store))
    app.include_router(workflow_batches_router(store))
    app.include_router(
        rubric_generation_router(
            store,
            jobs,
            llm_factory=rubric_llm_factory,
            knowledge_base_factory=knowledge_base_factory,
        )
    )
    app.include_router(
        preparation_router(
            store,
            jobs,
            llm_factory=rubric_llm_factory,
            knowledge_base_factory=knowledge_base_factory,
        )
    )
    app.include_router(answer_sets_router(store))
    app.include_router(mapping_proposals_router(store, llm_factory=mapping_llm_factory))
    app.include_router(review_commands_router(store, jobs))
    app.include_router(workflow_grading_router(store))
    app.include_router(jobs.router())
    app.include_router(
        knowledge_index_router(store, jobs, knowledge_base_factory=knowledge_base_factory)
    )
    app.include_router(
        retrieval_router(store, jobs, knowledge_base_factory=knowledge_base_factory)
    )
    app.include_router(
        grading_runs_router(
            store,
            jobs,
            grading_adapter_factory=grading_adapter_factory,
            knowledge_base_factory=knowledge_base_factory,
        )
    )
    app.include_router(
        grade_reviews_router(
            grading_adapter_factory=grading_adapter_factory, store=store,
            knowledge_base_factory=knowledge_base_factory,
        )
    )
    app.include_router(documents_router(store, jobs))
    if frontend_dist is not None:
        frontend = Path(frontend_dist).resolve()
        if not (frontend / "index.html").is_file():
            raise ValueError("Build the frontend before serving its dist directory")

        @app.get("/{asset:path}", include_in_schema=False)
        def spa(asset: str):
            if asset == "api" or asset.startswith("api/"):
                return error("NOT_FOUND", 404)
            candidate = (frontend / asset).resolve()
            if not candidate.is_relative_to(frontend):
                return error("NOT_FOUND", 404)
            if candidate.is_file():
                return FileResponse(candidate)
            if asset.startswith("assets/") or Path(asset).suffix:
                return error("NOT_FOUND", 404)
            return FileResponse(frontend / "index.html")

    return app
