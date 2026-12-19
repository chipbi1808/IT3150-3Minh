"""Real subprocess kill/restart recovery and explicit retry tests (U07)."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

from fastapi.testclient import TestClient

from src.web_api.app import create_app
from tests.test_web_documents import services
from tests.test_web_submissions import upload


def test_explicit_retry_requires_confirmation_for_unknown_and_logs_attempt(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKFLOW_AUTOMATION_ENABLED", "1")
    capture, restore, provider = services(monkeypatch)
    attempts = {"count": 0}

    def flaky_restore(manifest, target, **kwargs):
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise RuntimeError("PROVIDER_TIMEOUT")
        return restore(manifest, target, **kwargs)

    with TestClient(create_app(tmp_path, capture=capture, restore=flaky_restore)) as client:
        sub = upload(client).json()
        resp = client.post(
            f"/api/v1/submissions/{sub['id']}/processing-workflows",
            json={"revision": sub["revision"]},
            headers={"Idempotency-Key": "retry-1"},
        )
        assert resp.status_code == 202
        wf_id = resp.json()["workflowId"]
        poll_url = resp.json()["pollUrl"]
        for _ in range(300):
            wf = client.get(poll_url).json()
            if wf["status"] not in ("queued", "running"):
                break
            time.sleep(0.02)
        assert wf["status"] == "unknown_outcome"

        # Retry without retryUnknown=True must be rejected
        denied = client.post(
            f"/api/v1/workflows/{wf_id}/retry",
            json={"retryUnknown": False},
            headers={"Idempotency-Key": "retry-deny"},
        )
        assert denied.status_code == 409
        assert denied.json()["error"]["code"] == "EXPLICIT_RETRY_REQUIRED"

        # Explicit retry succeeds and records attemptLog without re-running OCR
        retried = client.post(
            f"/api/v1/workflows/{wf_id}/retry",
            json={"retryUnknown": True},
            headers={"Idempotency-Key": "retry-allow"},
        )
        assert retried.status_code == 200
        assert len(retried.json()["attemptLog"]) >= 1

        for _ in range(300):
            wf_after = client.get(poll_url).json()
            if wf_after["status"] not in ("queued", "running"):
                break
            time.sleep(0.02)
        assert wf_after["status"] == "needs_review"
        assert provider.calls == 1


def test_real_sigkill_during_dispatch_produces_unknown_outcome_and_does_not_replay(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKFLOW_AUTOMATION_ENABLED", "1")
    monkeypatch.setenv("HUNYUAN_OCR_API_URL", "https://example.test/ocr")
    monkeypatch.setenv("HUNYUAN_OCR_API_TOKEN", "test-token")

    marker = tmp_path / "restore_dispatched.flag"
    data_dir = tmp_path / "data"
    data_dir.mkdir()

    # Pre-seed submission via a quick client
    capture, restore, _provider = services(monkeypatch)
    with TestClient(create_app(data_dir, capture=capture, restore=restore)) as client:
        sub = upload(client).json()

    worker_script = tmp_path / "crash_worker.py"
    worker_script.write_text(
        f"""
import os, sys, time
from pathlib import Path
sys.path.insert(0, {repr(str(Path(__file__).resolve().parents[1]))})
os.environ["HUNYUAN_OCR_API_URL"] = "https://example.test/ocr"
os.environ["HUNYUAN_OCR_API_TOKEN"] = "test-token"
os.environ["WORKFLOW_AUTOMATION_ENABLED"] = "1"
from src.web_api.app import create_app
from src.exam_pipeline.pipeline import capture_local
from tests.test_capture_progress import ScriptedSession
from tests.test_correction_notebooks import ocr_response
from fastapi.testclient import TestClient

def fake_capture(paths, **kwargs):
    session = ScriptedSession([ocr_response("Trang 1.") for _ in paths])
    return capture_local(paths, **kwargs, session=session)

def hanging_restore(manifest, target, **kwargs):
    Path({repr(str(marker))}).write_text("dispatched", encoding="utf-8")
    time.sleep(30)

with TestClient(create_app({repr(str(data_dir))}, capture=fake_capture, restore=hanging_restore)) as client:
    r = client.post(
        "/api/v1/submissions/{sub['id']}/processing-workflows",
        json={{"revision": {sub['revision']}}},
        headers={{"Idempotency-Key": "kill-test"}},
    )
    assert r.status_code == 202
    Path({repr(str(tmp_path / 'wf_id.txt'))}).write_text(r.json()["workflowId"], encoding="utf-8")
    while True:
        time.sleep(0.1)
""",
        encoding="utf-8",
    )

    proc = subprocess.Popen([sys.executable, str(worker_script)])
    try:
        for _ in range(200):
            if marker.exists():
                break
            time.sleep(0.05)
        assert marker.exists(), "child process never reached restoration provider boundary"
        os.kill(proc.pid, signal.SIGKILL)
        proc.wait(timeout=5)
    finally:
        if proc.poll() is None:
            proc.kill()

    wf_id = (tmp_path / "wf_id.txt").read_text(encoding="utf-8").strip()

    # Restart on the exact same data_dir with a counting restore stub; must NOT auto-replay!
    replayed = {"calls": 0}

    def counted_restore(manifest, target, **kwargs):
        replayed["calls"] += 1
        return restore(manifest, target, **kwargs)

    with TestClient(create_app(data_dir, capture=capture, restore=counted_restore)) as client:
        for _ in range(20):
            wf = client.get(f"/api/v1/workflows/{wf_id}").json()
            if wf["status"] == "unknown_outcome":
                break
            time.sleep(0.05)
        assert wf["status"] == "unknown_outcome"
        assert replayed["calls"] == 0

        # Explicit retry recovers cleanly without re-running OCR
        retried = client.post(
            f"/api/v1/workflows/{wf_id}/retry",
            json={"retryUnknown": True},
            headers={"Idempotency-Key": "after-kill-retry"},
        )
        assert retried.status_code == 200
        for _ in range(200):
            wf2 = client.get(f"/api/v1/workflows/{wf_id}").json()
            if wf2["status"] not in ("queued", "running"):
                break
            time.sleep(0.05)
        assert wf2["status"] == "needs_review"
        assert replayed["calls"] == 1


def _seed_failed_workflow(store, wf_id, sub_id, *, status="failed", error_code="OCR_PARTIAL", revision=1):
    with store.transaction() as db:
        workflow = {
            "id": wf_id,
            "examId": "exam-demo",
            "submissionId": sub_id,
            "submissionRevision": 1,
            "batchId": None,
            "stages": ["ocr", "restoration"],
            "currentStage": "ocr",
            "status": status,
            "revision": revision,
            "runId": None,
            "inputFingerprint": None,
            "errorCode": error_code,
            "attemptLog": [{"attempt": 1, "stage": "ocr", "status": status, "errorCode": error_code}],
        }
        store.save(db, "processing-workflow", workflow)
    return workflow


def test_retry_rejects_when_queue_is_full_and_preserves_state(tmp_path, monkeypatch):
    from src.web_api.store import Store

    monkeypatch.setenv("WORKFLOW_AUTOMATION_ENABLED", "1")
    monkeypatch.setenv("WORKFLOW_DISPATCH_PAUSED", "1")
    with TestClient(create_app(tmp_path)) as client:
        sub = upload(client).json()
        store = Store(tmp_path)
        before = _seed_failed_workflow(store, "wf-full-retry", sub["id"], status="failed", revision=2)
        with store.transaction() as db:
            for index in range(200):
                store.save(
                    db,
                    "processing-workflow",
                    {"id": f"active-{index}", "status": "queued", "submissionId": f"other-{index}"},
                )

        resp = client.post(
            f"/api/v1/workflows/{before['id']}/retry",
            json={"revision": before["revision"]},
            headers={"Idempotency-Key": "retry-when-full"},
        )
        assert resp.status_code == 409
        assert resp.json()["error"]["code"] == "WORKFLOW_QUEUE_FULL"

        after = client.get(f"/api/v1/workflows/{before['id']}").json()
        assert after["status"] == before["status"]
        assert after["revision"] == before["revision"]
        assert after["attemptLog"] == before["attemptLog"]


def test_retry_rejects_old_workflow_when_submission_has_active_workflow(tmp_path, monkeypatch):
    from src.web_api.store import Store

    monkeypatch.setenv("WORKFLOW_AUTOMATION_ENABLED", "1")
    monkeypatch.setenv("WORKFLOW_DISPATCH_PAUSED", "1")
    with TestClient(create_app(tmp_path)) as client:
        sub = upload(client).json()
        store = Store(tmp_path)
        old_wf = _seed_failed_workflow(store, "wf-old-failed", sub["id"], status="failed", revision=3)
        active = client.post(
            f"/api/v1/submissions/{sub['id']}/processing-workflows",
            json={"revision": sub["revision"]},
            headers={"Idempotency-Key": "new-active"},
        )
        assert active.status_code == 202

        resp = client.post(
            f"/api/v1/workflows/{old_wf['id']}/retry",
            json={"revision": old_wf["revision"]},
            headers={"Idempotency-Key": "retry-old-with-active"},
        )
        assert resp.status_code == 409
        assert resp.json()["error"]["code"] == "WORKFLOW_ALREADY_ACTIVE"

        after = client.get(f"/api/v1/workflows/{old_wf['id']}").json()
        assert after["status"] == old_wf["status"]
        assert after["revision"] == old_wf["revision"]
        assert after["attemptLog"] == old_wf["attemptLog"]


def test_concurrent_retries_respect_last_queue_slot_and_idempotent_replay(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from src.web_api.store import Store

    monkeypatch.setenv("WORKFLOW_AUTOMATION_ENABLED", "1")
    monkeypatch.setenv("WORKFLOW_DISPATCH_PAUSED", "1")
    with TestClient(create_app(tmp_path)) as client:
        store = Store(tmp_path)
        wf_a = _seed_failed_workflow(store, "wf-race-a", "sub-race-a", status="failed", revision=1)
        wf_b = _seed_failed_workflow(store, "wf-race-b", "sub-race-b", status="failed", revision=1)
        with store.transaction() as db:
            for index in range(199):
                store.save(
                    db,
                    "processing-workflow",
                    {"id": f"slot-{index}", "status": "paused" if index == 0 else "queued", "submissionId": f"s-{index}"},
                )

        def do_retry(item):
            wf_id, rev, key = item
            return client.post(
                f"/api/v1/workflows/{wf_id}/retry",
                json={"revision": rev},
                headers={"Idempotency-Key": key},
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(
                pool.map(
                    do_retry,
                    [
                        (wf_a["id"], wf_a["revision"], "race-key-a"),
                        (wf_b["id"], wf_b["revision"], "race-key-b"),
                    ],
                )
            )

        codes = [r.status_code for r in responses]
        assert sorted(codes) == [200, 409]
        winner_resp = next(r for r in responses if r.status_code == 200)
        loser_resp = next(r for r in responses if r.status_code == 409)
        assert loser_resp.json()["error"]["code"] == "WORKFLOW_QUEUE_FULL"

        winner_id = winner_resp.json()["id"]
        winner_key = "race-key-a" if winner_id == wf_a["id"] else "race-key-b"
        winner_rev = wf_a["revision"] if winner_id == wf_a["id"] else wf_b["revision"]
        loser_before = wf_b if winner_id == wf_a["id"] else wf_a

        loser_after = client.get(f"/api/v1/workflows/{loser_before['id']}").json()
        assert loser_after["status"] == loser_before["status"]
        assert loser_after["revision"] == loser_before["revision"]
        assert loser_after["attemptLog"] == loser_before["attemptLog"]

        # Replaying the winning retry idempotency key when queue is now at 200 must return the prior success
        replay = client.post(
            f"/api/v1/workflows/{winner_id}/retry",
            json={"revision": winner_rev},
            headers={"Idempotency-Key": winner_key},
        )
        assert replay.status_code == 200
        assert replay.json()["revision"] == winner_resp.json()["revision"]
        assert replay.json()["attemptLog"] == winner_resp.json()["attemptLog"]
