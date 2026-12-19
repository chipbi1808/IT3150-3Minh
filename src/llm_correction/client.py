"""DeepSeek JSON mode with bounded, validated responses and no implicit retries."""

import math
import os
import re
import time
import asyncio

import requests
from urllib3.util import Timeout

from src.contracts.io import loads_json
from .prompts import messages
from .protection import validate_edits

ENDPOINT = "https://api.deepseek.com/chat/completions"
MAX_RESPONSE_BYTES = 2 * 1024 * 1024


class CorrectionError(Exception):
    """Sanitized provider failure; fatal authentication errors stop later calls."""

    def __init__(self, code, *, fatal=False):
        super().__init__(code)
        self.code = code
        self.fatal = fatal


class CorrectionConfigError(ValueError):
    """Missing or invalid DeepSeek correction configuration before any request."""


def validate_deepseek_config(*, api_key=None, model=None):
    """Validate DeepSeek API key and model name without creating an HTTP session."""
    api_key = os.environ.get("DEEPSEEK_API_KEY", "") if api_key is None else api_key
    model = os.environ.get("DEEPSEEK_MODEL", "deepseek-flash") if model is None else model
    if (not isinstance(api_key, str) or not api_key.strip()
            or any(ord(c) < 33 or ord(c) == 127 for c in api_key)):
        raise CorrectionConfigError("Set DEEPSEEK_API_KEY to a valid API key")
    if not isinstance(model, str) or not re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", model):
        raise CorrectionConfigError("Invalid DEEPSEEK_MODEL")
    return api_key, model


class DeepSeekClient:
    def __init__(self, *, api_key=None, model=None, timeout=(10, 90), max_tokens=4096,
                 temperature=0, session=None):
        api_key, model = validate_deepseek_config(api_key=api_key, model=model)
        if (not isinstance(timeout, (tuple, list)) or len(timeout) != 2
                or any(type(t) not in (int, float) or not math.isfinite(t) or t <= 0 for t in timeout)):
            raise ValueError("Timeouts must be positive finite connect/read seconds")
        if type(max_tokens) is not int or not 1 <= max_tokens <= 16384:
            raise ValueError("max_tokens must be an integer in [1, 16384]")
        if (type(temperature) not in (int, float) or not math.isfinite(temperature)
                or not 0 <= temperature <= 2):
            raise ValueError("temperature must be a finite number in [0, 2]")
        self._key, self.model = api_key, model
        self.timeout, self.max_tokens, self.temperature = tuple(timeout), max_tokens, float(temperature)
        self.last_usage = None
        self.request_deadline = None
        self._owns_session = session is None
        self._session = requests.Session() if session is None else session
        if self._owns_session:
            # Do not let .netrc replace the explicit bearer credential.
            self._session.trust_env = False

    def close(self):
        if self._owns_session:
            self._session.close()

    def set_deadline(self, deadline):
        """Set the current grading call's absolute monotonic deadline."""
        self.request_deadline = deadline

    def correct(self, records):
        result = self.complete_json(messages(records))
        try:
            if set(result) != {"edits"}:
                raise ValueError("Invalid edit object")
            allowed = {s["span_id"] for record in records for s in record["spans"]}
            validate_edits(result["edits"], allowed)
            return result["edits"]
        except ValueError:
            raise CorrectionError("INVALID_RESPONSE") from None

    def complete_json(self, chat_messages, *, deadline=None):
        """Return one complete JSON object; callers validate their own contract."""
        # Official contract: https://api-docs.deepseek.com/guides/json_mode/
        # https://api-docs.deepseek.com/api/create-chat-completion/
        self.last_usage = None
        request = self.request_payload(chat_messages)
        deadline = self.request_deadline if deadline is None else deadline
        try:
            headers = {"Authorization": "Bearer " + self._key}
            if deadline is not None and self._owns_session:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise CorrectionError("DEADLINE_NOT_STARTED")
                data = asyncio.run(asyncio.wait_for(
                    self._request_with_deadline(request, headers, deadline), timeout=remaining
                ))
            else:
                timeout = self.timeout
                if deadline is not None:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise CorrectionError("DEADLINE_NOT_STARTED")
                    timeout = Timeout(
                        connect=min(self.timeout[0], remaining),
                        read=min(self.timeout[1], remaining),
                        total=remaining,
                    )
                with self._session.post(ENDPOINT, json=request, headers=headers,
                                        timeout=timeout, allow_redirects=False, stream=True) as response:
                    if response.status_code in (401, 403):
                        raise CorrectionError("AUTH_ERROR", fatal=True)
                    if response.status_code != 200:
                        raise CorrectionError(f"HTTP_{response.status_code}")
                    data = bytearray()
                    for chunk in response.iter_content(chunk_size=8192):
                        data.extend(chunk)
                        if len(data) > MAX_RESPONSE_BYTES:
                            raise CorrectionError("INVALID_RESPONSE")
            envelope = loads_json(data.decode("utf-8"))
            if (not isinstance(envelope, dict) or not isinstance(envelope.get("choices"), list)
                    or len(envelope["choices"]) != 1):
                raise ValueError("Invalid choices")
            self.last_usage = _validated_usage(envelope.get("usage"))
            choice = envelope["choices"][0]
            if (not isinstance(choice, dict) or choice.get("finish_reason") != "stop"
                    or not isinstance(choice.get("message"), dict)
                    or choice["message"].get("role") != "assistant"):
                raise ValueError("Incomplete response")
            content = choice["message"].get("content")
            if not isinstance(content, str) or not content.strip():
                raise ValueError("Empty response")
            result = loads_json(content)
            if not isinstance(result, dict):
                raise ValueError("Expected JSON object")
            return result
        except TimeoutError:
            raise CorrectionError("NETWORK_ERROR") from None
        except requests.RequestException:
            raise CorrectionError("NETWORK_ERROR") from None
        except (ValueError, UnicodeError):
            raise CorrectionError("INVALID_RESPONSE") from None

    def request_payload(self, chat_messages):
        """Expose the effective JSON request for local OCR experiment auditing."""
        return {"model": self.model, "messages": chat_messages,
                "response_format": {"type": "json_object"}, "stream": False,
                "thinking": {"type": "disabled"}, "temperature": self.temperature,
                "max_tokens": self.max_tokens}

    async def _request_with_deadline(self, request, headers, deadline):
        """Use cancellable async I/O for a real grading call's wall-clock deadline."""
        import httpx

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise CorrectionError("DEADLINE_NOT_STARTED")
        timeout = httpx.Timeout(
            connect=min(self.timeout[0], remaining),
            read=min(self.timeout[1], remaining),
            write=min(self.timeout[0], remaining),
            pool=min(self.timeout[0], remaining),
        )
        try:
            async with httpx.AsyncClient(timeout=timeout, follow_redirects=False, trust_env=False) as client:
                async with client.stream("POST", ENDPOINT, json=request, headers=headers) as response:
                    if response.status_code in (401, 403):
                        raise CorrectionError("AUTH_ERROR", fatal=True)
                    if response.status_code != 200:
                        raise CorrectionError(f"HTTP_{response.status_code}")
                    data = bytearray()
                    async for chunk in response.aiter_bytes():
                        data.extend(chunk)
                        if len(data) > MAX_RESPONSE_BYTES:
                            raise CorrectionError("INVALID_RESPONSE")
                    return data
        except httpx.RequestError:
            raise CorrectionError("NETWORK_ERROR") from None


def _validated_usage(value):
    """Keep only documented numeric usage metadata; never persist response text."""
    if not isinstance(value, dict):
        return None
    fields = ("prompt_tokens", "completion_tokens", "total_tokens",
              "prompt_cache_hit_tokens", "prompt_cache_miss_tokens")
    usage = {key: value[key] for key in fields
             if type(value.get(key)) is int and value[key] >= 0}
    details = value.get("prompt_tokens_details")
    if isinstance(details, dict):
        for key in ("cached_tokens", "prompt_cache_hit_tokens", "prompt_cache_miss_tokens"):
            item = details.get(key)
            if type(item) is int and item >= 0:
                usage[key] = item
    return usage or None
