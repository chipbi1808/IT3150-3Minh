import asyncio
import dataclasses
import json
from concurrent.futures import ThreadPoolExecutor
import time

import pytest
from tenacity import wait_none

from src.grading import llm as llm_mod
from src.grading.llm import (
    CacheMissError,
    CallBudgetExceeded,
    ContextLimitExceeded,
    LLMError,
    LLMOutputError,
    StructuredLLM,
    UnknownOutcomeError,
)
from src.llm_correction.client import CorrectionError, DeepSeekClient
from src.grading.prompts import RUBRIC_PROMPT
from src.grading.schemas import Rubric
from rag_tests.support import FakeLLM

ARGS = {"question": "Overfitting là gì?", "max_score": "2", "context": "[0123456789abcdef:0000] (tai_lieu; a.md)\nx"}
_deepseek_complete_json = DeepSeekClient.complete_json


def response_files(config):
    return [path for path in config.llm_cache_dir.rglob("*.json") if path.parent.name != "attempts"]


def predict(llm, **overrides):
    return llm.predict(Rubric, RUBRIC_PROMPT, system="sys", **(ARGS | overrides))


def test_cache_hit_skips_llm(llm, fake_llm, grading_config):
    first = predict(llm)
    second = predict(llm)
    assert first == second
    assert len(fake_llm.calls) == 1
    assert (llm.calls, llm.cache_hits) == (1, 1)

    files = response_files(grading_config)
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

    other_limit = StructuredLLM(
        dataclasses.replace(grading_config, max_output_tokens=grading_config.max_output_tokens + 1),
        llm=fake_llm,
    )
    assert other_limit.cache_key(Rubric, "sys", RUBRIC_PROMPT.format(**ARGS)) != llm.cache_key(
        Rubric, "sys", RUBRIC_PROMPT.format(**ARGS)
    )


def test_refresh_bypasses_and_overwrites_cache(llm, fake_llm, grading_config):
    predict(llm)
    fake_llm.responder = lambda cls, args: Rubric(criteria=[], notes="mới")
    assert llm.predict(Rubric, RUBRIC_PROMPT, system="sys", refresh=True, **ARGS).notes == "mới"
    assert predict(llm).notes == "mới"
    assert len(fake_llm.calls) == 2
    assert len(response_files(grading_config)) == 1


def test_concurrent_cache_writers_publish_complete_json(llm):
    key = "a" * 64
    results = [Rubric(criteria=[], notes=f"writer-{index}") for index in range(12)]
    with ThreadPoolExecutor(max_workers=6) as pool:
        list(
            pool.map(
                lambda result: llm._write_cache(key, Rubric, "system", result.notes, result),
                results,
            )
        )

    path = llm._path(key)
    entry = json.loads(path.read_text(encoding="utf-8"))
    assert entry["user"] in {result.notes for result in results}
    assert Rubric.model_validate(entry["response"]) in results
    assert list(path.parent.glob(f".{path.name}.*.tmp")) == []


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
    key = llm.cache_key(Rubric, "sys", RUBRIC_PROMPT.format(**ARGS))
    path = llm._path(key)
    path.write_text("{not json", encoding="utf-8")
    predict(llm)
    assert len(fake_llm.calls) == 2
    json.loads(path.read_text(encoding="utf-8"))  # rewritten


def _api_error(code):
    return CorrectionError(f"HTTP_{code}")


def test_retry_on_transient_error(monkeypatch, llm, fake_llm):
    monkeypatch.setattr(llm_mod, "wait_random_exponential", lambda **_: wait_none())
    failures = [_api_error(429)]

    def flaky(output_cls, args):
        if failures:
            raise failures.pop(0)
        from rag_tests.support import default_response

        return default_response(output_cls, args)

    fake_llm.responder = flaky
    assert isinstance(predict(llm), Rubric)
    assert len(fake_llm.calls) == 2 and llm.calls == 2


def test_retries_are_bounded(monkeypatch, llm, fake_llm):
    monkeypatch.setattr(llm_mod, "wait_random_exponential", lambda **_: wait_none())

    def always_busy(output_cls, args):
        raise _api_error(429)

    fake_llm.responder = always_busy
    with pytest.raises(CorrectionError):
        predict(llm)
    assert len(fake_llm.calls) == llm.config.max_retries + 1


def test_server_error_is_not_retried_when_outcome_is_unclear(monkeypatch, llm, fake_llm):
    monkeypatch.setattr(llm_mod, "wait_random_exponential", lambda **_: wait_none())
    fake_llm.responder = lambda *_: (_ for _ in ()).throw(_api_error(503))

    with pytest.raises(UnknownOutcomeError):
        predict(llm)

    assert len(fake_llm.calls) == 1


def test_each_retry_consumes_the_call_budget(monkeypatch, grading_config, fake_llm):
    monkeypatch.setattr(llm_mod, "wait_random_exponential", lambda **_: wait_none())
    fake_llm.responder = lambda *_: (_ for _ in ()).throw(_api_error(429))
    llm = StructuredLLM(dataclasses.replace(grading_config, max_calls=1), llm=fake_llm)

    with pytest.raises(CallBudgetExceeded):
        predict(llm)

    assert llm.calls == 1 and len(fake_llm.calls) == 1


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
    with pytest.raises(CorrectionError):
        predict(llm)
    assert len(fake_llm.calls) == 1


def test_unknown_transport_outcome_is_not_retried(monkeypatch, llm, fake_llm):
    monkeypatch.setattr(llm_mod, "wait_random_exponential", lambda **_: wait_none())
    fake_llm.responder = lambda *_: (_ for _ in ()).throw(CorrectionError("NETWORK_ERROR"))
    with pytest.raises(UnknownOutcomeError, match="NETWORK_ERROR"):
        predict(llm)
    assert len(fake_llm.calls) == 1


def test_schema_mismatch_is_not_cached(llm, fake_llm, grading_config):
    fake_llm.responder = lambda cls, args: {"criteria": "not a list", "notes": ""}
    with pytest.raises(LLMOutputError):
        predict(llm)
    assert response_files(grading_config) == []
    ledger = next((grading_config.llm_cache_dir / "attempts").glob("*.json"))
    assert json.loads(ledger.read_text(encoding="utf-8"))["attempts"][-1]["status"] == "invalid_response"


def test_missing_api_key(grading_config):
    with pytest.raises(LLMError, match="DEEPSEEK_API_KEY"):
        predict(StructuredLLM(grading_config))


def test_context_budget_rejects_without_truncating_or_calling(grading_config, fake_llm):
    config = dataclasses.replace(grading_config, max_context_tokens=8193)
    llm = StructuredLLM(config, llm=fake_llm)
    with pytest.raises(ContextLimitExceeded, match="no input was sent"):
        predict(llm, question="x" * 10000)
    assert fake_llm.calls == []
    assert response_files(config) == []


def test_unknown_outcome_survives_restart_and_retry_is_explicit(grading_config, fake_llm):
    fake_llm.responder = lambda *_: (_ for _ in ()).throw(CorrectionError("NETWORK_ERROR"))
    first = StructuredLLM(grading_config, llm=fake_llm)
    with pytest.raises(UnknownOutcomeError):
        predict(first)

    ledger_path = next((grading_config.llm_cache_dir / "attempts").glob("*.json"))
    ledger_text = ledger_path.read_text(encoding="utf-8")
    assert "Overfitting là gì?" not in ledger_text
    assert "test-key" not in ledger_text
    assert '"status": "unknown_outcome"' in ledger_text

    retry_fake = FakeLLM()
    restarted = StructuredLLM(grading_config, llm=retry_fake)
    with pytest.raises(UnknownOutcomeError):
        predict(restarted)
    assert retry_fake.calls == []

    result = restarted.predict(Rubric, RUBRIC_PROMPT, system="sys", retry_unknown=True, **ARGS)
    assert isinstance(result, Rubric)
    attempts = json.loads(ledger_path.read_text(encoding="utf-8"))["attempts"]
    assert [attempt["status"] for attempt in attempts] == ["unknown_outcome", "succeeded"]


def test_provider_attempt_metadata_keeps_usage_without_prompt_or_key(monkeypatch, grading_config):
    def fake_complete_json(self, messages):
        self.last_usage = {"prompt_tokens": 30, "completion_tokens": 12, "total_tokens": 42}
        return {"criteria": [], "notes": "ok"}

    monkeypatch.setattr(DeepSeekClient, "complete_json", fake_complete_json)
    config = dataclasses.replace(grading_config, api_key="secret-provider-key")
    llm = StructuredLLM(config)
    assert predict(llm).notes == "ok"
    ledger = next((config.llm_cache_dir / "attempts").glob("*.json"))
    ledger_text = ledger.read_text(encoding="utf-8")
    attempt = json.loads(ledger_text)["attempts"][0]
    assert attempt["provider_usage"] == {"prompt_tokens": 30, "completion_tokens": 12, "total_tokens": 42}
    assert attempt["elapsed_seconds"] >= 0
    assert "secret-provider-key" not in ledger_text
    assert "Overfitting là gì?" not in ledger_text


def test_deepseek_transport_receives_total_deadline_and_keeps_usage_only():
    from urllib3.util import Timeout

    class Response:
        status_code = 200

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def iter_content(self, chunk_size):
            payload = {
                "choices": [{"finish_reason": "stop", "message": {"role": "assistant", "content": '{"ok":true}'}}],
                "usage": {"prompt_tokens": 17, "completion_tokens": 3, "total_tokens": 20},
            }
            yield json.dumps(payload).encode("utf-8")

    class Session:
        trust_env = True

        def post(self, *args, **kwargs):
            self.kwargs = kwargs
            return Response()

    session = Session()
    client = DeepSeekClient(api_key="not-persisted", session=session, timeout=(10, 90))
    deadline = time.monotonic() + 5
    client.set_deadline(deadline)
    assert _deepseek_complete_json(client, [{"role": "user", "content": "json"}]) == {"ok": True}

    timeout = session.kwargs["timeout"]
    assert isinstance(timeout, Timeout)
    assert 0 < timeout.total <= 5
    assert timeout.connect_timeout <= 5 and timeout.read_timeout <= 5
    assert client.last_usage == {"prompt_tokens": 17, "completion_tokens": 3, "total_tokens": 20}




def test_real_grading_transport_cancels_at_wall_clock_deadline():
    client = DeepSeekClient(api_key="test-key", timeout=(10, 90))
    cancelled = []

    async def stalled_request(request, headers, deadline):
        try:
            await asyncio.sleep(1)
        except asyncio.CancelledError:
            cancelled.append(True)
            raise

    client._request_with_deadline = stalled_request
    with pytest.raises(CorrectionError, match="NETWORK_ERROR"):
        _deepseek_complete_json(
            client, [{"role": "user", "content": "json"}], deadline=time.monotonic() + 0.02
        )
    assert cancelled == [True]
    client.close()
