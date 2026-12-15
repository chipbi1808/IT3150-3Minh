"""DeepSeek client setup: JSON output, bounded retry and a disk cache.

Every response is cached on disk under a hash of (model, temperature, schema,
system prompt, user prompt), so re-running the same exam costs no API calls.
The real DeepSeek client is only built on the first cache miss.
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, TypeVar

from llama_index.core.prompts import PromptTemplate
from pydantic import BaseModel, ValidationError
from tenacity import retry, retry_if_exception, stop_after_attempt, wait_random_exponential

from src.contracts.io import write_json_atomic
from src.grading.config import GradingConfig, get_grading_config
from src.llm_correction.client import CorrectionError, DeepSeekClient

log = logging.getLogger(__name__)

Model = TypeVar("Model", bound=BaseModel)

# A 429 is an explicit rejection. Transport failures and server errors can have
# an unknown outcome, so replaying them could duplicate a provider call.
_RETRY_CODES = {"HTTP_429"}


class LLMError(RuntimeError):
    pass


class CacheMissError(LLMError):
    """Offline mode and the response is not cached."""


class CallBudgetExceeded(LLMError):
    """More real API calls than DEEPSEEK_MAX_CALLS in this process."""


class LLMOutputError(LLMError):
    """The API answered but the JSON does not fit the schema."""


def _is_transient(exc: BaseException) -> bool:
    return isinstance(exc, CorrectionError) and exc.code in _RETRY_CODES


def wait_deepseek(retry_state) -> float:
    """Back off on explicit retryable DeepSeek HTTP responses."""
    return wait_random_exponential(multiplier=2, max=60)(retry_state)


def _before_sleep(retry_state) -> None:
    exc = retry_state.outcome.exception() if retry_state.outcome is not None else None
    sleep_for = getattr(retry_state.next_action, "sleep", None)
    code = getattr(exc, "code", type(exc).__name__ if exc else "error")
    if sleep_for is None:
        return
    print(f"DeepSeek retry in {sleep_for:.1f}s after {code}", flush=True)


class StructuredLLM:
    """`predict(OutputModel, prompt, system=..., **vars)` with cache, retry and a call budget.

    Production uses DeepSeek's JSON mode. `llm` can be an injected object with
    LlamaIndex's `structured_predict` signature; tests use it to avoid network calls.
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
                f"DEEPSEEK_OFFLINE is set and the {output_cls.__name__} response is not cached ({key[:12]})"
            )
        if self.calls >= self.config.max_calls:
            raise CallBudgetExceeded(
                f"reached DEEPSEEK_MAX_CALLS={self.config.max_calls} real API calls in this run"
            )

        result = self._call(output_cls, prompt, system, prompt_args)
        self._write_cache(key, output_cls, system, user_text, result)
        return result

    def cache_key(self, output_cls: type[BaseModel], system: str, user_text: str) -> str:
        payload = {
            "provider": "deepseek-chat-completions-json",
            "model": self.config.model,
            "temperature": self.config.temperature,
            "max_output_tokens": self.config.max_output_tokens,
            "schema": output_cls.model_json_schema(),
            "system": system,
            "user": user_text,
        }
        blob = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()

    # ----------------------------------------------------------------- calling

    def _call(self, output_cls, prompt, system, prompt_args):
        llm = self._get_llm()
        @retry(
            retry=retry_if_exception(_is_transient),
            stop=stop_after_attempt(self.config.max_retries + 1),
            wait=wait_deepseek,
            before_sleep=_before_sleep,
            reraise=True,
        )
        def attempt():
            # Every attempt that reaches the API counts against the budget.
            if self.calls >= self.config.max_calls:
                raise CallBudgetExceeded(
                    f"reached DEEPSEEK_MAX_CALLS={self.config.max_calls} real API calls in this run"
                )
            self._wait_for_slot()
            self.calls += 1
            log.info("DeepSeek call #%d (%s, %s)", self.calls, self.config.model, output_cls.__name__)
            try:
                if isinstance(llm, DeepSeekClient):
                    schema = output_cls.model_json_schema()
                    example = _json_example(schema, schema.get("$defs", {}))
                    system_text = (
                        f"{system}\n\nReturn exactly one valid json object matching this example shape:\n"
                        f"{json.dumps(example, ensure_ascii=False)}\n"
                        f"Follow this JSON Schema:\n{json.dumps(schema, ensure_ascii=False)}"
                    )
                    messages = [
                        {"role": "system", "content": system_text},
                        {"role": "user", "content": prompt.format(**prompt_args)},
                    ]
                    return output_cls.model_validate(llm.complete_json(messages))
                llm_kwargs = {"generation_config": {"system_instruction": system}} if system else {}
                return llm.structured_predict(output_cls, prompt, llm_kwargs=llm_kwargs, **prompt_args)
            finally:
                self._last_api_at = time.monotonic()

        try:
            result = attempt()
            if not isinstance(result, output_cls):
                result = output_cls.model_validate(result)
        except ValidationError as exc:
            raise LLMOutputError(f"DeepSeek returned JSON that does not match {output_cls.__name__}: {exc}") from exc
        return result

    def _get_llm(self):
        if self._llm is None:
            if not self.config.api_key:
                raise LLMError("DEEPSEEK_API_KEY is not set in .env")
            self._llm = DeepSeekClient(
                model=self.config.model,
                api_key=self.config.api_key,
                max_tokens=self.config.max_output_tokens,
                temperature=0 if self.config.temperature is None else self.config.temperature,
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
            "provider": "deepseek-chat-completions-json",
            "model": self.config.model,
            "temperature": self.config.temperature,
            "schema": output_cls.__name__,
            "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "system": system,
            "user": user_text,
            "response": result.model_dump(mode="json"),
        }
        write_json_atomic(path, entry)


def _json_example(schema: dict, definitions: dict) -> Any:
    """Build a small JSON-shaped example from the output model schema."""
    ref = schema.get("$ref")
    if ref:
        return _json_example(definitions[ref.rsplit("/", 1)[-1]], definitions)
    if "enum" in schema:
        return schema["enum"][0]
    kind = schema.get("type")
    if kind == "object":
        required = schema.get("required", list(schema.get("properties", {})))
        return {
            name: _json_example(schema["properties"][name], definitions)
            for name in required
            if name in schema.get("properties", {})
        }
    if kind == "array":
        return [_json_example(schema.get("items", {}), definitions)]
    if kind in {"number", "integer"}:
        return 0
    if kind == "boolean":
        return False
    if kind == "null":
        return None
    return "..."
