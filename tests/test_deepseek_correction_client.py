"""Exercise real request/response parsing with an injected HTTP boundary."""

import json

import pytest
import requests

from src.llm_correction.client import CorrectionError, DeepSeekClient


RECORDS = [{"line_id": "l1", "text": "Tính diên tích $x=2$.",
            "spans": [{"span_id": "p1-l1-w2", "text": "diên"}]}]
EDIT = {"span_id": "p1-l1-w2", "replacement": "diện"}


def response(content=None, *, status=200, finish="stop", body=None):
    r = requests.Response()
    r.status_code = status
    if body is None:
        body = {"choices": [{"finish_reason": finish,
                              "message": {"role": "assistant", "content": content}}]}
    r._content = json.dumps(body, ensure_ascii=False).encode()
    r._content_consumed = True
    return r


class FakeSession:
    def __init__(self, result):
        self.result = result
        self.calls = []
    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def test_request_contract_and_valid_spelling_edits(caplog):
    transport = FakeSession(response(json.dumps({"edits": [EDIT]})))
    client = DeepSeekClient(api_key="test-key", model="deepseek-flash", session=transport)
    assert client.correct(RECORDS) == [EDIT]
    url, kwargs = transport.calls[0]
    assert url == "https://api.deepseek.com/chat/completions"
    assert kwargs["headers"]["Authorization"] == "Bearer test-key"
    assert kwargs["allow_redirects"] is False and kwargs["stream"] is True
    assert kwargs["timeout"] == (10, 90)
    body = kwargs["json"]
    assert body["response_format"] == {"type": "json_object"}
    assert body["model"] == "deepseek-flash" and body["stream"] is False
    assert body["thinking"] == {"type": "disabled"} and body["max_tokens"] == 4096
    assert "json" in body["messages"][0]["content"].lower()
    assert json.loads(body["messages"][1]["content"])["lines"] == RECORDS
    assert "test-key" not in caplog.text and "diên" not in caplog.text


def test_audited_request_payload_matches_the_body_sent_to_the_provider():
    transport = FakeSession(response('{"markdown":"done","review":[]}'))
    client = DeepSeekClient(api_key="test-key", model="deepseek-flash", temperature=0.4,
                            max_tokens=8192, session=transport)
    messages = [{"role": "user", "content": "Return JSON"}]
    payload = client.request_payload(messages)
    assert transport.calls == []
    assert "test-key" not in json.dumps(payload)
    assert payload["temperature"] == 0.4 and payload["max_tokens"] == 8192
    assert client.complete_json(messages) == {"markdown": "done", "review": []}
    assert transport.calls[0][1]["json"] == payload


@pytest.mark.parametrize("content,finish", [
    ("", "stop"), ("   ", "stop"), (None, "stop"), ("{", "stop"),
    ('{"edits":[]}', "length"), ('{"edits":[]}', "content_filter"),
    ('{"edits":[],"edits":[]}', "stop"), ('[]', "stop"),
    ('{"edits":[],"extra":true}', "stop"), ('{"edits":null}', "stop"),
    ('{"edits":[{"span_id":"foreign","replacement":"diện"}]}', "stop"),
    ('{"edits":[{"span_id":"p1-l1-w2","replacement":"diện2"}]}', "stop"),
])
def test_invalid_or_truncated_output_is_not_accepted(content, finish):
    client = DeepSeekClient(api_key="test", session=FakeSession(response(content, finish=finish)))
    with pytest.raises(CorrectionError) as caught:
        client.correct(RECORDS)
    assert caught.value.code == "INVALID_RESPONSE"


def test_duplicate_edit_is_not_accepted():
    client = DeepSeekClient(api_key="test", session=FakeSession(response(json.dumps({"edits": [EDIT, EDIT]}))))
    with pytest.raises(CorrectionError):
        client.correct(RECORDS)


@pytest.mark.parametrize("body", [[], {}, {"choices": []}, {"choices": [None]},
                                 {"choices": [{"finish_reason": "stop", "message": []}]}])
def test_malformed_api_envelope_is_not_accepted(body):
    client = DeepSeekClient(api_key="test", session=FakeSession(response(body=body)))
    with pytest.raises(CorrectionError):
        client.correct(RECORDS)


@pytest.mark.parametrize("status,code,fatal", [(401, "AUTH_ERROR", True), (403, "AUTH_ERROR", True),
                                              (429, "HTTP_429", False), (503, "HTTP_503", False),
                                              (302, "HTTP_302", False)])
def test_http_failures_are_sanitized_and_not_retried(status, code, fatal):
    transport = FakeSession(response(status=status, body={"secret": "test-key"}))
    client = DeepSeekClient(api_key="test-key", session=transport)
    with pytest.raises(CorrectionError) as caught:
        client.correct(RECORDS)
    assert (caught.value.code, caught.value.fatal) == (code, fatal)
    assert "test-key" not in str(caught.value)
    assert len(transport.calls) == 1


@pytest.mark.parametrize("error", [requests.Timeout("test-key"), requests.ConnectionError("test-key")])
def test_network_failure_has_no_secret_in_error(error):
    transport = FakeSession(error)
    with pytest.raises(CorrectionError, match="NETWORK_ERROR") as caught:
        DeepSeekClient(api_key="test-key", session=transport).correct(RECORDS)
    assert "test-key" not in str(caught.value) and len(transport.calls) == 1


@pytest.mark.parametrize("config", [{"api_key": ""}, {"model": " "}, {"timeout": (0, 90)},
                                    {"timeout": (1, float('nan'))}, {"max_tokens": True}])
def test_invalid_config_fails_before_http(config):
    transport = FakeSession(None)
    with pytest.raises(ValueError):
        DeepSeekClient(**{"api_key": "test", "session": transport, **config})
    assert not transport.calls


def test_model_and_key_from_environment(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test")
    monkeypatch.setenv("DEEPSEEK_MODEL", "deepseek-flash")
    client = DeepSeekClient(session=FakeSession(response('{"edits":[]}')))
    assert client.correct(RECORDS) == []


def test_oversized_or_invalid_utf8_response_is_rejected():
    for content in [b"x" * (2 * 1024 * 1024 + 1), b"\xff"]:
        r = response()
        r._content = content
        client = DeepSeekClient(api_key="test", session=FakeSession(r))
        with pytest.raises(CorrectionError):
            client.correct(RECORDS)


def test_response_must_be_an_assistant_message():
    result = response('{"edits":[]}')
    body = json.loads(result.content)
    body["choices"][0]["message"]["role"] = "user"
    client = DeepSeekClient(api_key="test", session=FakeSession(response(body=body)))
    with pytest.raises(CorrectionError):
        client.correct(RECORDS)
