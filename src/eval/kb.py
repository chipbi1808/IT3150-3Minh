"""Build or reuse a knowledge-base collection for a benchmark run."""

from __future__ import annotations

from pathlib import Path

from src.eval.dataset import BenchmarkError, list_docs
from src.rag.config import CHUNKING_MODES, RagConfig, get_config
from src.rag.knowledge_base import KnowledgeBase


def embedding_slug(name: str) -> str:
    return "".join(ch if ch.isalnum() else "_" for ch in name.lower()).strip("_")


def default_collection(chunking: str, embedding_model: str) -> str:
    slug = embedding_slug(embedding_model)[:40]
    name = f"eval_{chunking}_{slug}"
    return name[:63]


def make_kb(
    *,
    chroma_path: str | Path | None = None,
    embedding_model: str | None = None,
    embedding_device: str | None = None,
    chunking: str | None = None,
    embed_model=None,
    config: RagConfig | None = None,
) -> KnowledgeBase:
    if config is None:
        overrides = {}
        if chroma_path is not None:
            overrides["chroma_path"] = Path(chroma_path)
        if embedding_model is not None:
            overrides["embedding_model"] = embedding_model
        if embedding_device is not None:
            overrides["embedding_device"] = embedding_device
        if chunking is not None:
            overrides["chunking"] = chunking
        config = get_config(**overrides) if overrides else get_config()
    return KnowledgeBase(config=config, embed_model=embed_model)


def ensure_collection(
    kb: KnowledgeBase,
    name: str,
    docs: str | Path,
    *,
    chunking: str | None = None,
    rebuild: bool = False,
) -> dict:
    chunking = chunking or kb.config.chunking
    if chunking not in CHUNKING_MODES:
        raise ValueError(f"chunking must be one of {CHUNKING_MODES}, got {chunking!r}")
    existing = {c["name"]: c for c in kb.list_collections()}
    if name in existing and rebuild:
        kb.delete_collection(name)
        existing.pop(name)
    if name not in existing:
        kb.create_collection(name, chunking=chunking)
    reports = kb.add_documents(name, list_docs(docs))
    failed = [r for r in reports if r["status"] == "error"]
    if failed:
        detail = "; ".join(f"{r['file_name']}: {r['error']}" for r in failed)
        raise BenchmarkError(f"failed to add benchmark documents: {detail}")
    return kb._collection_info(name)
