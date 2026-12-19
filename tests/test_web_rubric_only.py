"""No-RAG grading through finalization must never construct a knowledge base."""
from contextlib import contextmanager

from fastapi.testclient import TestClient
import pytest

from rag_tests.support import FakeLLM, default_response
from src.grading.adapter import GradingAdapter
from src.grading.config import GradingConfig
from src.grading.grader import Grader
from src.grading.llm import StructuredLLM
from src.llm_correction.client import CorrectionError
from src.web_api.app import create_app
from tests.test_web_answer_sets import publish_rubric, seed_approved_document
from tests.test_web_retrieval import rubric_questions, save_answer_set, upload_material
from tests.test_web_grading_runs import settled_grading
from tests.test_web_grade_reviews import review_body, save_review, finalize


def set_mode(client, mode):
    exam = client.get('/api/v1/exams/exam-demo').json()
    return client.put('/api/v1/exams/exam-demo/grading-mode', json={
        'revisionNumber': exam['revisionNumber'], 'gradingMode': mode,
    })


@contextmanager
def no_rag_demo(tmp_path, provider=None):
    provider = provider or FakeLLM()
    config = GradingConfig(model='no-rag-test', api_key=None, max_calls=10,
                           llm_cache_dir=tmp_path / 'llm', rubric_cache_dir=tmp_path / 'rubric')

    def forbidden_kb():
        raise AssertionError('Rubric-only attempted to initialize KnowledgeBase')

    app = create_app(tmp_path, knowledge_base_factory=forbidden_kb,
                     grading_adapter_factory=lambda: GradingAdapter(Grader(StructuredLLM(config, llm=provider))))
    with TestClient(app) as client:
        assert set_mode(client, 'rubric_only').status_code == 200
        rubric_id = publish_rubric(client, questions=rubric_questions())
        text = ('Overfitting xảy ra khi sai số train thấp nhưng sai số test cao.\n'
                'PCA giảm chiều dữ liệu bằng cách chiếu lên các thành phần chính.')
        sub, doc, _ = seed_approved_document(app.state.store, markdown=text)
        mapping = save_answer_set(client, sub, doc, rubric_id, text, q2_no_answer=True)
        sub = client.get(f'/api/v1/submissions/{sub["id"]}').json()
        yield client, provider, sub, mapping


def start(client, sub, mapping, key='no-rag-grade', **extra):
    return client.post(f'/api/v1/submissions/{sub["id"]}/grading-runs',
                       headers={'Idempotency-Key': key}, json={
                           'revision': sub['revision'], 'answerSetRevisionId': mapping['id'], **extra,
                       })


def run_grade(client, sub, mapping):
    response = start(client, sub, mapping)
    assert response.status_code == 202, response.text
    return settled_grading(client, sub['id'], response.json()['gradingRunId'])


def test_legacy_mode_and_concurrent_configuration(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        exam = client.get('/api/v1/exams/exam-demo').json()
        assert exam['gradingMode'] == 'rag' and exam['gradingModeRevision'] == 0
        assert set_mode(client, 'rubric_only').json()['gradingModeRevision'] == 1
        stale = client.put('/api/v1/exams/exam-demo/grading-mode', json={
            'revisionNumber': exam['revisionNumber'], 'gradingMode': 'rag',
        })
        assert stale.status_code == 409
        assert set_mode(client, 'rubric_only').json()['gradingModeRevision'] == 1
        assert set_mode(client, 'other').status_code == 422


def test_no_rag_grade_review_finalize_and_restart_without_kb(tmp_path):
    with no_rag_demo(tmp_path) as (client, provider, sub, mapping):
        run = run_grade(client, sub, mapping)
        assert run['gradingMode'] == 'rubric_only'
        assert run['knowledgeSnapshotId'] is None and run['retrievalIds'] == {}
        assert run['status'] == 'complete' and not run['isStale']
        assert run['questions'][0]['status'] == 'complete'
        assert run['questions'][0]['result']['issues'] == []
        assert run['questions'][0]['result']['criteria'][0]['evidenceIds'] == []
        assert run['questions'][0]['result']['criteria'][0]['answerQuotes']
        assert run['questions'][1]['status'] == 'noAnswer'
        assert provider.count('GradingResult') == 1
        assert start(client, sub, mapping).json()['gradingRunId'] == run['id']
        # Sources are irrelevant to this mode, including sources added after grading.
        assert upload_material(client, 'exam-demo', 'unused.md', b'# Unused\nReference', 'unused').status_code == 201
        current = client.get(f'/api/v1/submissions/{sub["id"]}/grading-runs/{run["id"]}').json()
        assert not current['isStale']
        saved = save_review(client, sub, current, review_body(sub, current), 'no-rag-review')
        assert saved.status_code == 201, saved.text
        done = finalize(client, sub, current, saved.json(), 'no-rag-finalize')
        assert done.status_code == 201, done.text
        app = client.app
    with TestClient(app) as client:
        history = client.get(f'/api/v1/submissions/{sub["id"]}/grade-finalizations').json()
        assert history['data'][0]['gradingMode'] == 'rubric_only'
        assert history['data'][0]['isCurrent'] is True


def test_no_rag_forbids_retrieval_payload(tmp_path):
    with no_rag_demo(tmp_path) as (client, _, sub, mapping):
        response = start(client, sub, mapping, knowledgeSnapshotId='fake')
        assert response.status_code == 422
        assert response.json()['error']['code'] == 'RAG_INPUT_NOT_ALLOWED'


def test_mode_flip_back_still_blocks_old_run_review_and_finalization(tmp_path):
    with no_rag_demo(tmp_path) as (client, _, sub, mapping):
        run = run_grade(client, sub, mapping)
        saved = save_review(client, sub, run, review_body(sub, run), 'before-switch')
        assert saved.status_code == 201
        assert set_mode(client, 'rag').status_code == 200
        assert set_mode(client, 'rubric_only').status_code == 200
        latest = client.get(f'/api/v1/submissions/{sub["id"]}/grading-runs/{run["id"]}').json()
        assert latest['isStale']
        assert finalize(client, sub, latest, saved.json(), 'after-switch').status_code == 409
        assert save_review(client, sub, latest, review_body(sub, latest), 'new-review-after-switch').status_code == 409
        response = start(client, sub, mapping, key='new-mode-run')
        assert response.status_code == 202
        assert response.json()['gradingRunId'] != run['id']
        settled_grading(client, sub['id'], response.json()['gradingRunId'])


def test_no_rag_unknown_requires_explicit_retry(tmp_path):
    calls = []

    def responder(cls, args):
        calls.append(cls.__name__)
        if len(calls) == 1:
            raise CorrectionError('NETWORK_ERROR')
        return default_response(cls, args)

    with no_rag_demo(tmp_path, FakeLLM(responder)) as (client, _, sub, mapping):
        run = run_grade(client, sub, mapping)
        assert run['status'] == 'unknown_outcome'
        response = client.post(f'/api/v1/submissions/{sub["id"]}/grading-runs/{run["id"]}/retries',
                              headers={'Idempotency-Key': 'explicit-retry'},
                              json={'revision': sub['revision'], 'questionIds': ['q1', 'q2']})
        assert response.status_code == 202, response.text
        finished = settled_grading(client, sub['id'], run['id'])
        assert finished['status'] == 'complete' and not finished['isStale']
        assert len(calls) == 2


def test_no_rag_fake_evidence_is_still_rejected(tmp_path):
    def responder(cls, args):
        result = default_response(cls, args)
        result.criteria[0].evidence = ['invented-chunk']
        return result

    with no_rag_demo(tmp_path, FakeLLM(responder)) as (client, _, sub, mapping):
        run = run_grade(client, sub, mapping)
        assert run['questions'][0]['status'] == 'needs_review'
        assert any('not a retrieved chunk' in issue for issue in run['questions'][0]['result']['issues'])


@pytest.mark.parametrize('change', ['draft', 'document', 'mapping', 'rubric', 'model', 'prompt'])
def test_no_rag_input_changes_block_finalization(tmp_path, monkeypatch, change):
    with no_rag_demo(tmp_path) as (client, _, sub, mapping):
        run = run_grade(client, sub, mapping)
        saved = save_review(client, sub, run, review_body(sub, run), 'before-change')
        assert saved.status_code == 201
        store = client.app.state.store
        if change == 'rubric':
            publish_rubric(client, questions=rubric_questions(), key='republish')
        elif change == 'prompt':
            from src.web_api import grade_reviews
            monkeypatch.setattr(grade_reviews, '_prompt_hash', lambda mode='rag': 'changed')
        else:
            with store.transaction() as db:
                value = store.get(db, sub['id'], 'submission')
                if change == 'draft': value['hasUnpublishedChanges'] = True
                if change == 'document':
                    doc = store.get(db, value['currentDocumentSnapshotId'], 'document')
                    store.path(doc['path']).write_text('Changed approved bytes', encoding='utf-8')
                if change == 'mapping': value['currentAnswerSetRevisionId'] = None
                if change == 'model':
                    changed = store.get(db, run['id'], 'grading-run')
                    changed['gradingConfig']['model'] = 'different'
                    store.save(db, 'grading-run', changed)
                store.save(db, 'submission', value)
        assert finalize(client, sub, run, saved.json(), 'after-change').status_code == 409


def test_rag_mode_still_requires_retrieval_and_no_silent_fallback(tmp_path):
    with no_rag_demo(tmp_path) as (client, _, sub, mapping):
        assert set_mode(client, 'rag').status_code == 200
        response = start(client, sub, mapping)
        assert response.status_code == 422
        assert response.json()['error']['code'] == 'RAG_INPUT_REQUIRED'
