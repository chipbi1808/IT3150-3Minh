import dataclasses
import json
from types import SimpleNamespace

import pytest
from google.genai import errors, models
from tenacity import wait_none

from src.grading import llm as llm_mod
from src.grading.llm import (
    CacheMissError,
    CallBudgetExceeded,
    LLMError,
    LLMOutputError,
    StructuredLLM,
    retry_delay_seconds,
    wait_gemini,
)
from src.grading.prompts import RUBRIC_PROMPT
from src.grading.schemas import Rubric
from rag_tests.support import FakeLLM

ARGS = {"question": "Overfitting là gì?", "max_score": "2", "context": "[0123456789abcdef:0000] (tai_lieu; a.md)\nx"}


def predict(llm, **overrides):
    return llm.predict(Rubric, RUBRIC_PROMPT, system="sys", **(ARGS | overrides))


def test_cache_hit_skips_llm(llm, fake_llm, grading_config):
    first = predict(llm)
    second = predict(llm)
    assert first == second
    assert len(fake_llm.calls) == 1
    assert (llm.calls, llm.cache_hits) == (1, 1)

    files = list(grading_config.llm_cache_dir.rglob("*.json"))
    assert len(files) == 1
    entry = json.loads(files[0].read_text(encoding="utf-8"))
    assert entry["schema"] == "Rubric" and "Overfitting là gì?" in entry["user"]

    # A new process (new StructuredLLM) reads the same disk cache.
    other_fake = FakeLLM()
    assert predict(StructuredLLM(grading_config, llm=other_fake)) == first
    assert other_fake.calls == []


def test_cache_key_changes_with_prompt_model_and_system(llm, fake_llm, grading_config):
    predict(llm)
    predict(llm, question="Underfitting là gì?")
    llm.predict(Rubric, RUBRIC_PROMPT, system="other", **ARGS)
    assert len(fake_llm.calls) == 3

    other_model = StructuredLLM(dataclasses.replace(grading_config, model="other-model"), llm=fake_llm)
    predict(other_model)
    assert len(fake_llm.calls) == 4


def test_refresh_bypasses_and_overwrites_cache(llm, fake_llm, grading_config):
    predict(llm)
    fake_llm.responder = lambda cls, args: Rubric(criteria=[], notes="mới")
    assert llm.predict(Rubric, RUBRIC_PROMPT, system="sys", refresh=True, **ARGS).notes == "mới"
    assert predict(llm).notes == "mới"
    assert len(fake_llm.calls) == 2
    assert len(list(grading_config.llm_cache_dir.rglob("*.json"))) == 1


def test_system_prompt_is_sent_as_system_instruction(llm, fake_llm):
    predict(llm)
    _, prompt_args, llm_kwargs = fake_llm.calls[0]
    assert llm_kwargs == {"generation_config": {"system_instruction": "sys"}}
    assert prompt_args == ARGS


def test_offline_mode(grading_config, fake_llm):
    online = StructuredLLM(grading_config, llm=fake_llm)
    predict(online)
    offline = StructuredLLM(dataclasses.replace(grading_config, offline=True), llm=fake_llm)
    assert predict(offline) is not None
    with pytest.raises(CacheMissError):
        predict(offline, question="chưa có trong cache")
    assert len(fake_llm.calls) == 1


def test_call_budget(grading_config, fake_llm):
    llm = StructuredLLM(dataclasses.replace(grading_config, max_calls=2), llm=fake_llm)
    predict(llm, question="a")
    predict(llm, question="b")
    predict(llm, question="a")  # cache hit, free
    with pytest.raises(CallBudgetExceeded):
        predict(llm, question="c")
    assert len(fake_llm.calls) == 2


def test_corrupt_cache_entry_is_a_miss(llm, fake_llm, grading_config):
    predict(llm)
    path = next(grading_config.llm_cache_dir.rglob("*.json"))
    path.write_text("{not json", encoding="utf-8")
    predict(llm)
    assert len(fake_llm.calls) == 2
    json.loads(path.read_text(encoding="utf-8"))  # rewritten


def _api_error(code):
    return errors.APIError(code, {"error": {"code": code, "message": "boom", "status": "X"}})


def test_retry_on_transient_error(monkeypatch, llm, fake_llm):
    monkeypatch.setattr(llm_mod, "wait_random_exponential", lambda **_: wait_none())
    failures = [_api_error(503), _api_error(429)]

    def flaky(output_cls, args):
        if failures:
            raise failures.pop(0)
        from rag_tests.support import default_response

        return default_response(output_cls, args)

    fake_llm.responder = flaky
    assert isinstance(predict(llm), Rubric)
    assert len(fake_llm.calls) == 3 and llm.calls == 3


def test_retries_are_bounded(monkeypatch, llm, fake_llm):
    monkeypatch.setattr(llm_mod, "wait_random_exponential", lambda **_: wait_none())

    def always_busy(output_cls, args):
        raise _api_error(503)

    fake_llm.responder = always_busy
    with pytest.raises(errors.APIError):
        predict(llm)
    assert len(fake_llm.calls) == llm.config.max_retries + 1


def _quota_error():
    return errors.ClientError(
        429,
        {
            "error": {
                "code": 429,
                "message": "Quota exceeded. Please retry in 25.658337092s.",
                "status": "RESOURCE_EXHAUSTED",
                "details": [
                    {
                        "@type": "type.googleapis.com/google.rpc.RetryInfo",
                        "retryDelay": "25s",
                    }
                ],
            }
        },
    )


def test_retry_delay_reads_google_retry_info():
    assert retry_delay_seconds(_quota_error()) == 25.0
    assert retry_delay_seconds(_api_error(503)) is None


def test_wait_gemini_honors_retry_delay():
    state = type("S", (), {})()
    state.outcome = type("O", (), {"failed": True, "exception": lambda self: _quota_error()})()
    assert wait_gemini(state) == 26.0


def test_429_retry_waits_google_delay(monkeypatch, llm, fake_llm):
    sleeps = []
    monkeypatch.setattr(llm_mod.time, "sleep", lambda seconds: sleeps.append(seconds))
    failures = [_quota_error()]

    def flaky(output_cls, args):
        if failures:
            raise failures.pop(0)
        from rag_tests.support import default_response

        return default_response(output_cls, args)

    fake_llm.responder = flaky
    assert isinstance(predict(llm), Rubric)
    assert sleeps == [26.0]
    assert len(fake_llm.calls) == 2


def test_injected_fake_llm_is_not_paced(monkeypatch, llm, fake_llm, grading_config):
    sleeps = []
    monkeypatch.setattr(llm_mod.time, "sleep", lambda seconds: sleeps.append(seconds))
    paced = StructuredLLM(dataclasses.replace(grading_config, min_interval=4.2), llm=fake_llm)
    predict(paced, question="a")
    predict(paced, question="b")
    assert sleeps == []


def test_no_retry_on_client_error(monkeypatch, llm, fake_llm):
    monkeypatch.setattr(llm_mod, "wait_random_exponential", lambda **_: wait_none())

    def bad_request(output_cls, args):
        raise _api_error(400)

    fake_llm.responder = bad_request
    with pytest.raises(errors.APIError):
        predict(llm)
    assert len(fake_llm.calls) == 1


def test_schema_mismatch_is_not_cached(llm, fake_llm, grading_config):
    fake_llm.responder = lambda cls, args: {"criteria": "not a list", "notes": ""}
    with pytest.raises(LLMOutputError):
        predict(llm)
    assert list(grading_config.llm_cache_dir.rglob("*.json")) == []


def test_missing_api_key(grading_config):
    with pytest.raises(LLMError, match="GOOGLE_API_KEY"):
        predict(StructuredLLM(grading_config))


def test_real_googlegenai_wiring_without_network(monkeypatch, grading_config):
    """Build the real GoogleGenAI client, but intercept generate_content: checks what would be sent."""
    sent = []

    def fake_generate_content(self, *, model, contents, config):
        sent.append({"model": model, "contents": contents, "config": config})
        rubric = Rubric(criteria=[], notes="ok")
        return SimpleNamespace(parsed=rubric, text=rubric.model_dump_json())

    monkeypatch.setattr(models.Models, "generate_content", fake_generate_content)
    llm = StructuredLLM(dataclasses.replace(grading_config, api_key="dummy-key", model="gemini-3.5-flash-lite"))

    assert predict(llm).notes == "ok"
    assert predict(llm).notes == "ok"
    assert len(sent) == 1  # second call came from the cache; models.get() was never called

    call = sent[0]
    assert call["model"] == "gemini-3.5-flash-lite"
    assert call["config"]["system_instruction"] == "sys"
    assert call["config"]["response_schema"] is Rubric
    assert call["config"]["response_mime_type"] == "application/json"
    assert call["config"]["temperature"] == 0.0
    assert "Overfitting là gì?" in call["contents"][0].parts[0].text
