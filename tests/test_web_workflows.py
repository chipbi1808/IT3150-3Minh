"""Admission for the durable, bounded processing queue."""
from fastapi.testclient import TestClient
from src.web_api.app import create_app
from tests.test_web_submissions import upload


def test_workflow_admission_is_durable_and_idempotent(tmp_path, monkeypatch):
    monkeypatch.setenv('WORKFLOW_AUTOMATION_ENABLED', '1')
    monkeypatch.setenv('WORKFLOW_DISPATCH_PAUSED', '1')
    with TestClient(create_app(tmp_path)) as client:
        sub = upload(client).json()
        url = f"/api/v1/submissions/{sub['id']}/processing-workflows"
        body = {'revision': sub['revision']}
        first = client.post(url, json=body, headers={'Idempotency-Key': 'queue-one'})
        assert first.status_code == 202
        identity = first.json()['workflowId']
        assert client.post(url, json=body, headers={'Idempotency-Key': 'queue-one'}).json()['workflowId'] == identity
        assert client.post(url, json=body, headers={'Idempotency-Key': 'queue-two'}).status_code == 409
        assert client.get(f'/api/v1/workflows/{identity}').json()['status'] == 'queued'
    with TestClient(create_app(tmp_path)) as client:
        assert client.get(f'/api/v1/workflows/{identity}').json()['status'] == 'queued'
        assert client.delete('/api/v1/exams/exam-demo').status_code == 200
        assert client.get(f'/api/v1/workflows/{identity}').status_code == 404


def test_workflow_admission_is_disabled_by_default(tmp_path, monkeypatch):
    monkeypatch.delenv('WORKFLOW_AUTOMATION_ENABLED', raising=False)
    with TestClient(create_app(tmp_path)) as client:
        sub = upload(client).json()
        response = client.post(f"/api/v1/submissions/{sub['id']}/processing-workflows", json={'revision': sub['revision']}, headers={'Idempotency-Key': 'disabled'})
        assert response.status_code == 503


def test_concurrent_admission_allows_only_one_active_workflow(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    monkeypatch.setenv('WORKFLOW_AUTOMATION_ENABLED', '1')
    monkeypatch.setenv('WORKFLOW_DISPATCH_PAUSED', '1')
    with TestClient(create_app(tmp_path)) as client:
        sub = upload(client).json()
        url = f"/api/v1/submissions/{sub['id']}/processing-workflows"
        def enqueue(index):
            return client.post(url, json={'revision': sub['revision']}, headers={'Idempotency-Key': f'concurrent-{index}'}).status_code
        with ThreadPoolExecutor(max_workers=8) as pool:
            statuses = list(pool.map(enqueue, range(8)))
        assert statuses.count(202) == 1
        assert statuses.count(409) == 7


def test_full_queue_rejects_new_admission_without_writing(tmp_path, monkeypatch):
    from src.web_api.store import Store
    monkeypatch.setenv('WORKFLOW_AUTOMATION_ENABLED', '1')
    monkeypatch.setenv('WORKFLOW_DISPATCH_PAUSED', '1')
    with TestClient(create_app(tmp_path)) as client:
        sub = upload(client).json()
        store = Store(tmp_path)
        with store.transaction() as db:
            for index in range(200):
                store.save(db, 'processing-workflow', {'id': f'queued-{index}', 'status': 'queued', 'submissionId': f'other-{index}'})
        response = client.post(f"/api/v1/submissions/{sub['id']}/processing-workflows", json={'revision': sub['revision']}, headers={'Idempotency-Key': 'full'})
        assert response.status_code == 409
        assert response.json()['error']['code'] == 'WORKFLOW_QUEUE_FULL'
        with store.transaction() as db:
            assert len(store.list(db, 'processing-workflow')) == 200


def test_admission_rejects_stale_revision_and_key_reuse(tmp_path, monkeypatch):
    monkeypatch.setenv('WORKFLOW_AUTOMATION_ENABLED', '1')
    monkeypatch.setenv('WORKFLOW_DISPATCH_PAUSED', '1')
    with TestClient(create_app(tmp_path)) as client:
        sub = upload(client).json()
        url = f"/api/v1/submissions/{sub['id']}/processing-workflows"
        headers = {'Idempotency-Key': 'same-intent'}
        assert client.post(url, json={'revision': sub['revision'] + 1}, headers=headers).status_code == 409
        first = client.post(url, json={'revision': sub['revision']}, headers=headers)
        assert first.status_code == 202
        reused = client.post(url, json={'revision': sub['revision'] + 1}, headers=headers)
        assert reused.status_code == 422
        assert reused.json()['error']['code'] == 'IDEMPOTENCY_KEY_REUSED'


def test_pending_workflow_can_pause_resume_and_cancel(tmp_path, monkeypatch):
    monkeypatch.setenv('WORKFLOW_AUTOMATION_ENABLED', '1')
    monkeypatch.setenv('WORKFLOW_DISPATCH_PAUSED', '1')
    with TestClient(create_app(tmp_path)) as client:
        sub = upload(client).json()
        url = f"/api/v1/submissions/{sub['id']}/processing-workflows"
        created = client.post(url, json={'revision': sub['revision']}, headers={'Idempotency-Key': 'controls'}).json()
        flow = created['pollUrl']
        assert client.post(flow + '/pause').json()['status'] == 'paused'
        assert client.post(url, json={'revision': sub['revision']}, headers={'Idempotency-Key': 'duplicate'}).status_code == 409
        assert client.post(flow + '/resume').json()['status'] == 'queued'
        assert client.post(flow + '/cancel').json()['status'] == 'cancelled'
        assert client.post(flow + '/resume').status_code == 409
        assert client.post(url, json={'revision': sub['revision']}, headers={'Idempotency-Key': 'new'}).status_code == 202


def test_running_workflow_cannot_be_cancelled_as_if_provider_stopped(tmp_path, monkeypatch):
    from src.web_api.store import Store
    monkeypatch.setenv('WORKFLOW_AUTOMATION_ENABLED', '1')
    monkeypatch.setenv('WORKFLOW_DISPATCH_PAUSED', '1')
    with TestClient(create_app(tmp_path)) as client:
        sub = upload(client).json()
        url = f"/api/v1/submissions/{sub['id']}/processing-workflows"
        flow = client.post(url, json={'revision': sub['revision']}, headers={'Idempotency-Key': 'running'}).json()['pollUrl']
        store = Store(tmp_path)
        with store.transaction() as db:
            item = store.get(db, flow.rsplit('/', 1)[1], 'processing-workflow')
            item['status'] = 'running'
            store.save(db, 'processing-workflow', item)
        assert client.post(flow + '/cancel').status_code == 409
        assert client.post(flow + '/pause').status_code == 409
