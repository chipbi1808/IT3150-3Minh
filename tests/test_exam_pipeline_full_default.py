"""Default whole-exam correction preserves resume, lineage and paid-call intent."""

import pytest

from src.contracts.io import read_json
from src.exam_pipeline.pipeline import run_exam
from src.llm_correction.client import CorrectionError
from tests.test_capture_progress import ScriptedSession
from tests.test_correction_notebooks import ocr_response
from tests.test_exam_pipeline import images_at
from tests.test_llm_full_document import DocumentClient


def start(root, client):
    return run_exam(images_at(root/'images'), document_id='exam', output_dir=root/'run',
                    ocr_url='https://example.test/ocr', api_key='test', client=client,
                    session=ScriptedSession([ocr_response('nhiệm'), ocr_response('vụ dân chủ.')]))


def resume(root, client=None, **kwargs):
    return run_exam(images_at(root/'images'), document_id='exam', output_dir=root/'run',
                    ocr_url='', api_key='', client=client, session=ScriptedSession([]), resume=True, **kwargs)


def test_new_runs_use_one_full_context_call_and_resume_offline(tmp_path, monkeypatch):
    client = DocumentClient({'markdown': 'nhiệm vụ dân chủ.', 'review': []})
    first = start(tmp_path, client)
    assert first['correction']['mode'] == 'full-document'
    assert first['exit_code'] == 2 and len(client.calls) == 1
    run = tmp_path/'run'
    assert read_json(run/'corrected.json')['mode'] == 'full_document'
    assert (run/'document.md').read_text() == 'nhiệm vụ dân chủ.'
    assert (run/'correction-context/attempt-0001/request.json').exists()
    monkeypatch.delenv('DEEPSEEK_API_KEY', raising=False)
    before = {p: p.read_bytes() for p in run.rglob('*') if p.is_file()}
    second = resume(tmp_path)
    assert second == first
    assert all(p.read_bytes() == b for p,b in before.items())


def test_interrupted_full_call_requires_retry_and_keeps_a_new_attempt_context(tmp_path):
    class Interrupt(DocumentClient):
        def complete_json(self, messages): raise KeyboardInterrupt
    with pytest.raises(KeyboardInterrupt): start(tmp_path, Interrupt(None))
    client = DocumentClient({'markdown': 'nhiệm vụ dân chủ.', 'review': []})
    with pytest.raises(RuntimeError, match='retry-correction'): resume(tmp_path, client)
    assert client.calls == []
    report = resume(tmp_path, client, retry_correction=True)
    assert report['exit_code'] == 2 and len(client.calls) == 1
    assert (tmp_path/'run/correction-context/attempt-0001/request.json').exists()
    assert (tmp_path/'run/correction-context/attempt-0002/request.json').exists()


def test_published_full_json_is_adopted_after_interruption_without_another_call(tmp_path, monkeypatch):
    from src.exam_pipeline import pipeline
    real = pipeline.run_full_correction
    def interrupt(*args, **kwargs): real(*args, **kwargs); raise KeyboardInterrupt
    monkeypatch.setattr(pipeline, 'run_full_correction', interrupt)
    with pytest.raises(KeyboardInterrupt):
        start(tmp_path, DocumentClient({'markdown': 'nhiệm vụ dân chủ.', 'review': []}))
    monkeypatch.setattr(pipeline, 'run_full_correction', real)
    client = DocumentClient(None)
    assert resume(tmp_path, client)['exit_code'] == 2
    assert client.calls == []


@pytest.mark.parametrize('artifact', ['request', 'corrected', 'source', 'markdown', 'mode', 'model'])
def test_full_resume_rejects_tampering_or_mode_switch_without_api(tmp_path, artifact):
    start(tmp_path, DocumentClient({'markdown': 'nhiệm vụ dân chủ.', 'review': []}))
    root = tmp_path/'run'
    if artifact == 'request': (root/'correction-context/attempt-0001/request.json').write_text('{}')
    elif artifact == 'corrected': (root/'corrected.json').write_text('{}')
    elif artifact == 'source': (root/'ocr/page-0001.json').write_text('{}')
    elif artifact == 'markdown': (root/'document.md').write_text('khác')
    elif artifact == 'model':
        from src.contracts.io import write_json
        summary=read_json(root/'run-summary.json'); summary['correction'].pop('model')
        write_json(root/'run-summary.json',summary)
    client = DocumentClient(None)
    with pytest.raises((ValueError, OSError)):
        resume(tmp_path, client, **({'correction_mode': 'spans'} if artifact == 'mode' else {}))
    assert client.calls == []


def test_provider_failure_stays_incomplete_without_exporting_a_fake_success(tmp_path):
    with pytest.raises(CorrectionError, match='HTTP_429'):
        start(tmp_path, DocumentClient(CorrectionError('HTTP_429')))
    assert read_json(tmp_path/'run/run-summary.json')['correction']['status'] == 'in_progress'
    assert not (tmp_path/'run/document.md').exists()


def test_runner_cli_defaults_to_full_document_over_real_provider_boundary(tmp_path, monkeypatch):
    import json
    import requests
    from src.exam_pipeline.__main__ import main
    from src.llm_correction.client import ENDPOINT
    from tests.test_deepseek_correction_client import response
    calls = []
    def post(self, url, **kwargs):
        calls.append((url,kwargs))
        if url == ENDPOINT:
            context = json.loads(kwargs['json']['messages'][1]['content'])
            assert context['page_indices'] == [1,2]
            assert kwargs['json']['max_tokens'] == 8192
            return response(json.dumps({'markdown': 'Bản toàn bài.', 'review': []}))
        return ocr_response('Nguồn OCR.')
    monkeypatch.setattr(requests.Session, 'post', post)
    monkeypatch.setenv('DEEPSEEK_API_KEY','test')
    monkeypatch.setenv('HUNYUAN_OCR_API_TOKEN','test')
    monkeypatch.setenv('HUNYUAN_OCR_API_URL','https://example.test/ocr')
    paths=images_at(tmp_path/'images')
    assert main(['--images', *map(str,paths), '--document-id','exam','--output-dir',str(tmp_path/'run')]) == 2
    assert len(calls) == 3
    assert (tmp_path/'run/document.md').read_text() == 'Bản toàn bài.'


def test_legacy_summary_without_mode_resumes_with_legacy_correction(tmp_path):
    from tests.test_exam_pipeline import run_at
    from tests.test_llm_correction_pipeline import SpellingClient
    from src.contracts.io import write_json
    run_at(tmp_path, session=ScriptedSession([ocr_response('Một.'), ocr_response('Hai.')]),
           client=SpellingClient(), correction_mode='spans')
    path = tmp_path/'run/run-summary.json'
    saved = read_json(path); saved['correction'].pop('mode'); write_json(path,saved)
    assert resume(tmp_path)['exit_code'] == 2
    assert (tmp_path/'run/document.md').read_text() == 'Một.\n\nHai.'
