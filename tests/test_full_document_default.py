"""Default correction/export accepts full documents while spans remain explicit."""

from copy import deepcopy
import json

import pytest

from src.contracts.io import read_json
from src.document_export import render_markdown, export_document
from src.llm_correction.client import DeepSeekClient
from tests.test_deepseek_correction_client import FakeSession, response
from tests.test_llm_correction_inputs import make_exam
from tests.test_llm_full_document import DocumentClient


def test_file_correction_saves_context_and_exports_through_existing_renderer(tmp_path):
    from src.llm_correction.full_document import run_full_correction
    path = make_exam(tmp_path, ('Câu 1. Nội dung $x=2$.',))
    client = DocumentClient({'markdown': 'Câu 1. Nội dung $x=2$.', 'review': []})
    doc = run_full_correction(path, tmp_path/'corrected.json', client=client)
    assert read_json(tmp_path/'corrected.json') == doc
    assert doc['mode'] == 'full_document'
    assert (tmp_path/'corrected-context/request.json').exists()
    assert render_markdown(doc) == client.result['markdown'].encode()
    export_document(tmp_path/'corrected.json', tmp_path/'document.md')
    assert (tmp_path/'document.md').read_text() == client.result['markdown']


def test_standard_correction_cli_defaults_to_one_full_document_request(tmp_path, monkeypatch):
    import src.llm_correction.__main__ as cli
    path = make_exam(tmp_path, ('các nhiệm vụ và nhiệm', 'vụ dân chủ'))
    value = {'markdown': 'các nhiệm vụ và nhiệm vụ dân chủ', 'review': []}
    transport = FakeSession(response(json.dumps(value)))
    client = DeepSeekClient(api_key='test', session=transport)
    config = {}
    def make_client(**kwargs): config.update(kwargs); return client
    monkeypatch.setattr(cli, 'DeepSeekClient', make_client)
    assert cli.main(['--input', str(path), '--output', str(tmp_path/'corrected.json')]) == 2
    assert config['max_tokens'] == 8192 and config['timeout'] == (10, 180)
    assert len(transport.calls) == 1
    context = json.loads(transport.calls[0][1]['json']['messages'][1]['content'])
    assert context['page_indices'] == [1, 2]
    assert 'nhiệm' in context['hunyuan_markdown'] and 'vụ dân chủ' in context['hunyuan_markdown']
    assert read_json(tmp_path/'corrected.json')['mode'] == 'full_document'


@pytest.mark.parametrize('change', ['status', 'hash', 'checks', 'warnings', 'review', 'extra'])
def test_full_document_renderer_validates_its_separate_contract(tmp_path, change):
    from src.llm_correction.full_document import run_full_correction
    path = make_exam(tmp_path, ('Nội dung.',))
    doc = run_full_correction(path, tmp_path/'corrected.json', client=DocumentClient({'markdown': 'Nội dung.', 'review': []}))
    doc = deepcopy(doc)
    if change == 'status': doc['status'] = 'ok'
    elif change == 'hash': doc['request_sha256'] = 'invalid'
    elif change == 'checks': doc['checks']['number_sequence_preserved'] = 'yes'
    elif change == 'warnings': doc['warnings'] = ['NUMBERS_CHANGED']
    elif change == 'review': doc['review'] = [{'page': 5, 'text': 'x', 'reason': 'unknown'}]
    elif change == 'extra': doc['extra'] = True
    with pytest.raises(ValueError): render_markdown(doc)
