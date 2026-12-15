"""Grading settings (Gemini, caches, call budget) loaded from environment / .env."""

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
    raw = os.getenv("GEMINI_TEMPERATURE", "0").strip()
    return float(raw) if raw else None


def _env_flag(name: str) -> bool:
    return os.getenv(name, "").strip().lower() in {"1", "true", "yes", "on"}


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name, "").strip()
    return float(raw) if raw else default


@dataclass(frozen=True)
class GradingConfig:
    model: str = field(default_factory=lambda: os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"))
    api_key: str | None = field(
        default_factory=lambda: os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY") or None
    )
    # None = let the model use its own default (empty GEMINI_TEMPERATURE).
    temperature: float | None = field(default_factory=_env_temperature)
    max_output_tokens: int = field(default_factory=lambda: int(os.getenv("GEMINI_MAX_OUTPUT_TOKENS", "8192")))
    max_retries: int = field(default_factory=lambda: int(os.getenv("GEMINI_MAX_RETRIES", "2")))
    # Free Flash-Lite is 15 requests/minute. 4.2s keeps a grading run under that cap.
    # 0 disables pacing (tests inject a fake LLM, so this never sleeps there).
    min_interval: float = field(default_factory=lambda: _env_float("GEMINI_MIN_INTERVAL", 4.2))
    # Upper bound on real API calls per process; cache hits do not count.
    max_calls: int = field(default_factory=lambda: int(os.getenv("GEMINI_MAX_CALLS", "10")))
    # Offline: only cached responses are allowed, a cache miss raises instead of calling Gemini.
    offline: bool = field(default_factory=lambda: _env_flag("GEMINI_OFFLINE"))
    llm_cache_dir: Path = field(default_factory=lambda: _env_path("LLM_CACHE_DIR", "storage/cache/llm"))
    rubric_cache_dir: Path = field(default_factory=lambda: _env_path("RUBRIC_CACHE_DIR", "storage/cache/rubrics"))


def get_grading_config(**overrides) -> GradingConfig:
    return GradingConfig(**overrides)
