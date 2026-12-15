"""RAG settings loaded from environment / .env."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

ROOT = Path(__file__).resolve().parents[2]

CHUNKING_MODES = ("heading", "window")
DOC_TYPES = ("tai_lieu", "dap_an", "rubric")


def _env_path(name: str, default: str) -> Path:
    path = Path(os.getenv(name, default)).expanduser()
    return path if path.is_absolute() else ROOT / path


@dataclass(frozen=True)
class RagConfig:
    embedding_model: str = field(default_factory=lambda: os.getenv("EMBEDDING_MODEL", "BAAI/bge-m3"))
    embedding_device: str = field(default_factory=lambda: os.getenv("EMBEDDING_DEVICE", "cpu"))
    chroma_path: Path = field(default_factory=lambda: _env_path("CHROMA_PATH", "storage/chroma"))
    knowledge_dir: Path = field(default_factory=lambda: _env_path("KNOWLEDGE_DIR", "knowledge"))
    chunking: str = field(default_factory=lambda: os.getenv("CHUNKING", "heading"))
    # Token budget per chunk. "heading" splits on Markdown headings first and only
    # falls back to this size for long sections; "window" uses it directly.
    chunk_size: int = field(default_factory=lambda: int(os.getenv("CHUNK_SIZE", "512")))
    chunk_overlap: int = field(default_factory=lambda: int(os.getenv("CHUNK_OVERLAP", "64")))
    top_k: int = field(default_factory=lambda: int(os.getenv("TOP_K", "5")))

    def __post_init__(self) -> None:
        if self.chunking not in CHUNKING_MODES:
            raise ValueError(f"CHUNKING must be one of {CHUNKING_MODES}, got {self.chunking!r}")
        if not 0 <= self.chunk_overlap < self.chunk_size:
            raise ValueError("CHUNK_OVERLAP must be >= 0 and smaller than CHUNK_SIZE")


def get_config(**overrides) -> RagConfig:
    return RagConfig(**overrides)
