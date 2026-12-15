"""DeepSeek grading settings, caches and call budget loaded from environment / .env."""

from __future__ import annotations

import os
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


@dataclass(frozen=True)
class GradingConfig:
    model: str = field(default_factory=lambda: os.getenv("DEEPSEEK_MODEL", "deepseek-flash"))
    api_key: str | None = field(default_factory=lambda: os.getenv("DEEPSEEK_API_KEY") or None)
    temperature: float | None = field(default_factory=_env_temperature)
    max_output_tokens: int = field(default_factory=lambda: int(os.getenv("DEEPSEEK_MAX_OUTPUT_TOKENS", "8192")))
    max_retries: int = field(default_factory=lambda: int(os.getenv("DEEPSEEK_MAX_RETRIES", "2")))
    # 0 disables pacing (tests inject a fake LLM, so this never sleeps there).
    min_interval: float = field(default_factory=lambda: _env_float("DEEPSEEK_MIN_INTERVAL", 0))
    # Upper bound on real API calls per process; cache hits do not count.
    max_calls: int = field(default_factory=lambda: int(os.getenv("DEEPSEEK_MAX_CALLS", "10")))
    # Offline: only cached responses are allowed, a cache miss raises instead of calling DeepSeek.
    offline: bool = field(default_factory=lambda: _env_flag("DEEPSEEK_OFFLINE"))
    llm_cache_dir: Path = field(default_factory=lambda: _env_path("LLM_CACHE_DIR", "storage/cache/llm"))
    rubric_cache_dir: Path = field(default_factory=lambda: _env_path("RUBRIC_CACHE_DIR", "storage/cache/rubrics"))


def get_grading_config(**overrides) -> GradingConfig:
    return GradingConfig(**overrides)
