import time
from fastapi.testclient import TestClient
from src.web_api.app import create_app
from tests.test_web_documents import services
from tests.test_web_submissions import upload


def test_dispatcher_processes_queued_submission_in_background(tmp_path, monkeypatch):
    monkeypatch.setenv('WORKFLOW_AUTOMATION_ENABLED', '1')
    capture, restore, provider = services(monkeypatch)
    with TestClient(create_app(tmp_path, capture=capture, restore=restore)) as client:
        sub = upload(client).json()
        response = client.post(f"/api/v1/submissions/{sub['id']}/processing-workflows", json={'revision': sub['revision']}, headers={'Idempotency-Key': 'work-1'})
        assert response.status_code == 202
        for _ in range(300):
            workflow = client.get(response.json()['pollUrl']).json()
            if workflow['status'] not in ('queued', 'running'):
                break
            time.sleep(.02)
        assert workflow['status'] == 'needs_review', workflow
        assert provider.calls == 1
        run = client.get('/api/v1/ocr-runs/' + workflow['runId']).json()
        assert run['restoration']['status'] == 'complete'


def test_dispatch_resumes_existing_run_and_does_not_repeat_unknown(tmp_path):
    from src.web_api.store import Store
    from src.web_api.workflow_dispatch import WorkflowDispatcher

    class Jobs:
        def start(self, *args):
            raise AssertionError('an existing run must never be dispatched again')

    store = Store(tmp_path)
    with store.transaction() as db:
        store.save(db, 'processing-workflow', {'id': 'flow', 'status': 'running', 'runId': 'run', 'submissionId': 'sub', 'submissionRevision': 1})
        store.save(db, 'run', {'id': 'run', 'job': {'status': 'interrupted', 'errorCode': 'UNKNOWN'}, 'restoration': {'status': 'unknown_outcome'}})
    dispatcher = WorkflowDispatcher(store, Jobs())
    dispatcher.step()
    dispatcher.step()
    with store.transaction() as db:
        flow = store.get(db, 'flow', 'processing-workflow')
    assert flow['status'] == 'unknown_outcome'
    assert flow['runId'] == 'run'


def test_dispatch_uses_oldest_queue_entry(tmp_path):
    from src.web_api.store import Store
    from src.web_api.workflow_dispatch import WorkflowDispatcher

    class Jobs:
        def __init__(self): self.calls = []
        def start(self, submission, body, key):
            self.calls.append(submission)
            return 'run'

    store = Store(tmp_path)
    with store.transaction() as db:
        for identity in ('old', 'new'):
            store.save(db, 'processing-workflow', {'id': identity, 'status': 'queued', 'runId': None, 'submissionId': identity, 'submissionRevision': 1})
        store.save(db, 'run', {'id': 'run', 'job': {'status': 'running'}, 'restoration': {'status': 'not_started'}})
    jobs = Jobs()
    dispatcher = WorkflowDispatcher(store, jobs)
    dispatcher.step()
    dispatcher.step()
    assert jobs.calls == ['old']


def test_interrupted_ocr_is_reported_unknown_and_not_replayed(tmp_path):
    from src.web_api.store import Store
    from src.web_api.workflow_dispatch import WorkflowDispatcher

    class Jobs:
        def start(self, *args):
            raise AssertionError('interrupted OCR requires an explicit retry')

    store = Store(tmp_path)
    with store.transaction() as db:
        store.save(db, 'processing-workflow', {'id': 'flow', 'status': 'running', 'runId': 'run', 'submissionId': 'sub', 'submissionRevision': 1})
        store.save(db, 'run', {'id': 'run', 'job': {'status': 'interrupted', 'errorCode': 'PROCESS_INTERRUPTED'}, 'restoration': {'status': 'not_started'}})
    WorkflowDispatcher(store, Jobs()).step()
    with store.transaction() as db:
        assert store.get(db, 'flow', 'processing-workflow')['status'] == 'unknown_outcome'


def test_shared_config_error_pauses_stage_and_manual_ocr_does_not_deadlock(tmp_path, monkeypatch):
    monkeypatch.setenv('WORKFLOW_AUTOMATION_ENABLED', '1')
    monkeypatch.delenv('HUNYUAN_OCR_API_URL', raising=False)
    monkeypatch.delenv('HUNYUAN_OCR_API_TOKEN', raising=False)
    capture, restore, _provider = services(monkeypatch)
    # Remove OCR env vars set by services() to simulate missing shared OCR configuration.
    monkeypatch.delenv('HUNYUAN_OCR_API_URL', raising=False)
    monkeypatch.delenv('HUNYUAN_OCR_API_TOKEN', raising=False)
    with TestClient(create_app(tmp_path, capture=capture, restore=restore)) as client:
        import json
        from tests.test_web_submissions import png
        def post_sub(sid):
            return client.post(
                "/api/v1/submissions",
                headers={"Idempotency-Key": f"sub-{sid}"},
                data={"metadata": json.dumps({"examId": "exam-demo", "studentId": sid, "studentName": f"SV {sid}"})},
                files=[("images", ("p.png", png(), "image/png"))],
            ).json()
        s1 = post_sub('001')
        s2 = post_sub('002')
        w1 = client.post(
            f"/api/v1/submissions/{s1['id']}/processing-workflows",
            json={'revision': s1['revision']},
            headers={'Idempotency-Key': 'cfg-1'},
        ).json()
        w2 = client.post(
            f"/api/v1/submissions/{s2['id']}/processing-workflows",
            json={'revision': s2['revision']},
            headers={'Idempotency-Key': 'cfg-2'},
        ).json()
        for _ in range(150):
            d1 = client.get(w1['pollUrl']).json()
            if d1['status'] == 'failed':
                break
            time.sleep(0.02)
        assert d1['status'] == 'failed'
        assert d1['errorCode'] == 'OCR_NOT_CONFIGURED'
        # Second item must remain queued (stage paused) instead of spamming failed requests.
        time.sleep(0.1)
        d2 = client.get(w2['pollUrl']).json()
        assert d2['status'] == 'queued'
        # Manual OCR API remains consistent and non-deadlocking.
        assert client.post(
            f"/api/v1/submissions/{s2['id']}/ocr-runs",
            json={'revision': s2['revision']},
            headers={'Idempotency-Key': 'manual-1'},
        ).status_code == 503


def _post_submission(client, sid):
    import json
    from tests.test_web_submissions import png

    return client.post(
        "/api/v1/submissions",
        headers={"Idempotency-Key": f"sub-cfg-{sid}"},
        data={"metadata": json.dumps({"examId": "exam-demo", "studentId": sid, "studentName": f"SV {sid}"})},
        files=[("images", ("p.png", png(), "image/png"))],
    ).json()


def test_missing_llm_config_fails_before_ocr_and_pauses_dependent_workflows(tmp_path, monkeypatch):
    from src.exam_pipeline.pipeline import capture_local
    from tests.test_capture_progress import ScriptedSession
    from tests.test_correction_notebooks import ocr_response

    monkeypatch.setenv("WORKFLOW_AUTOMATION_ENABLED", "1")
    monkeypatch.setenv("HUNYUAN_OCR_API_URL", "https://example.test/ocr")
    monkeypatch.setenv("HUNYUAN_OCR_API_TOKEN", "test")
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)

    ocr_calls = {"count": 0}

    def counted_capture(paths, **kwargs):
        ocr_calls["count"] += 1
        session = ScriptedSession([ocr_response("Trang 1.") for _ in paths])
        return capture_local(paths, **kwargs, session=session)

    with TestClient(create_app(tmp_path, capture=counted_capture)) as client:
        s1 = _post_submission(client, "llm-1")
        s2 = _post_submission(client, "llm-2")
        w1 = client.post(
            f"/api/v1/submissions/{s1['id']}/processing-workflows",
            json={"revision": s1["revision"]},
            headers={"Idempotency-Key": "llm-wf-1"},
        ).json()
        w2 = client.post(
            f"/api/v1/submissions/{s2['id']}/processing-workflows",
            json={"revision": s2["revision"]},
            headers={"Idempotency-Key": "llm-wf-2"},
        ).json()

        for _ in range(150):
            d1 = client.get(w1["pollUrl"]).json()
            if d1["status"] not in ("queued", "running"):
                break
            time.sleep(0.02)

        assert d1["status"] == "failed"
        assert d1["errorCode"] == "CORRECTION_NOT_CONFIGURED"
        assert ocr_calls["count"] == 0

        time.sleep(0.1)
        d2 = client.get(w2["pollUrl"]).json()
        assert d2["status"] == "queued"
        assert ocr_calls["count"] == 0

        manual_auto = client.post(
            f"/api/v1/submissions/{s2['id']}/ocr-runs",
            json={"revision": s2["revision"], "autoRestore": True},
            headers={"Idempotency-Key": "manual-auto-no-llm"},
        )
        assert manual_auto.status_code == 503
        assert manual_auto.json()["error"]["code"] == "CORRECTION_NOT_CONFIGURED"
        assert ocr_calls["count"] == 0


def test_background_restoration_config_error_pauses_dispatcher_and_retry_reuses_ocr(tmp_path, monkeypatch):
    from src.exam_pipeline.pipeline import capture_local
    from src.llm_correction.client import DeepSeekClient
    from tests.test_capture_progress import ScriptedSession
    from tests.test_correction_notebooks import ocr_response

    monkeypatch.setenv("WORKFLOW_AUTOMATION_ENABLED", "1")
    monkeypatch.setenv("HUNYUAN_OCR_API_URL", "https://example.test/ocr")
    monkeypatch.setenv("HUNYUAN_OCR_API_TOKEN", "test")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "initial-key")

    ocr_calls = {"count": 0}
    llm_calls = {"count": 0}

    def capture_then_drop_key(paths, **kwargs):
        ocr_calls["count"] += 1
        if ocr_calls["count"] == 1:
            monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
        session = ScriptedSession([ocr_response("Trang 1.") for _ in paths])
        return capture_local(paths, **kwargs, session=session)

    def fake_complete_json(self, messages, *, deadline=None):
        llm_calls["count"] += 1
        return {"markdown": "## Trang 1\nNội dung đã hiệu chỉnh.", "review": []}

    monkeypatch.setattr(DeepSeekClient, "complete_json", fake_complete_json)

    with TestClient(create_app(tmp_path, capture=capture_then_drop_key)) as client:
        s1 = _post_submission(client, "bg-1")
        s2 = _post_submission(client, "bg-2")
        w1 = client.post(
            f"/api/v1/submissions/{s1['id']}/processing-workflows",
            json={"revision": s1["revision"]},
            headers={"Idempotency-Key": "bg-wf-1"},
        ).json()
        w2 = client.post(
            f"/api/v1/submissions/{s2['id']}/processing-workflows",
            json={"revision": s2["revision"]},
            headers={"Idempotency-Key": "bg-wf-2"},
        ).json()

        for _ in range(200):
            d1 = client.get(w1["pollUrl"]).json()
            if d1["status"] not in ("queued", "running"):
                break
            time.sleep(0.02)

        assert d1["status"] == "failed"
        assert d1["errorCode"] == "CORRECTION_NOT_CONFIGURED"
        assert ocr_calls["count"] == 1
        assert llm_calls["count"] == 0

        run1 = client.get(f"/api/v1/ocr-runs/{d1['runId']}").json()
        assert run1["captureStatus"] == "complete"
        assert run1["restoration"]["status"] == "failed"
        assert run1["job"]["errorCode"] == "CORRECTION_NOT_CONFIGURED"

        time.sleep(0.15)
        d2 = client.get(w2["pollUrl"]).json()
        assert d2["status"] == "queued"
        assert ocr_calls["count"] == 1

        # Fix config and retry w1 without retryUnknown: must reuse completed OCR and unblock w2
        monkeypatch.setenv("DEEPSEEK_API_KEY", "restored-key")
        retried = client.post(
            f"/api/v1/workflows/{d1['id']}/retry",
            json={"revision": d1["revision"]},
            headers={"Idempotency-Key": "bg-retry-1"},
        )
        assert retried.status_code == 200

        for _ in range(200):
            final1 = client.get(w1["pollUrl"]).json()
            final2 = client.get(w2["pollUrl"]).json()
            if final1["status"] not in ("queued", "running") and final2["status"] not in ("queued", "running"):
                break
            time.sleep(0.02)

        assert final1["status"] == "needs_review"
        assert final2["status"] == "needs_review"
        assert ocr_calls["count"] == 2
        assert llm_calls["count"] == 2


def test_timeout_after_llm_request_remains_unknown_outcome(tmp_path, monkeypatch):
    from src.exam_pipeline.pipeline import capture_local
    from src.llm_correction.client import CorrectionError, DeepSeekClient
    from tests.test_capture_progress import ScriptedSession
    from tests.test_correction_notebooks import ocr_response

    monkeypatch.setenv("WORKFLOW_AUTOMATION_ENABLED", "1")
    monkeypatch.setenv("HUNYUAN_OCR_API_URL", "https://example.test/ocr")
    monkeypatch.setenv("HUNYUAN_OCR_API_TOKEN", "test")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "valid-key")

    ocr_calls = {"count": 0}
    llm_calls = {"count": 0}

    def counted_capture(paths, **kwargs):
        ocr_calls["count"] += 1
        session = ScriptedSession([ocr_response("Trang 1.") for _ in paths])
        return capture_local(paths, **kwargs, session=session)

    def flaky_complete_json(self, messages, *, deadline=None):
        llm_calls["count"] += 1
        if llm_calls["count"] == 1:
            raise CorrectionError("NETWORK_ERROR")
        return {"markdown": "## Trang 1\nNội dung sau retry.", "review": []}

    monkeypatch.setattr(DeepSeekClient, "complete_json", flaky_complete_json)

    with TestClient(create_app(tmp_path, capture=counted_capture)) as client:
        s1 = _post_submission(client, "timeout-1")
        w1 = client.post(
            f"/api/v1/submissions/{s1['id']}/processing-workflows",
            json={"revision": s1["revision"]},
            headers={"Idempotency-Key": "timeout-wf-1"},
        ).json()

        for _ in range(200):
            d1 = client.get(w1["pollUrl"]).json()
            if d1["status"] not in ("queued", "running"):
                break
            time.sleep(0.02)

        assert d1["status"] == "unknown_outcome"
        assert ocr_calls["count"] == 1
        assert llm_calls["count"] == 1

        denied = client.post(
            f"/api/v1/workflows/{d1['id']}/retry",
            json={"revision": d1["revision"], "retryUnknown": False},
            headers={"Idempotency-Key": "timeout-deny"},
        )
        assert denied.status_code == 409
        assert denied.json()["error"]["code"] == "EXPLICIT_RETRY_REQUIRED"

        allowed = client.post(
            f"/api/v1/workflows/{d1['id']}/retry",
            json={"revision": d1["revision"], "retryUnknown": True},
            headers={"Idempotency-Key": "timeout-allow"},
        )
        assert allowed.status_code == 200

        for _ in range(200):
            final = client.get(w1["pollUrl"]).json()
            if final["status"] not in ("queued", "running"):
                break
            time.sleep(0.02)

        assert final["status"] == "needs_review"
        assert ocr_calls["count"] == 1
        assert llm_calls["count"] == 2
