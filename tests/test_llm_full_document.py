"""Full-document mode uses two raw sources, including cross-page context."""

from copy import deepcopy

import pytest

from src.contracts.io import read_json, write_json
from tests.test_llm_correction_sources import exam_with_svtr
from tests.test_llm_correction_inputs import make_exam
from src.llm_correction.client import CorrectionError, DeepSeekClient
from tests.test_deepseek_correction_client import FakeSession, response


class DocumentClient:
    model = 'injected-test'
    def __init__(self, result):
        self.result, self.calls = result, []
    def complete_json(self, messages):
        self.calls.append(deepcopy(messages))
        if isinstance(self.result, Exception): raise self.result
        return deepcopy(self.result)


def test_sources_include_all_pages_and_guard_skipped_lines_in_global_order(tmp_path):
    from src.llm_correction.full_document import build_sources
    path = exam_with_svtr(tmp_path, ('các nhiệm vụ dân tộc và nhiệm', '+ vụ clán chủ. $x=2$'),
                         ('các nhiệm vụ dân tộc và nhiệm', 'vụ dân chủ. x=2'))
    manifest = read_json(path); manifest['pages'].reverse(); write_json(path, manifest)
    before = {p: p.read_bytes() for p in tmp_path.glob('*.json')}
    payload, original = build_sources(path)
    assert payload['page_indices'] == [1, 2]
    assert payload['hunyuan_markdown'].index('nhiệm') < payload['hunyuan_markdown'].index('+ vụ clán')
    assert '+ vụ clán chủ. $x=2$' in payload['hunyuan_markdown']
    assert 'vụ dân chủ. x=2' in payload['svtr_markdown']
    assert original == 'các nhiệm vụ dân tộc và nhiệm\n+ vụ clán chủ. $x=2$'
    assert all(p.read_bytes() == data for p, data in before.items())


def test_missing_svtr_is_explicit_and_never_silently_replaced_with_hunyuan(tmp_path):
    from src.llm_correction.full_document import build_sources
    path = make_exam(tmp_path, ('Nội dung độc nhất.',))
    payload, _ = build_sources(path)
    assert 'Nội dung độc nhất.' in payload['hunyuan_markdown']
    assert 'Nội dung độc nhất.' not in payload['svtr_markdown']
    assert 'KHÔNG CÓ SVTR' in payload['svtr_markdown']


def test_source_read_is_shared_with_existing_loader(tmp_path, monkeypatch):
    from src.llm_correction.full_document import build_sources
    from src.llm_correction import inputs
    path = exam_with_svtr(tmp_path)
    paths = []
    original_read = inputs.read_json
    def tracked_read(p):
        paths.append(str(p)); return original_read(p)
    monkeypatch.setattr(inputs, 'read_json', tracked_read)
    build_sources(path)
    assert len([p for p in paths if p.endswith('image-1.json')]) == 1


def test_one_request_restores_cross_page_context_and_writes_separate_artifacts(tmp_path):
    from src.llm_correction.full_document import run_full_document
    path = exam_with_svtr(tmp_path, ('các nhiệm vụ dân tộc và nhiệm', '+ vụ clán chủ. $x=2$'),
                         ('các nhiệm vụ dân tộc và nhiệm', 'vụ dân chủ. x=2'))
    client = DocumentClient({'markdown': 'các nhiệm vụ dân tộc và nhiệm vụ dân chủ. $x=2$', 'review': []})
    output = tmp_path/'full'
    result = run_full_document(path, output, client=client)
    assert len(client.calls) == 1
    assert 'hunyuan_markdown' in client.calls[0][1]['content'] and 'svtr_markdown' in client.calls[0][1]['content']
    assert result['mode'] == 'full_document' and result['status'] == 'review_required'
    assert result['checks'] == {'number_sequence_preserved': True, 'formula_spans_preserved': True}
    assert (output/'document.md').read_text() == client.result['markdown']
    assert (output/'hunyuan.md').exists() and (output/'svtr.md').exists()
    assert read_json(output/'restoration.json') == result
    assert read_json(output/'request.json')['messages'] == client.calls[0]


def test_number_and_formula_changes_are_reported_instead_of_hidden(tmp_path):
    from src.llm_correction.full_document import run_full_document
    path = make_exam(tmp_path, ('Câu 2. Tính $x=2$.',))
    result = run_full_document(path, tmp_path/'full', client=DocumentClient({
        'markdown': 'Câu 2. Tính $x=3$.', 'review': []}))
    assert result['checks'] == {'number_sequence_preserved': False, 'formula_spans_preserved': False}
    assert result['warnings'] == ['NUMBERS_CHANGED', 'FORMULAS_CHANGED']
    assert result['status'] == 'review_required'


@pytest.mark.parametrize('result', [
    {'markdown': '', 'review': []}, {'markdown': 'x'},
    {'markdown': 'x', 'review': [], 'extra': True},
    {'markdown': 'x', 'review': [{'page': 3, 'text': 'x', 'reason': 'unclear'}]},
    {'markdown': 'x', 'review': [{'page': True, 'text': 'x', 'reason': 'unclear'}]},
    {'markdown': 'x', 'review': [{'page': 1, 'text': 'x', 'reason': ''}]},
])
def test_invalid_model_result_does_not_publish_a_final_document(tmp_path, result):
    from src.llm_correction.full_document import run_full_document
    path = make_exam(tmp_path, ('Nội dung.',))
    with pytest.raises(CorrectionError, match='INVALID_RESPONSE'):
        run_full_document(path, tmp_path/'full', client=DocumentClient(result))
    assert not (tmp_path/'full/document.md').exists()
    assert not (tmp_path/'full/restoration.json').exists()
    assert (tmp_path/'full/request.json').exists()


def test_existing_directory_and_oversized_input_fail_before_provider_call(tmp_path):
    from src.llm_correction.full_document import run_full_document
    path = make_exam(tmp_path, ('Nội dung.',))
    client = DocumentClient({'markdown': 'Nội dung.', 'review': []})
    with pytest.raises(FileExistsError): run_full_document(path, tmp_path, client=client)
    with pytest.raises(ValueError): run_full_document(path, tmp_path/'full', client=client, max_input_chars=10)
    assert client.calls == []


def test_provider_failure_is_not_retried_or_written_as_markdown(tmp_path):
    from src.llm_correction.full_document import run_full_document
    path = make_exam(tmp_path, ('Nội dung.',))
    client = DocumentClient(CorrectionError('NETWORK_ERROR'))
    with pytest.raises(CorrectionError, match='NETWORK_ERROR'):
        run_full_document(path, tmp_path/'full', client=client)
    assert len(client.calls) == 1
    assert not (tmp_path/'full/document.md').exists()


def test_cli_uses_real_transport_and_keeps_review_outside_markdown(tmp_path, monkeypatch, capsys):
    from src.llm_correction import full_document
    path = make_exam(tmp_path, ('Nội dung.',))
    import json
    value = {'markdown': 'Nội dung.', 'review': [{'page': 1, 'text': 'Nội dung', 'reason': 'Cần xem ảnh'}]}
    client = DeepSeekClient(api_key='test', session=FakeSession(response(json.dumps(value))))
    monkeypatch.setattr(full_document, 'DeepSeekClient', lambda **kwargs: client)
    assert full_document.main(['--input', str(path), '--output-dir', str(tmp_path/'full')]) == 2
    assert read_json(tmp_path/'full/restoration.json')['review'] == value['review']
    assert (tmp_path/'full/document.md').read_text() == 'Nội dung.'
    assert 'test-key' not in capsys.readouterr().out
