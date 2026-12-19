"""Whole-document restoration reuses the bounded JSON provider boundary."""

import json

import pytest

from src.llm_correction.client import CorrectionError, DeepSeekClient
from tests.test_deepseek_correction_client import FakeSession, response, RECORDS, EDIT


def test_json_completion_accepts_a_document_instead_of_span_edits():
    result = {'markdown': 'Nhiệm vụ dân chủ.', 'review': []}
    transport = FakeSession(response(json.dumps(result)))
    client = DeepSeekClient(api_key='test', session=transport)
    messages = [{'role': 'system', 'content': 'Return json'}, {'role': 'user', 'content': 'two OCR sources'}]
    assert client.complete_json(messages) == result
    assert transport.calls[0][1]['json']['messages'] == messages


@pytest.mark.parametrize('body,finish', [('[]', 'stop'), ('{"markdown":"x"}', 'length'),
                                      ('{"review":[],"review":[]}', 'stop')])
def test_json_completion_rejects_non_objects_duplicates_and_truncation(body, finish):
    client = DeepSeekClient(api_key='test', session=FakeSession(response(body, finish=finish)))
    with pytest.raises(CorrectionError, match='INVALID_RESPONSE'):
        client.complete_json([{'role': 'user', 'content': 'Return json'}])


def test_existing_span_client_keeps_its_strict_output_contract():
    transport = FakeSession(response('{"markdown":"x","review":[]}'))
    client = DeepSeekClient(api_key='test', session=transport)
    with pytest.raises(CorrectionError, match='INVALID_RESPONSE'):
        client.correct(RECORDS)
