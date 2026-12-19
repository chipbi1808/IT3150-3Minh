"""Durable draft API: optimistic concurrency, isolation and lifecycle."""
import json

from fastapi.testclient import TestClient

from src.web_api.app import create_app
from tests.test_web_submissions import png


def create_exam(client, key):
    response = client.post('/api/v1/exams', json={'title': key, 'subject': 'Toán', 'maxScore': 10, 'passingScore': 5}, headers={'Idempotency-Key': key})
    assert response.status_code == 201
    return response.json()['id']


def create_submission(client, exam_id):
    response = client.post('/api/v1/submissions', data={'metadata': json.dumps({'examId': exam_id, 'studentId': '001', 'studentName': 'A'})}, files=[('images', ('page.png', png(), 'image/png'))], headers={'Idempotency-Key': 'submission-' + exam_id})
    assert response.status_code == 201
    return response.json()['id']


def test_preparation_draft_replay_conflict_and_restart(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        exam_id = create_exam(client, 'exam-drafts')
        url = f'/api/v1/exams/{exam_id}/preparation-draft'
        assert client.get(url).json()['revision'] == 0
        body = {'revision': 0, 'data': {'examText': 'Câu 1: Giải $x=2$', 'answerText': 'x=2'}, 'base': {}}
        saved = client.put(url, json=body, headers={'Idempotency-Key': 'draft-first'})
        assert saved.status_code == 200
        assert saved.json()['revision'] == 1
        assert client.put(url, json=body, headers={'Idempotency-Key': 'draft-first'}).json() == saved.json()
        assert client.put(url, json=body, headers={'Idempotency-Key': 'draft-other'}).status_code == 409
        changed = {**body, 'data': {'examText': 'Khác'}}
        assert client.put(url, json=changed, headers={'Idempotency-Key': 'draft-first'}).status_code == 422
    with TestClient(create_app(tmp_path)) as client:
        assert client.get(url).json()['data']['examText'] == 'Câu 1: Giải $x=2$'
        assert client.get('/api/v1/exams/missing/preparation-draft').status_code == 404
        assert client.delete(f'/api/v1/exams/{exam_id}').status_code == 200
        with client.app.state.store.transaction() as db:
            assert not client.app.state.store.list(db, 'preparation-draft')


def test_submission_draft_is_scoped_and_does_not_publish(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        exam_id = create_exam(client, 'exam-review-drafts')
        sub_id = create_submission(client, exam_id)
        url = f'/api/v1/submissions/{sub_id}/review-draft'
        body = {'revision': 0, 'data': {'markdown': 'Bài đang sửa', 'questions': []}, 'base': {'snapshotId': None}}
        response = client.put(url, json=body, headers={'Idempotency-Key': 'review-draft-1'})
        assert response.status_code == 200
        assert client.get(url).json()['data'] == body['data']
        sub = client.get(f'/api/v1/submissions/{sub_id}').json()
        assert sub['currentDocumentSnapshotId'] is None
        assert sub.get('currentAnswerSetRevisionId') is None
        assert client.get('/api/v1/submissions/missing/review-draft').status_code == 404
        assert client.delete(f'/api/v1/exams/{exam_id}').status_code == 200
        with client.app.state.store.transaction() as db:
            assert not client.app.state.store.list(db, 'review-draft')


def test_text_and_mapping_drafts_are_independent_and_cleaned_up(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        exam_id = create_exam(client, 'independent-drafts')
        sub_id = create_submission(client, exam_id)
        base = f'/api/v1/submissions/{sub_id}'
        text = {'revision': 0, 'data': {'markdown': 'Bản chỉnh sửa'}, 'base': {'runId': 'run-1'}}
        mapping = {'revision': 0, 'data': {'mapping': []}, 'base': {}}
        assert client.put(base + '/review-text-draft', json=text, headers={'Idempotency-Key': 'text'}).status_code == 200
        assert client.put(base + '/review-draft', json=mapping, headers={'Idempotency-Key': 'mapping'}).status_code == 200
        assert client.get(base + '/review-text-draft').json()['data'] == text['data']
        assert client.get(base + '/review-draft').json()['data'] == mapping['data']
        assert client.delete(f'/api/v1/exams/{exam_id}').status_code == 200
        with client.app.state.store.transaction() as db:
            assert not client.app.state.store.list(db, 'review-text-draft')


def test_review_draft_with_changed_text_blocks_old_score_finalization(tmp_path):
    from tests.test_web_grade_reviews import create_run, review_body, save_review, finalize
    from tests.test_web_grading_runs import grading_demo

    with grading_demo(tmp_path) as (client, _provider, sub, mapping, snapshot, retrievals):
        run = create_run(client, sub, mapping, snapshot, retrievals)
        review = save_review(client, sub, run, review_body(sub, run), 'draft-guard-review')
        assert review.status_code == 201
        response = client.put(f"/api/v1/submissions/{sub['id']}/review-draft", headers={'Idempotency-Key': 'draft-guard-save'}, json={'revision': 0, 'data': {'markdown': 'Văn bản đã chỉnh sửa chưa duyệt'}, 'base': {'snapshotId': sub['currentDocumentSnapshotId']}})
        assert response.status_code == 200
        assert finalize(client, sub, run, review.json(), 'draft-guard-finalize').status_code == 409
        assert client.get(f"/api/v1/submissions/{sub['id']}/grade-finalizations").json()['data'] == []


def test_separate_text_draft_blocks_old_score_even_with_mapping_draft(tmp_path):
    from tests.test_web_grade_reviews import create_run, review_body, save_review, finalize
    from tests.test_web_grading_runs import grading_demo

    with grading_demo(tmp_path) as (client, _provider, sub, mapping, snapshot, retrievals):
        run = create_run(client, sub, mapping, snapshot, retrievals)
        review = save_review(client, sub, run, review_body(sub, run), 'text-review')
        assert review.status_code == 201
        base = f"/api/v1/submissions/{sub['id']}"
        assert client.put(base + '/review-text-draft', headers={'Idempotency-Key': 'text-new'}, json={
            'revision': 0, 'data': {'markdown': 'Bản sửa chưa duyệt'}, 'base': {}}).status_code == 200
        assert client.put(base + '/review-draft', headers={'Idempotency-Key': 'mapping-new'}, json={
            'revision': 0, 'data': {'mapping': [], 'dirty': False}, 'base': {}}).status_code == 200
        assert finalize(client, sub, run, review.json(), 'text-finalize').status_code == 409


def test_only_current_text_and_mapping_drafts_block_finalization(tmp_path):
    from tests.test_web_grade_reviews import create_run, review_body, save_review, finalize
    from tests.test_web_grading_runs import grading_demo

    with grading_demo(tmp_path) as (client, _provider, sub, mapping, snapshot, retrievals):
        run = create_run(client, sub, mapping, snapshot, retrievals)
        review = save_review(client, sub, run, review_body(sub, run), 'history-review')
        assert review.status_code == 201
        base = f"/api/v1/submissions/{sub['id']}"
        store = client.app.state.store
        with store.transaction() as db:
            doc = store.get(db, sub['currentDocumentSnapshotId'], 'document')
            approved_text = store.path(doc['path']).read_text(encoding='utf-8')
        for kind, old, current in [
            ('review-text-draft', {'markdown': 'Bản cũ chưa duyệt'}, {'markdown': approved_text}),
            ('review-draft', {'snapshotId': sub['currentDocumentSnapshotId'],
                'answerSetRevision': sub['currentAnswerSetRevisionId'], 'mapping': [], 'dirty': True},
             {'snapshotId': sub['currentDocumentSnapshotId'],
                'answerSetRevision': sub['currentAnswerSetRevisionId'], 'mapping': [], 'dirty': False}),
        ]:
            for revision, data in enumerate((old, current)):
                response = client.put(f'{base}/{kind}', headers={'Idempotency-Key': f'{kind}-{revision}'},
                    json={'revision': revision, 'data': data, 'base': {}})
                assert response.status_code == 200
        assert finalize(client, sub, run, review.json(), 'history-finalize').status_code == 201


def test_concurrent_preparation_draft_updates_preserve_one_winner(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    with TestClient(create_app(tmp_path)) as client:
        exam_id = create_exam(client, 'draft-race')
        url = f'/api/v1/exams/{exam_id}/preparation-draft'
        barrier = Barrier(2)
        def update(index):
            barrier.wait()
            return client.put(url, json={'revision': 0, 'data': {'examText': str(index)}, 'base': {}}, headers={'Idempotency-Key': f'race-{index}'})
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(update, (1, 2)))
        assert sorted(result.status_code for result in results) == [200, 409]
        saved = client.get(url).json()
        assert saved['revision'] == 1
        assert saved['data']['examText'] in ('1', '2')


def test_unsaved_mapping_blocks_finalization_of_old_mapping(tmp_path):
    from tests.test_web_grade_reviews import create_run, review_body, save_review, finalize
    from tests.test_web_grading_runs import grading_demo

    with grading_demo(tmp_path) as (client, _provider, sub, mapping, snapshot, retrievals):
        run = create_run(client, sub, mapping, snapshot, retrievals)
        review = save_review(client, sub, run, review_body(sub, run), 'mapping-guard-review')
        assert review.status_code == 201
        result = client.put(f"/api/v1/submissions/{sub['id']}/review-draft", headers={'Idempotency-Key': 'mapping-guard-draft'}, json={
            'revision': 0, 'base': {}, 'data': {'snapshotId': sub['currentDocumentSnapshotId'],
                'answerSetRevision': sub['currentAnswerSetRevisionId'], 'mapping': [{'questionId': 'q1', 'spans': []}]}})
        assert result.status_code == 200
        assert finalize(client, sub, run, review.json(), 'mapping-guard-finalize').status_code == 409


def test_draft_base_hashes_detect_stale_and_delete_resets(tmp_path):
    from tests.test_web_grading_runs import grading_demo

    with grading_demo(tmp_path) as (client, _provider, sub, mapping, snapshot, _retrievals):
        base = f"/api/v1/submissions/{sub['id']}"
        put = client.put(
            base + '/review-draft',
            headers={'Idempotency-Key': 'base-check-1'},
            json={
                'revision': 0,
                'data': {'mapping': [{'questionId': 'q1', 'spans': []}], 'dirty': True},
                'base': {
                    'documentSnapshotId': 'other-snapshot',
                    'documentContentHash': '0' * 64,
                    'rubricRevisionId': 'other-rubric',
                },
            },
        )
        assert put.status_code == 200
        got = client.get(base + '/review-draft').json()
        assert got['base']['documentSnapshotId'] == 'other-snapshot'
        assert got['baseStale'] is True
        assert 'DOCUMENT_SNAPSHOT_CHANGED' in got['staleReasons']
        assert 'RUBRIC_CHANGED' in got['staleReasons']

        deleted = client.delete(base + '/review-draft')
        assert deleted.status_code == 200
        assert client.get(base + '/review-draft').json()['revision'] == 0


def test_drafts_feature_flag_blocks_new_puts_but_allows_reads(tmp_path, monkeypatch):
    with TestClient(create_app(tmp_path)) as client:
        exam_id = create_exam(client, 'draft-flag')
        url = f'/api/v1/exams/{exam_id}/preparation-draft'
        body = {'revision': 0, 'data': {'examText': 'Câu 1: Test'}, 'base': {}}
        assert client.put(url, json=body, headers={'Idempotency-Key': 'flag-1'}).status_code == 200

        monkeypatch.setenv('WORKFLOW_DRAFTS_ENABLED', '0')
        blocked = client.put(
            url,
            json={'revision': 1, 'data': {'examText': 'Câu 1: Updated'}, 'base': {}},
            headers={'Idempotency-Key': 'flag-2'},
        )
        assert blocked.status_code == 503
        assert blocked.json()['error']['code'] == 'FEATURE_DISABLED'
        assert client.get(url).json()['data']['examText'] == 'Câu 1: Test'
