"""Gemini client setup: structured output, retry and a disk cache.

Every response is cached on disk under a hash of (model, temperature, schema,
system prompt, user prompt), so re-running the same exam costs no API calls.
The real `GoogleGenAI` client is only built on the first cache miss.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, TypeVar

from llama_index.core.prompts import PromptTemplate
from pydantic import BaseModel, ValidationError
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_random_exponential

from src.grading.config import GradingConfig, get_grading_config

log = logging.getLogger(__name__)

Model = TypeVar("Model", bound=BaseModel)

# 429 = rate limit (per-minute); 5xx = transient server errors.
_RETRY_CODES = {429, 500, 502, 503, 504}
_RETRY_IN = re.compile(r"retry in ([0-9]+(?:\.[0-9]+)?)s", re.IGNORECASE)
_RETRY_DELAY = re.compile(r"^([0-9]+(?:\.[0-9]+)?)s$", re.IGNORECASE)


class LLMError(RuntimeError):
    pass


class CacheMissError(LLMError):
    """Offline mode and the response is not cached."""


class CallBudgetExceeded(LLMError):
    """More real API calls than GEMINI_MAX_CALLS in this process."""


class LLMOutputError(LLMError):
    """The API answered but the JSON does not fit the schema."""


def _is_transient(exc: BaseException) -> bool:
    from google.genai import errors

    if isinstance(exc, errors.APIError):
        return getattr(exc, "code", None) in _RETRY_CODES
    try:
        import httpx

        return isinstance(exc, httpx.TransportError)
    except ImportError:  # pragma: no cover
        return False


def retry_delay_seconds(exc: BaseException) -> float | None:
    """Seconds Google asked us to wait, from RetryInfo or the error message."""
    details = getattr(exc, "details", None)

    def walk(obj) -> float | None:
        if isinstance(obj, dict):
            kind = str(obj.get("@type") or "")
            raw = obj.get("retryDelay")
            if kind.endswith("RetryInfo") and raw:
                match = _RETRY_DELAY.match(str(raw).strip())
                if match:
                    return float(match.group(1))
            for value in obj.values():
                found = walk(value)
                if found is not None:
                    return found
        elif isinstance(obj, list):
            for value in obj:
                found = walk(value)
                if found is not None:
                    return found
        return None

    found = walk(details)
    if found is not None:
        return found
    for blob in (getattr(exc, "message", None), str(exc)):
        if not blob:
            continue
        match = _RETRY_IN.search(str(blob))
        if match:
            return float(match.group(1))
    return None


def wait_gemini(retry_state) -> float:
    """Honor Google's retryDelay on 429; otherwise back off up to 60s."""
    exc = None
    if retry_state.outcome is not None and retry_state.outcome.failed:
        exc = retry_state.outcome.exception()
    delay = retry_delay_seconds(exc) if exc is not None else None
    if delay is not None:
        return delay + 1.0
    return wait_random_exponential(multiplier=2, max=60)(retry_state)


def _before_sleep(retry_state) -> None:
    exc = retry_state.outcome.exception() if retry_state.outcome is not None else None
    sleep_for = getattr(retry_state.next_action, "sleep", None)
    code = getattr(exc, "code", type(exc).__name__ if exc else "error")
    if sleep_for is None:
        return
    print(f"gemini retry in {sleep_for:.1f}s after {code}", flush=True)


class StructuredLLM:
    """`predict(OutputModel, prompt, system=..., **vars)` with cache, retry and a call budget.

    `llm` can be any object with LlamaIndex's `structured_predict` signature;
    tests pass a fake so no request ever leaves the machine.
    """

    def __init__(self, config: GradingConfig | None = None, llm: Any | None = None) -> None:
        self.config = config or get_grading_config()
        self._llm = llm
        self.calls = 0
        self.cache_hits = 0
        self._pace_api = False
        self._last_api_at = 0.0

    @property
    def model_name(self) -> str:
        return self.config.model

    # ------------------------------------------------------------------ public

    def predict(
        self,
        output_cls: type[Model],
        prompt: PromptTemplate,
        system: str = "",
        refresh: bool = False,
        **prompt_args: Any,
    ) -> Model:
        """`refresh=True` ignores a cached response and overwrites it with a new one."""
        user_text = prompt.format(**prompt_args)
        key = self.cache_key(output_cls, system, user_text)
        cached = None if refresh else self._read_cache(key, output_cls)
        if cached is not None:
            self.cache_hits += 1
            return cached

        if self.config.offline:
            raise CacheMissError(
                f"GEMINI_OFFLINE is set and the {output_cls.__name__} response is not cached ({key[:12]})"
            )
        if self.calls >= self.config.max_calls:
            raise CallBudgetExceeded(
                f"reached GEMINI_MAX_CALLS={self.config.max_calls} real API calls in this run"
            )

        result = self._call(output_cls, prompt, system, prompt_args)
        self._write_cache(key, output_cls, system, user_text, result)
        return result

    def cache_key(self, output_cls: type[BaseModel], system: str, user_text: str) -> str:
        payload = {
            "model": self.config.model,
            "temperature": self.config.temperature,
            "schema": output_cls.model_json_schema(),
            "system": system,
            "user": user_text,
        }
        blob = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()

    # ----------------------------------------------------------------- calling

    def _call(self, output_cls, prompt, system, prompt_args):
        llm = self._get_llm()
        llm_kwargs = {"generation_config": {"system_instruction": system}} if system else {}

        @retry(
            retry=retry_if_exception(_is_transient),
            stop=stop_after_attempt(self.config.max_retries + 1),
            wait=wait_gemini,
            before_sleep=_before_sleep,
            reraise=True,
        )
        def attempt():
            # Every attempt that reaches the API counts against the budget.
            self._wait_for_slot()
            self.calls += 1
            log.info("Gemini call #%d (%s, %s)", self.calls, self.config.model, output_cls.__name__)
            try:
                return llm.structured_predict(output_cls, prompt, llm_kwargs=llm_kwargs, **prompt_args)
            finally:
                self._last_api_at = time.monotonic()

        try:
            result = attempt()
            if not isinstance(result, output_cls):
                result = output_cls.model_validate(result)
        except ValidationError as exc:
            raise LLMOutputError(f"Gemini returned JSON that does not match {output_cls.__name__}: {exc}") from exc
        return result

    def _get_llm(self):
        if self._llm is None:
            if not self.config.api_key:
                raise LLMError("GOOGLE_API_KEY (or GEMINI_API_KEY) is not set in .env")
            from llama_index.llms.google_genai import GoogleGenAI

            # max_tokens + context_window given => the constructor skips models.get(), an extra request.
            self._llm = GoogleGenAI(
                model=self.config.model,
                api_key=self.config.api_key,
                temperature=self.config.temperature,
                max_tokens=self.config.max_output_tokens,
                context_window=1_000_000,
                max_retries=0,
            )
            self._pace_api = True
        return self._llm

    def _wait_for_slot(self) -> None:
        interval = float(self.config.min_interval or 0)
        if not self._pace_api or interval <= 0 or not self._last_api_at:
            return
        remain = interval - (time.monotonic() - self._last_api_at)
        if remain > 0:
            time.sleep(remain)

    # ------------------------------------------------------------------- cache

    def _path(self, key: str) -> Path:
        return self.config.llm_cache_dir / key[:2] / f"{key}.json"

    def _read_cache(self, key: str, output_cls: type[Model]) -> Model | None:
        path = self._path(key)
        if not path.exists():
            return None
        try:
            entry = json.loads(path.read_text(encoding="utf-8"))
            return output_cls.model_validate(entry["response"])
        except (OSError, ValueError, KeyError, ValidationError) as exc:
            log.warning("ignoring unreadable cache entry %s: %s", path, exc)
            return None

    def _write_cache(self, key, output_cls, system, user_text, result: BaseModel) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "model": self.config.model,
            "temperature": self.config.temperature,
            "schema": output_cls.__name__,
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "system": system,
            "user": user_text,
            "response": result.model_dump(mode="json"),
        }
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(entry, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
