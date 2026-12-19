"""Single-owner coordinator for durable queues across stages (U05)."""
import logging
from threading import Event, Thread

from .store import WebError
from .workflow_freshness import processing_workflow_stale_reason
from .workflow_processing import advance_processing_workflow

logger = logging.getLogger(__name__)

SHARED_CONFIG_ERRORS = {
    "OCR_NOT_CONFIGURED",
    "CORRECTION_NOT_CONFIGURED",
    "LLM_NOT_CONFIGURED",
    "GRADING_NOT_CONFIGURED",
}


class WorkflowDispatcher:
    def __init__(self, store, jobs, *, grading_runner=None, preparation_runner=None):
        self.store = store
        self.jobs = jobs
        self.grading_runner = grading_runner
        self.preparation_runner = preparation_runner
        self.stop_event = Event()
        self.thread = Thread(target=self.loop, name="workflow-dispatch", daemon=True)
        self.paused_stages: dict[str, str] = {}
        self._last_queue_kind = ""
        setattr(store, "_dispatcher", self)

    def clear_paused_stage(self, stage: str):
        self.paused_stages.pop(stage, None)

    def _stage_for_config_error(self, error: str | None) -> str | None:
        if error == "OCR_NOT_CONFIGURED":
            return "ocr"
        if error in ("CORRECTION_NOT_CONFIGURED", "LLM_NOT_CONFIGURED"):
            return "restoration"
        if error == "GRADING_NOT_CONFIGURED":
            return "grading"
        if error in SHARED_CONFIG_ERRORS:
            return "ocr"
        return None

    def _workflow_depends_on_paused_stage(self, db, item) -> bool:
        stages = set(item.get("stages") or ["ocr", "restoration"])
        run_id = item.get("runId")
        if run_id:
            try:
                run = self.store.get(db, run_id, "run")
                if run.get("captureStatus") == "complete":
                    stages.discard("ocr")
            except WebError:
                pass
        return any(stage in self.paused_stages for stage in stages)

    def start(self):
        self.thread.start()

    def close(self):
        self.stop_event.set()
        self.thread.join()

    def loop(self):
        while not self.stop_event.wait(0.25):
            try:
                self.step()
            except Exception:
                logger.exception("Workflow dispatcher could not advance the queue")

    def _pick_processing(self, db):
        active = [
            item for item in self.store.list(db, "processing-workflow")
            if item["status"] in ("queued", "running")
        ]
        if not active:
            return None
        # Never re-dispatch a running workflow without inspecting its existing run;
        # otherwise pick oldest queued item.
        running = next((value for value in active if value["status"] == "running"), None)
        if running is not None:
            return running
        for item in reversed(active):
            stale_reason = processing_workflow_stale_reason(self.store, db, item)
            if stale_reason:
                item["status"] = "cancelled" if stale_reason == "WORKFLOW_CANCELLED" else "stale"
                item["errorCode"] = stale_reason if stale_reason != "WORKFLOW_CANCELLED" else None
                self.store.save(db, "processing-workflow", item)
                continue
            if self._workflow_depends_on_paused_stage(db, item):
                continue
            item["status"] = "running"
            self.store.save(db, "processing-workflow", item)
            return item
        return None

    def step(self):
        processing_id = None
        existing_run_state = None
        with self.store.transaction() as db:
            # Respect manual jobs already running on the single executor.
            manual_busy = False
            if hasattr(self.jobs, "busy"):
                try:
                    self.jobs.busy(db)
                except WebError:
                    manual_busy = True

            # Reconcile any processing-workflow already pointing at a completed/interrupted run
            # even if another job is busy.
            for item in self.store.list(db, "processing-workflow"):
                if item["status"] == "running" and item.get("runId"):
                    try:
                        run = self.store.get(db, item["runId"], "run")
                    except WebError:
                        continue
                    if run["job"]["status"] != "running":
                        existing_run_state = (item["id"], run)
                        break

            if existing_run_state is None and not manual_busy:
                picked = self._pick_processing(db)
                if picked is not None:
                    processing_id = picked["id"]

        if existing_run_state is not None:
            wf_id, run = existing_run_state
            if run["restoration"]["status"] == "complete":
                state, error = "needs_review", None
            elif run["restoration"]["status"] == "unknown_outcome" or run["job"]["status"] == "interrupted":
                state, error = "unknown_outcome", run["job"].get("errorCode")
            else:
                state, error = "failed", run["job"].get("errorCode") or "OCR_PARTIAL"
            with self.store.transaction() as db:
                current = self.store.get(db, wf_id, "processing-workflow")
                if current["status"] == "cancelled":
                    return
                stale_reason = processing_workflow_stale_reason(self.store, db, current)
                if stale_reason:
                    current["status"] = "stale"
                    current["errorCode"] = stale_reason
                else:
                    current["status"] = state
                    current["errorCode"] = error
                    paused_stage = self._stage_for_config_error(error)
                    if paused_stage is not None:
                        self.paused_stages[paused_stage] = error
                self.store.save(db, "processing-workflow", current)
            return

        if processing_id is not None:
            error = advance_processing_workflow(self.store, self.jobs, processing_id)
            paused_stage = self._stage_for_config_error(error)
            if paused_stage is not None:
                self.paused_stages[paused_stage] = error
            return

        if self.grading_runner is not None:
            self.grading_runner()
        if self.preparation_runner is not None:
            self.preparation_runner()
