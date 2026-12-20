"""DeepSeek grading settings, caches and call budget loaded from environment / .env."""

from __future__ import annotations

import os
import math
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

from src.rag.config import ROOT

load_dotenv()


def _env_path(name: str, default: str) -> Path:
    path = Path(os.getenv(name, default)).expanduser()
    return path if path.is_absolute() else ROOT / path


def _env_temperature() -> float | None:
    raw = os.getenv("DEEPSEEK_TEMPERATURE", "0").strip()
    return float(raw) if raw else None


def _env_flag(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name, "").strip()
    return float(raw) if raw else default


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    return int(raw) if raw else default


@dataclass(frozen=True)
class GradingConfig:
    model: str = field(default_factory=lambda: os.getenv("DEEPSEEK_MODEL", "deepseek-flash"))
    api_key: str | None = field(default_factory=lambda: os.getenv("DEEPSEEK_API_KEY") or None)
    temperature: float | None = field(default_factory=_env_temperature)
    max_output_tokens: int = field(default_factory=lambda: _env_int("DEEPSEEK_MAX_OUTPUT_TOKENS", 8192))
    max_retries: int = field(default_factory=lambda: _env_int("DEEPSEEK_MAX_RETRIES", 2))
    # 0 disables pacing (tests inject a fake LLM, so this never sleeps there).
    min_interval: float = field(default_factory=lambda: _env_float("DEEPSEEK_MIN_INTERVAL", 0))
    # Upper bound on real API calls for one StructuredLLM instance; cache hits do not count.
    max_calls: int = field(default_factory=lambda: _env_int("DEEPSEEK_MAX_CALLS", 10))
    connect_timeout: float = field(default_factory=lambda: _env_float("DEEPSEEK_CONNECT_TIMEOUT", 10))
    read_timeout: float = field(default_factory=lambda: _env_float("DEEPSEEK_READ_TIMEOUT", 90))
    # Caps one StructuredLLM.predict call, including explicit 429 retries/backoff.
    job_timeout: float = field(default_factory=lambda: _env_float("DEEPSEEK_JOB_TIMEOUT", 180))
    # UTF-8 bytes provide a conservative upper bound for input token count.
    max_context_tokens: int = field(default_factory=lambda: _env_int("DEEPSEEK_MAX_CONTEXT_TOKENS", 120000))
    # Offline: only cached responses are allowed, a cache miss raises instead of calling DeepSeek.
    offline: bool = field(default_factory=lambda: _env_flag("DEEPSEEK_OFFLINE"))
    llm_cache_dir: Path = field(default_factory=lambda: _env_path("LLM_CACHE_DIR", "storage/cache/llm"))
    rubric_cache_dir: Path = field(default_factory=lambda: _env_path("RUBRIC_CACHE_DIR", "storage/cache/rubrics"))

    def __post_init__(self) -> None:
        if not isinstance(self.model, str) or not self.model.strip():
            raise ValueError("DEEPSEEK_MODEL must be a non-empty string")
        if self.temperature is not None and (
            type(self.temperature) not in (int, float)
            or not math.isfinite(self.temperature)
            or not 0 <= self.temperature <= 2
        ):
            raise ValueError("DEEPSEEK_TEMPERATURE must be finite and in [0, 2]")
        if type(self.max_output_tokens) is not int or not 1 <= self.max_output_tokens <= 16384:
            raise ValueError("DEEPSEEK_MAX_OUTPUT_TOKENS must be an integer in [1, 16384]")
        if type(self.max_retries) is not int or self.max_retries < 0:
            raise ValueError("DEEPSEEK_MAX_RETRIES must be a non-negative integer")
        if type(self.max_calls) is not int or self.max_calls < 0:
            raise ValueError("DEEPSEEK_MAX_CALLS must be a non-negative integer")
        if type(self.max_context_tokens) is not int or self.max_context_tokens <= self.max_output_tokens:
            raise ValueError("DEEPSEEK_MAX_CONTEXT_TOKENS must exceed max output tokens")
        for name in ("min_interval", "connect_timeout", "read_timeout", "job_timeout"):
            value = getattr(self, name)
            if (
                type(value) not in (int, float)
                or not math.isfinite(value)
                or (value < 0 if name == "min_interval" else value <= 0)
            ):
                qualifier = "non-negative" if name == "min_interval" else "positive"
                raise ValueError(f"{name} must be a {qualifier} finite number")


def get_grading_config(**overrides) -> GradingConfig:
    return GradingConfig(**overrides)
