"""DeepSeek client setup with request budgets, durable attempt metadata and JSON cache."""

from __future__ import annotations

import hashlib
import json
import logging
import time
from copy import deepcopy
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

# 429 is an explicit rejection. Transport errors and 5xx can have an unknown outcome.
_RETRY_CODES = {"HTTP_429"}
_UNKNOWN_CODES = {"NETWORK_ERROR", "JOB_DEADLINE", "HTTP_408"}


class LLMError(RuntimeError):
    pass


class CacheMissError(LLMError):
    """Offline mode and the response is not cached."""


class CallBudgetExceeded(LLMError):
    """More real API calls than the configured budget for this client."""


class ContextLimitExceeded(LLMError):
    """The complete prompt and output allowance exceed the local context budget."""


class JobDeadlineExceeded(LLMError):
    """No request was dispatched before the configured call deadline."""


class UnknownOutcomeError(LLMError):
    """A dispatched request has no reliable completion; retry must be explicit."""

    def __init__(self, code: str = "UNKNOWN_OUTCOME") -> None:
        self.code = code
        super().__init__(
            f"DeepSeek request outcome is unknown ({code}); inspect attempt metadata and "
            "retry explicitly with retry_unknown=True"
        )


class LLMOutputError(LLMError):
    """The API answered but the JSON does not fit the requested schema."""


def _is_transient(exc: BaseException) -> bool:
    return isinstance(exc, CorrectionError) and exc.code in _RETRY_CODES


def wait_deepseek(retry_state) -> float:
    """Back off only after an explicit DeepSeek HTTP rejection."""
    return wait_random_exponential(multiplier=2, max=60)(retry_state)


def _before_sleep(retry_state) -> None:
    exc = retry_state.outcome.exception() if retry_state.outcome is not None else None
    sleep_for = getattr(retry_state.next_action, "sleep", None)
    code = getattr(exc, "code", type(exc).__name__ if exc else "error")
    if sleep_for is not None:
        print(f"DeepSeek retry in {sleep_for:.1f}s after {code}", flush=True)


class StructuredLLM:
    """`predict(OutputModel, prompt, system=..., **vars)` with a bounded provider call.

    Requests are keyed by model/schema/prompts. The attempt ledger stores only hashes,
    statuses, timing and provider usage; it never stores keys or answer/reference text.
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

    def predict(
        self,
        output_cls: type[Model],
        prompt: PromptTemplate,
        system: str = "",
        refresh: bool = False,
        retry_unknown: bool = False,
        **prompt_args: Any,
    ) -> Model:
        """Return a cached response or make one bounded call.

        `retry_unknown=True` is an explicit retry after a prior request may have been
        accepted. It never retries automatically on restart or cache miss.
        """
        if type(retry_unknown) is not bool:
            raise TypeError("retry_unknown must be a boolean")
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
        messages = _deepseek_messages(output_cls, system, user_text)
        _check_context_budget(messages, self.config)
        history = self._read_attempts(key)
        latest = history["attempts"][-1] if history["attempts"] else None
        if latest and latest.get("status") in {"dispatching", "response_ready", "unknown_outcome"} and not retry_unknown:
            raise UnknownOutcomeError(latest.get("error_code", "UNKNOWN_OUTCOME"))

        if self.calls >= self.config.max_calls:
            raise CallBudgetExceeded(
                f"reached DEEPSEEK_MAX_CALLS={self.config.max_calls} real API calls in this run"
            )

        deadline = time.monotonic() + self.config.job_timeout
        try:
            result, last_attempt = self._call(output_cls, prompt, system, prompt_args, key, messages, history, deadline)
            last_attempt["status"] = "response_ready"
            self._write_attempts(key, history)
            self._write_cache(key, output_cls, system, user_text, result)
            last_attempt["status"] = "succeeded"
            last_attempt["finished_at"] = _now()
            last_attempt["elapsed_seconds"] = _elapsed(last_attempt["started_monotonic"])
            last_attempt.pop("started_monotonic", None)
            self._write_attempts(key, history)
            return result
        except Exception as exc:
            if "last_attempt" in locals() and last_attempt.get("status") in {
                "dispatching", "response_ready"
            }:
                if isinstance(exc, UnknownOutcomeError) or last_attempt.get("status") == "response_ready":
                    last_attempt["status"] = "unknown_outcome"
                    last_attempt["error_code"] = getattr(exc, "code", "CACHE_WRITE_FAILED")
                else:
                    last_attempt["status"] = "failed"
                    last_attempt["error_code"] = getattr(exc, "code", type(exc).__name__)
                last_attempt["finished_at"] = _now()
                last_attempt["elapsed_seconds"] = _elapsed(last_attempt["started_monotonic"])
                last_attempt.pop("started_monotonic", None)
                self._write_attempts(key, history)
            raise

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

    def _call(self, output_cls, prompt, system, prompt_args, key, messages, history, deadline):
        llm = self._get_llm()

        def bounded_wait(retry_state) -> float:
            return min(wait_deepseek(retry_state), max(0.0, deadline - time.monotonic()))

        @retry(
            retry=retry_if_exception(_is_transient),
            stop=stop_after_attempt(self.config.max_retries + 1),
            wait=bounded_wait,
            before_sleep=_before_sleep,
            reraise=True,
        )
        def attempt():
            if self.calls >= self.config.max_calls:
                raise CallBudgetExceeded(
                    f"reached DEEPSEEK_MAX_CALLS={self.config.max_calls} real API calls in this run"
                )
            if time.monotonic() >= deadline:
                raise JobDeadlineExceeded("DeepSeek call deadline elapsed before dispatch")
            self._wait_for_slot(deadline)
            if time.monotonic() >= deadline:
                raise JobDeadlineExceeded("DeepSeek call deadline elapsed before dispatch")

            started = time.monotonic()
            record = {
                "attempt": len(history["attempts"]) + 1,
                "request_fingerprint": key,
                "model": self.config.model,
                "status": "dispatching",
                "started_at": _now(),
                "started_monotonic": started,
                "input_bytes_upper_bound": _input_bytes(messages),
                "max_output_tokens": self.config.max_output_tokens,
                "connect_timeout_seconds": self.config.connect_timeout,
                "read_timeout_seconds": self.config.read_timeout,
                "job_timeout_seconds": self.config.job_timeout,
                "provider_usage": None,
            }
            history["attempts"].append(record)
            self._write_attempts(key, history)
            self.calls += 1
            self._last_api_at = started

            try:
                if isinstance(llm, DeepSeekClient):
                    llm.set_deadline(deadline)
                    response = llm.complete_json(messages)
                    record["provider_usage"] = llm.last_usage
                    result = output_cls.model_validate(response)
                else:
                    llm_kwargs = {"generation_config": {"system_instruction": system}} if system else {}
                    response = llm.structured_predict(output_cls, prompt, llm_kwargs=llm_kwargs, **prompt_args)
                    result = response if isinstance(response, output_cls) else output_cls.model_validate(response)
            except CorrectionError as exc:
                self._last_api_at = time.monotonic()
                record["provider_usage"] = getattr(llm, "last_usage", None)
                record["error_code"] = exc.code
                record["elapsed_seconds"] = _elapsed(started)
                if exc.code == "HTTP_429":
                    record["status"] = "rejected"
                elif exc.code in _UNKNOWN_CODES or exc.code.startswith("HTTP_5"):
                    record["status"] = "unknown_outcome"
                    record["finished_at"] = _now()
                    self._write_attempts(key, history)
                    raise UnknownOutcomeError(exc.code) from exc
                elif exc.code == "DEADLINE_NOT_STARTED":
                    record["status"] = "not_dispatched"
                    record["finished_at"] = _now()
                    self._write_attempts(key, history)
                    raise JobDeadlineExceeded("DeepSeek call deadline elapsed before dispatch") from exc
                elif exc.code == "INVALID_RESPONSE":
                    record["status"] = "invalid_response"
                    record["finished_at"] = _now()
                    self._write_attempts(key, history)
                    raise LLMOutputError("DeepSeek returned an invalid JSON response") from exc
                else:
                    record["status"] = "provider_error"
                record["finished_at"] = _now()
                self._write_attempts(key, history)
                raise
            except ValidationError as exc:
                self._last_api_at = time.monotonic()
                record["status"] = "invalid_response"
                record["error_code"] = "SCHEMA_MISMATCH"
                record["elapsed_seconds"] = _elapsed(started)
                record["finished_at"] = _now()
                self._write_attempts(key, history)
                raise LLMOutputError(
                    f"DeepSeek returned JSON that does not match {output_cls.__name__}: {exc}"
                ) from exc
            except Exception as exc:
                self._last_api_at = time.monotonic()
                record["status"] = "failed"
                record["error_code"] = type(exc).__name__
                record["elapsed_seconds"] = _elapsed(started)
                record["finished_at"] = _now()
                self._write_attempts(key, history)
                raise

            # Keep dispatching until the response cache is atomically published. A
            # crash in that gap is treated as unknown, avoiding a silent duplicate.
            self._last_api_at = time.monotonic()
            record["provider_usage"] = getattr(llm, "last_usage", None)
            return result, record

        return attempt()

    def _get_llm(self):
        if self._llm is None:
            if not self.config.api_key:
                raise LLMError("DEEPSEEK_API_KEY is not set in .env")
            self._llm = DeepSeekClient(
                model=self.config.model,
                api_key=self.config.api_key,
                timeout=(self.config.connect_timeout, self.config.read_timeout),
                max_tokens=self.config.max_output_tokens,
                temperature=0 if self.config.temperature is None else self.config.temperature,
            )
            self._pace_api = True
        return self._llm

    def _wait_for_slot(self, deadline: float) -> None:
        interval = float(self.config.min_interval or 0)
        if not self._pace_api or interval <= 0 or not self._last_api_at:
            return
        remain = interval - (time.monotonic() - self._last_api_at)
        if remain > 0:
            budget = deadline - time.monotonic()
            if remain >= budget:
                if budget > 0:
                    time.sleep(budget)
                raise JobDeadlineExceeded("DeepSeek call deadline elapsed while pacing")
            time.sleep(remain)

    # ------------------------------------------------------------------- cache

    def _path(self, key: str) -> Path:
        return self.config.llm_cache_dir / key[:2] / f"{key}.json"

    def _attempt_path(self, key: str) -> Path:
        return self.config.llm_cache_dir / "attempts" / f"{key}.json"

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

    def _read_attempts(self, key: str) -> dict:
        path = self._attempt_path(key)
        if not path.exists():
            return {"request_fingerprint": key, "model": self.config.model, "attempts": []}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if (
                not isinstance(data, dict)
                or data.get("request_fingerprint") != key
                or not isinstance(data.get("attempts"), list)
            ):
                raise ValueError("invalid attempt ledger")
            return data
        except (OSError, ValueError, TypeError) as exc:
            raise LLMError(f"cannot safely resume request with unreadable attempt metadata ({key[:12]})") from exc

    def _write_attempts(self, key: str, history: dict) -> None:
        path = self._attempt_path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        safe_history = deepcopy(history)
        for attempt in safe_history["attempts"]:
            attempt.pop("started_monotonic", None)
        write_json_atomic(path, safe_history)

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


def _deepseek_messages(output_cls: type[BaseModel], system: str, user_text: str) -> list[dict[str, str]]:
    schema = output_cls.model_json_schema()
    example = _json_example(schema, schema.get("$defs", {}))
    system_text = (
        f"{system}\n\nReturn exactly one valid json object matching this example shape:\n"
        f"{json.dumps(example, ensure_ascii=False)}\n"
        f"Follow this JSON Schema:\n{json.dumps(schema, ensure_ascii=False)}"
    )
    return [{"role": "system", "content": system_text}, {"role": "user", "content": user_text}]


def _input_bytes(messages: list[dict[str, str]]) -> int:
    return sum(len(message["content"].encode("utf-8")) for message in messages) + 256


def _check_context_budget(messages: list[dict[str, str]], config: GradingConfig) -> None:
    # Each UTF-8 byte can contribute at most one tokenizer token. Add the full output
    # allowance and a small protocol overhead; never silently truncate user content.
    estimated = _input_bytes(messages) + config.max_output_tokens
    if estimated > config.max_context_tokens:
        raise ContextLimitExceeded(
            f"request context upper bound {estimated} exceeds "
            f"DEEPSEEK_MAX_CONTEXT_TOKENS={config.max_context_tokens}; no input was sent"
        )


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _elapsed(started: float) -> float:
    return round(max(0.0, time.monotonic() - started), 3)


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
