"""SVTR is read-only spelling evidence; preference depends on comparable lengths."""

from copy import deepcopy
import json

import pytest

from src.contracts.io import read_json, write_json
from src.llm_correction.pipeline import correct_exam, run_correction
from src.document_export import render_markdown
from tests.test_llm_correction_inputs import make_exam


@pytest.mark.parametrize('hunyuan,svtr,preferred,ratio', [
    ('abcdefghij', 'abcdefgh', 'svtr', .8),
    ('abcdefghij', 'abcdefg', 'hunyuan', .7),
    ('abcdefghij', 'abcdefghijkl', 'svtr', round(10/12, 4)),
    ('abcdefghij', 'abcdefghijklm', 'hunyuan', round(10/13, 4)),
    ('điện', 'điện', 'svtr', 1.0),
    ('a b\tc\nd', 'abcd', 'svtr', 1.0),
    ('', 'text', 'hunyuan', 0.0),
])
def test_source_preference_uses_symmetric_nfc_character_length(hunyuan, svtr, preferred, ratio):
    from src.llm_correction.sources import correction_sources
    line = {'label': 'text', 'hunyuan_content': hunyuan,
            'svtr': {'status': 'ok', 'text': svtr, 'confidence': .95}}
    before = deepcopy(line)
    result = correction_sources(line)
    assert result == {'hunyuan': hunyuan, 'svtr': svtr, 'preferred_source': preferred,
                      'char_length_ratio': ratio, 'svtr_confidence': .95}
    assert line == before


@pytest.mark.parametrize('label,prediction', [
    ('text', None), ('text', {'text': 'abc', 'status': 'failed'}),
    ('text', {'text': 'abc', 'status': 'skipped'}), ('text', {'text': ' ', 'status': 'ok'}),
    ('formula', {'text': 'abc', 'status': 'ok'}), ('unknown', {'text': 'abc', 'status': 'ok'}),
])
def test_missing_failed_or_non_text_svtr_does_not_become_evidence(label, prediction):
    from src.llm_correction.sources import correction_sources
    assert correction_sources({'label': label, 'hunyuan_content': 'text', 'svtr': prediction}) is None


def exam_with_svtr(root, originals=('cám ức, hoà bình.',), predictions=('cơm áo, hòa bình.',)):
    path = make_exam(root, originals)
    for index, text in enumerate(predictions, 1):
        source = root / f'image-{index}.json'
        doc = read_json(source)
        doc['pages'][0]['lines'][0]['svtr'] = {'text': text, 'confidence': .93,
                                              'status': 'ok', 'issues': []}
        write_json(source, doc)
    return path


class EvidenceClient:
    def __init__(self, edits=False):
        self.calls = []
        self.edits = edits
    def correct(self, records):
        self.calls.append(deepcopy(records))
        if not self.edits:
            return []
        replacements = {'cám': 'cơm', 'ức': 'áo'}
        return [{'span_id': span['span_id'], 'replacement': replacements[span['text']]}
                for record in records for span in record['spans'] if span['text'] in replacements]


def test_correction_receives_two_sources_but_retains_original_and_output_contract(tmp_path):
    manifest = exam_with_svtr(tmp_path)
    originals = {p: p.read_bytes() for p in tmp_path.glob('*.json')}
    client = EvidenceClient(edits=True)
    doc = run_correction(manifest, tmp_path / 'corrected.json', client=client)
    record = client.calls[0][0]
    assert record['text'] == 'cám ức, hoà bình.'
    assert record['ocr_sources'] == {'hunyuan': 'cám ức, hoà bình.', 'svtr': 'cơm áo, hòa bình.',
        'preferred_source': 'svtr', 'char_length_ratio': 1.0, 'svtr_confidence': .93}
    line = doc['pages'][0]['lines'][0]
    assert line['original'] == 'cám ức, hoà bình.' and line['content'] == 'cơm áo, hoà bình.'
    assert set(line) == {'line_id', 'reading_order', 'label', 'original', 'content', 'status'}
    assert render_markdown(doc) == 'cơm áo, hoà bình.'.encode()
    assert all(p.read_bytes() == data for p, data in originals.items())


def test_paragraph_and_partial_crop_prefer_hunyuan_and_do_not_shorten_output(tmp_path):
    original = 'Đảng cộng sản Đông Dương giữ vai trò lãnh đạo, nhân tố quyết định hàng đầu.'
    manifest = exam_with_svtr(tmp_path, (original,), ('nhân tố quyết định',))
    client = EvidenceClient()
    doc = correct_exam(manifest, client=client)
    assert client.calls[0][0]['ocr_sources']['preferred_source'] == 'hunyuan'
    assert doc['pages'][0]['lines'][0]['content'] == original


def test_sources_are_keyed_by_exam_page_when_upstream_line_ids_repeat(tmp_path):
    path = exam_with_svtr(tmp_path, ('cám ức, hoà bình.', 'Tính diên tích.'),
                          ('cơm áo, hòa bình.', 'Tính diện tích.'))
    client = EvidenceClient()
    correct_exam(path, client=client)
    assert [batch[0]['ocr_sources']['svtr'] for batch in client.calls] == [
        'cơm áo, hòa bình.', 'Tính diện tích.']


def test_mixed_line_preserves_original_math_even_when_svtr_suggests_other_numbers(tmp_path):
    path = exam_with_svtr(tmp_path, ('Tính diên tích $x=2$.',), ('Tính diện tích x=3.',))
    client = EvidenceClient()
    doc = correct_exam(path, client=client)
    assert client.calls[0][0]['ocr_sources']['preferred_source'] == 'svtr'
    assert doc['pages'][0]['lines'][0]['content'] == 'Tính diên tích $x=2$.'
    assert '$x=2$' in render_markdown(doc).decode()


def test_extra_source_context_counts_toward_batch_limit(tmp_path):
    path = exam_with_svtr(tmp_path, ('Tính diên tích.',), ('Nội dung ' * 200,))
    client = EvidenceClient()
    doc = correct_exam(path, client=client, max_batch_chars=500)
    assert not client.calls
    assert doc['pages'][0]['lines'][0]['status'] == 'skipped'
    assert any(w['code'] == 'BATCH_LIMIT_EXCEEDED' for w in doc['warnings'])


def test_system_prompt_describes_source_preference_and_immutable_text():
    from src.llm_correction.prompts import SYSTEM_PROMPT
    assert 'preferred_source' in SYSTEM_PROMPT and 'SVTR' in SYSTEM_PROMPT
    assert 'ocr_sources' in SYSTEM_PROMPT
    assert 'span_id' in SYSTEM_PROMPT


def test_real_provider_request_contains_svtr_evidence(tmp_path):
    from src.llm_correction.client import DeepSeekClient
    from tests.test_deepseek_correction_client import FakeSession, response
    path = exam_with_svtr(tmp_path)
    transport = FakeSession(response('{"edits":[]}'))
    client = DeepSeekClient(api_key='private-test-key', session=transport)
    doc = correct_exam(path, client=client)
    body = transport.calls[0][1]['json']
    record = json.loads(body['messages'][1]['content'])['lines'][0]
    assert record['ocr_sources']['preferred_source'] == 'svtr'
    assert record['ocr_sources']['svtr'] == 'cơm áo, hòa bình.'
    assert record['text'] == 'cám ức, hoà bình.' and record['spans']
    assert 'private-test-key' not in json.dumps(body)
    assert doc['pages'][0]['lines'][0]['content'] == 'cám ức, hoà bình.'


def test_preferred_svtr_never_authorizes_numeric_edits(tmp_path):
    path = exam_with_svtr(tmp_path, ('Tính diên tích $x=2$.',), ('Tính diện tích x=3.',))
    class InvalidClient(EvidenceClient):
        def correct(self, records):
            super().correct(records)
            return [{'span_id': records[0]['spans'][0]['span_id'], 'replacement': 'Tính3'}]
    client = InvalidClient()
    doc = correct_exam(path, client=client)
    assert client.calls[0][0]['ocr_sources']['preferred_source'] == 'svtr'
    line = doc['pages'][0]['lines'][0]
    assert line['content'] == line['original'] == 'Tính diên tích $x=2$.'
    assert line['status'] == 'fallback'
    assert any(w['code'] == 'INVALID_EDITS' for w in doc['warnings'])


def test_renderer_accepts_old_corrected_documents_without_sources():
    document = read_json('examples/deepseek_document_demo/corrected.json')
    assert render_markdown(document)
