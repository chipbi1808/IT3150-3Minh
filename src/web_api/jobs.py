"""One bounded executor, durable intents, existing capture/correction stages."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import fcntl
import json
import os

from fastapi import APIRouter, Header
from src.exam_pipeline.pipeline import capture_local, ocr_origin
from src.exam_pipeline.state import saved_capture
from src.llm_correction.client import CorrectionConfigError, validate_deepseek_config
from src.llm_correction.full_document import run_full_correction, build_sources
from src.contracts.io import fingerprint as artifact_fingerprint
from src.llm_correction.capture_progress import validate_progress
from src.llm_correction.inputs import validate_source_document
from src.llm_correction.restoration import validate_restoration, restoration_checks
from .dto import RunInput
from .store import WebError, digest, fingerprint, uid
from .workflow_grading import dispatch_next_grading_workflow, reconcile_grading_workflows_on_startup
from .workflow_recovery import reconcile_workflows_on_startup


class Jobs:
    def __init__(self, store, capture=None, restore=None, *, knowledge_base_factory=None, grading_adapter_factory=None):
        self.store = store
        self._custom_restore = restore is not None and restore is not run_full_correction
        self.capture = capture or capture_local
        self.restore = restore or run_full_correction
        self.knowledge_base_factory = knowledge_base_factory
        self.grading_adapter_factory = grading_adapter_factory
        self.executor = None
        self.owner = None
        self.dispatcher = None

    def _require_correction_config(self):
        if self._custom_restore:
            return
        try:
            validate_deepseek_config()
        except ValueError:
            raise WebError("CORRECTION_NOT_CONFIGURED", 503) from None

    def open(self):
        self.owner = self.store.path("api-owner.lock").open("a+b")
        try:
            fcntl.flock(self.owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self.owner.close()
            raise RuntimeError(
                "Only one web API process may own this data directory"
            ) from None
        with self.store.transaction() as db:
            for run in self.store.list(db, "run"):
                if run["job"]["status"] == "running":
                    run["job"].update(
                        status="interrupted", errorCode="PROCESS_INTERRUPTED"
                    )
                    if run["job"]["type"] == "restoration":
                        run["restoration"]["status"] = "unknown_outcome"
                    self.reconcile(run)
                    run["revision"] += 1
                    self.store.save(db, "run", run)
                    sub = self.store.get(db, run["submissionId"], "submission")
                    if sub["currentRunId"] == run["id"]:
                        sub["status"] = (
                            "OCR_NEEDS_REVIEW"
                            if run["captureStatus"] == "complete"
                            else "OCR_PARTIAL"
                        )
                        sub["revision"] += 1
                        self.store.save(db, "submission", sub)
            for generation in self.store.list(db, "rubric-generation-run"):
                if generation["job"]["status"] == "running":
                    state = "unknown_outcome" if generation.get("_dispatched") else "interrupted"
                    generation["status"] = state
                    generation["job"].update(status=state, errorCode="PROCESS_INTERRUPTED")
                    generation["updatedAt"] = datetime.now(timezone.utc).isoformat()
                    self.store.save(db, "rubric-generation-run", generation)
            for snapshot in self.store.list(db, "knowledge-snapshot"):
                if snapshot["job"]["status"] == "running":
                    snapshot["status"] = "interrupted"
                    snapshot["job"].update(
                        status="interrupted", errorCode="PROCESS_INTERRUPTED"
                    )
                    snapshot["updatedAt"] = datetime.now(timezone.utc).isoformat()
                    self.store.save(db, "knowledge-snapshot", snapshot)
            for attempt in self.store.list(db, "retrieval-run"):
                if attempt["job"]["status"] == "running":
                    attempt["status"] = "interrupted"
                    attempt["job"].update(
                        status="interrupted", errorCode="PROCESS_INTERRUPTED"
                    )
                    attempt["updatedAt"] = datetime.now(timezone.utc).isoformat()
                    self.store.save(db, "retrieval-run", attempt)
            for run in self.store.list(db, "grading-run"):
                if run["job"]["status"] == "running":
                    active_id = run.get("activeQuestionId")
                    for question in run.get("questions", []):
                        if question["questionId"] == active_id and question["status"] == "running":
                            attempt_status = question.get("attempts", [{}])[-1].get("status")
                            outcome = "unknown_outcome" if attempt_status == "dispatching" else "error"
                            question["status"] = outcome
                            question["errorCode"] = "PROCESS_INTERRUPTED"
                            if question.get("attempts"):
                                question["attempts"][-1].update(
                                    status=outcome, errorCode="PROCESS_INTERRUPTED"
                                )
                    run["activeQuestionId"] = None
                    terminal = {"complete", "needs_review", "noAnswer"}
                    states = [item["status"] for item in run.get("questions", [])]
                    if states and all(state in terminal for state in states):
                        run["status"] = "complete"
                        run["job"].update(status="complete", errorCode=None)
                    elif any(state == "unknown_outcome" for state in states):
                        run["status"] = "unknown_outcome"
                        run["job"].update(status="interrupted", errorCode="PROCESS_INTERRUPTED")
                    else:
                        run["status"] = "interrupted"
                        run["job"].update(status="interrupted", errorCode="PROCESS_INTERRUPTED")
                    run["updatedAt"] = datetime.now(timezone.utc).isoformat()
                    self.store.save(db, "grading-run", run)
            reconcile_workflows_on_startup(self.store, db)
            reconcile_grading_workflows_on_startup(self.store, db)
            from .preparation_routes import reconcile_preparation_runs_on_startup
            reconcile_preparation_runs_on_startup(self.store, db)
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="web-ocr")
        if os.environ.get("WORKFLOW_DISPATCH_PAUSED") != "1":
            from .workflow_dispatch import WorkflowDispatcher
            self.dispatcher = WorkflowDispatcher(
                self.store,
                self,
                grading_runner=lambda: dispatch_next_grading_workflow(
                    self.store,
                    self,
                    knowledge_base_factory=self.knowledge_base_factory,
                    grading_adapter_factory=self.grading_adapter_factory,
                ),
            )
            self.dispatcher.start()

    def reconcile(self, run):
        """Adopt committed stage files after a web-process crash; never call providers."""
        try:
            root = self.store.path(f"runs/{run['id']}/capture")
            if not (root / "exam-progress.json").exists():
                return
            progress = validate_progress(
                json.loads((root / "exam-progress.json").read_bytes())
            )
            run.update(
                captureStatus=progress["status"], captureRunId=progress["run_id"]
            )
            if progress["status"] != "complete":
                return
            source = self.sources(run)
            if run["sourceFingerprint"] not in (None, source):
                raise ValueError("source changed")
            run["sourceFingerprint"] = source
            if run["job"]["type"] == "ocr":
                run["job"].update(status="complete", errorCode=None)
                return
            context = self.store.path(
                f"runs/{run['id']}/restoration/attempt-{run['restoration']['attempt']:04d}"
            )
            target = context / "restoration.json"
            if not target.exists():
                return
            raw = target.read_bytes()
            result = json.loads(raw)
            request = json.loads((context / "request.json").read_bytes())
            expected, original = build_sources(root / "exam-input.json")
            validate_restoration(result)
            checks, warnings = restoration_checks(original, result["markdown"])
            if (
                result["request_sha256"] != artifact_fingerprint(request)
                or json.loads(request["messages"][1]["content"]) != expected
                or (context / "hunyuan.md").read_text() != expected["hunyuan_markdown"]
                or (context / "svtr.md").read_text() != expected["svtr_markdown"]
                or result["document_id"] != run["submissionId"]
                or result["page_indices"] != expected["page_indices"]
                or result["checks"] != checks
                or result["warnings"] != warnings
            ):
                raise ValueError("restoration provenance changed")
            run["restoration"].update(
                status="complete",
                result=result,
                sha256=digest(raw),
                path=str(target.relative_to(self.store.root)),
            )
            run["job"].update(status="complete", errorCode=None)
        except (OSError, ValueError, KeyError, TypeError, WebError):
            run["job"].update(status="failed", errorCode="SAVED_ARTIFACT_INVALID")

    def close(self):
        if self.dispatcher:
            self.dispatcher.close()
        if self.executor:
            self.executor.shutdown(wait=True)
        if self.owner:
            self.owner.close()

    def busy(self, db):
        if any(run["job"]["status"] == "running" for run in self.store.list(db, "rubric-generation-run")) or any(run["job"]["status"] == "running" for run in self.store.list(db, "run")) or any(
            snapshot["job"]["status"] == "running"
            for snapshot in self.store.list(db, "knowledge-snapshot")
        ) or any(
            attempt["job"]["status"] == "running"
            for attempt in self.store.list(db, "retrieval-run")
        ) or any(
            run["job"]["status"] == "running"
            for run in self.store.list(db, "grading-run")
        ) or any(
            gw.get("status") == "running"
            for gw in self.store.list(db, "grading-workflow")
        ) or any(
            prep.get("status") == "running"
            for prep in self.store.list(db, "preparation-run")
        ):
            raise WebError("JOB_BUSY", 409)

    def sources(self, run):
        try:
            return self._sources(run)
        except (ValueError, OSError):
            raise WebError("SOURCE_INVALID", 409) from None

    def _sources(self, run):
        root = self.store.path(f"runs/{run['id']}/capture")
        progress = validate_progress(
            json.loads((root / "exam-progress.json").read_bytes())
        )
        if progress["status"] != "complete":
            raise WebError("OCR_INCOMPLETE", 409)
        inventory = json.loads(
            self.store.path(f"runs/{run['id']}/input.json").read_bytes()
        )
        images = {
            self.store.path(p["path"]).name: self.store.path(p["path"]).read_bytes()
            for p in inventory
        }
        if saved_capture(root, images, run["submissionId"]) is None:
            raise WebError("OCR_INCOMPLETE", 409)
        hashes = []
        for row in progress["images"]:
            raw = (root / row["source_json"]).read_bytes()
            if digest(raw) != row["response_sha256"]:
                raise WebError("SOURCE_HASH_MISMATCH", 409)
            validate_source_document(json.loads(raw))
            hashes.append(row["response_sha256"])
        return fingerprint(
            {
                "responses": hashes,
                "manifest": digest((root / "exam-input.json").read_bytes()),
            }
        )

    def view(self, identity):
        with self.store.transaction() as db:
            run = self.store.get(db, identity, "run")
        run["pages"] = []
        progress_path = self.store.path(f"runs/{identity}/capture/exam-progress.json")
        if progress_path.exists():
            progress = validate_progress(json.loads(progress_path.read_bytes()))
            run["captureRunId"] = progress["run_id"]
            run["captureStatus"] = progress["status"]
            run["images"] = progress["images"]
            for row in progress["images"]:
                if row["status"] != "succeeded":
                    continue
                raw = self.store.path(
                    f"runs/{identity}/capture/{row['source_json']}"
                ).read_bytes()
                if digest(raw) != row["response_sha256"]:
                    raise WebError("SOURCE_HASH_MISMATCH", 409)
                document = json.loads(raw)
                validate_source_document(document)
                for page in document["pages"]:
                    lines = []
                    for line in page["lines"]:
                        svtr = line.get("svtr") or {}
                        lines.append(
                            {
                                "id": f"{identity}:{row['index']}:{page['page_id']}:{line['line_id']}",
                                "sourceLineId": line["line_id"],
                                "readingOrder": line["reading_order"],
                                "hunyuan": line["hunyuan_content"],
                                "svtr": svtr.get("text"),
                                "confidence": svtr.get("confidence"),
                                "svtrStatus": svtr.get("status", "unavailable"),
                                "classification": line.get("label")
                                if isinstance(line.get("label"), str)
                                else None,
                                "verification": line.get("construct", {}).get(
                                    "verification_status", "unverified"
                                ),
                            }
                        )
                    run["pages"].append(
                        {
                            "imageIndex": row["index"],
                            "sourcePageId": page["page_id"],
                            "lines": lines,
                        }
                    )
        run["pollUrl"] = f"/api/v1/ocr-runs/{identity}"
        return run

    def start(self, submission_id, body, key):
        payload = body.model_dump(exclude={"autoRestore"})
        if body.autoRestore:
            payload["autoRestore"] = True
        signature = fingerprint(payload)
        scope = "ocr:" + submission_id
        with self.store.transaction() as db:
            old = self.store.replay(db, scope, key, signature)
            if old:
                return old
            self.busy(db)
            sub = self.store.get(db, submission_id, "submission")
            if body.revision != sub["revision"]:
                raise WebError("STALE_REVISION", 409)
            # Configuration is supplied only by the server environment.
            ocr_origin(os.environ.get("HUNYUAN_OCR_API_URL", ""))
            if not os.environ.get("HUNYUAN_OCR_API_TOKEN"):
                raise WebError("OCR_NOT_CONFIGURED", 503)
            if body.autoRestore:
                self._require_correction_config()
            identity = uid()
            root = self.store.path(f"runs/{identity}")
            root.mkdir(parents=True)
            (root / "input.json").write_text(
                json.dumps(sub["pages"], ensure_ascii=False), encoding="utf-8"
            )
            run = {
                "id": identity,
                "submissionId": submission_id,
                "revision": 1,
                "captureStatus": "pending",
                "captureRunId": None,
                "images": [],
                "pages": [],
                "sourceFingerprint": None,
                "job": {"type": "ocr", "status": "running", "errorCode": None},
                "restoration": {"status": "not_started", "attempt": 0},
                "review": None,
                "autoRestore": body.autoRestore,
            }
            self.store.save(db, "run", run)
            sub.update(
                currentRunId=identity,
                status="OCR_PROCESSING",
                revision=sub["revision"] + 1,
            )
            self.store.save(db, "submission", sub)
            self.store.claim(db, scope, key, signature, identity)
        self.executor.submit(self.execute, identity, "ocr", False)
        return identity

    def continue_run(self, identity, body, key, kind):
        scope = kind + ":" + identity
        if body.autoRestore:
            raise WebError("INVALID_REQUEST", 422)
        signature = fingerprint(body.model_dump(exclude={"autoRestore"}))
        with self.store.transaction() as db:
            old = self.store.replay(db, scope, key, signature)
            if old:
                return old
            self.busy(db)
            run = self.store.get(db, identity, "run")
            if run["revision"] != body.revision:
                raise WebError("STALE_REVISION", 409)
            if kind == "restoration":
                self._require_correction_config()
                source = self.sources(run)
                if source != run["sourceFingerprint"]:
                    raise WebError("SOURCE_HASH_MISMATCH", 409)
                if run["restoration"]["status"] == "complete":
                    raise WebError("RESTORATION_ALREADY_COMPLETE", 409)
                if (
                    run["restoration"]["status"] in ("unknown_outcome", "failed")
                    and not body.retryInterrupted
                ):
                    raise WebError("EXPLICIT_RETRY_REQUIRED", 409)
                run["restoration"].update(
                    status="running", attempt=run["restoration"]["attempt"] + 1
                )
            elif run["captureStatus"] == "complete":
                raise WebError("OCR_ALREADY_COMPLETE", 409)
            run.update(
                revision=run["revision"] + 1,
                job={"type": kind, "status": "running", "errorCode": None},
            )
            self.store.save(db, "run", run)
            self.store.claim(db, scope, key, signature, identity)
        self.executor.submit(self.execute, identity, kind, body.retryFailed)
        return identity

    def execute(self, identity, kind, retry_failed):
        context = None
        try:
            with self.store.transaction() as db:
                run = self.store.get(db, identity, "run")
                sub = self.store.get(db, run["submissionId"], "submission")
            if kind == "ocr":
                paths = [self.store.path(page["path"]) for page in sub["pages"]]
                if any(
                    digest(p.read_bytes()) != page["sha256"]
                    for p, page in zip(paths, sub["pages"])
                ):
                    raise WebError("IMAGE_HASH_MISMATCH", 409)
                output = self.store.path(f"runs/{identity}/capture")
                self.capture(
                    paths,
                    document_id=sub["id"],
                    output_dir=output,
                    ocr_url=os.environ.get("HUNYUAN_OCR_API_URL", ""),
                    api_key=os.environ.get("HUNYUAN_OCR_API_TOKEN", ""),
                    resume=output.exists(),
                    retry_failed=retry_failed,
                )
                progress = validate_progress(
                    json.loads((output / "exam-progress.json").read_bytes())
                )
                run.update(
                    captureStatus=progress["status"], captureRunId=progress["run_id"]
                )
                if progress["status"] == "complete":
                    run["sourceFingerprint"] = self.sources(run)
            else:
                if self.sources(run) != run["sourceFingerprint"]:
                    raise WebError("SOURCE_HASH_MISMATCH", 409)
                self._require_correction_config()
                context = self.store.path(
                    f"runs/{identity}/restoration/attempt-{run['restoration']['attempt']:04d}"
                )
                target = context / "restoration.json"
                # Module claims its own NEW context directory before the provider boundary.
                self.restore(
                    self.store.path(f"runs/{identity}/capture/exam-input.json"),
                    target,
                    context_dir=context,
                )
                raw = target.read_bytes()
                result = json.loads(raw)
                validate_restoration(result)
                if self.sources(run) != run["sourceFingerprint"]:
                    raise WebError("SOURCE_HASH_MISMATCH", 409)
                run["restoration"].update(
                    status="complete",
                    result=result,
                    sha256=digest(raw),
                    path=str(target.relative_to(self.store.root)),
                )
            run["job"].update(status="complete", errorCode=None)
        except Exception as exc:
            if isinstance(exc, CorrectionConfigError):
                code = "CORRECTION_NOT_CONFIGURED"
            elif isinstance(exc, WebError):
                code = exc.code
            else:
                code = "STAGE_FAILED"
            run["job"].update(status="failed", errorCode=code)
            if kind == "restoration":
                pre_request_error = code == "CORRECTION_NOT_CONFIGURED" or (
                    isinstance(exc, WebError) and (context is None or not context.exists())
                )
                run["restoration"]["status"] = "failed" if pre_request_error else "unknown_outcome"
        next_restore = (
            kind == "ocr" and run.get("autoRestore")
            and run["job"]["status"] == "complete"
            and run["captureStatus"] == "complete"
            and run["restoration"]["status"] == "not_started"
        )
        with self.store.transaction() as db:
            if next_restore:
                # Persist the next stage before leaving the current worker. Restart
                # reconciliation treats an interrupted provider boundary conservatively.
                run["restoration"].update(status="running", attempt=run["restoration"]["attempt"] + 1)
                run["job"] = {"type": "restoration", "status": "running", "errorCode": None}
            run["revision"] += 1
            self.store.save(db, "run", run)
            sub = self.store.get(db, run["submissionId"], "submission")
            sub["status"] = (
                "OCR_PROCESSING" if next_restore else
                "OCR_NEEDS_REVIEW" if run["captureStatus"] == "complete" else "OCR_PARTIAL"
            )
            sub["revision"] += 1
            self.store.save(db, "submission", sub)
        if next_restore:
            self.execute(identity, "restoration", False)

    def router(self):
        router = APIRouter()

        @router.post("/api/v1/submissions/{submission_id}/ocr-runs", status_code=202)
        def start(
            submission_id: str,
            body: RunInput,
            idempotency_key: str = Header("", alias="Idempotency-Key"),
        ):
            try:
                identity = self.start(submission_id, body, idempotency_key)
            except ValueError:
                raise WebError("OCR_NOT_CONFIGURED", 503) from None
            return {"runId": identity, "pollUrl": f"/api/v1/ocr-runs/{identity}"}

        @router.get("/api/v1/ocr-runs/{identity}")
        def view(identity: str):
            return self.view(identity)

        @router.post("/api/v1/ocr-runs/{identity}/resumes", status_code=202)
        def resume(
            identity: str,
            body: RunInput,
            idempotency_key: str = Header("", alias="Idempotency-Key"),
        ):
            return {"runId": self.continue_run(identity, body, idempotency_key, "ocr")}

        @router.post("/api/v1/ocr-runs/{identity}/restorations", status_code=202)
        def restore(
            identity: str,
            body: RunInput,
            idempotency_key: str = Header("", alias="Idempotency-Key"),
        ):
            return {
                "runId": self.continue_run(
                    identity, body, idempotency_key, "restoration"
                )
            }

        return router
