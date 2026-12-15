"""Day-1 smoke test: parse one PDF, embed with bge-m3, store in Chroma, retrieve.

Run from the repository root:
    .venv/bin/python scripts/smoke_rag.py
    .venv/bin/python scripts/smoke_rag.py knowledge/ml_notes_sample.pdf
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# NLTK refuses caches whose path has a group/world-writable ancestor.
# The HUST workspace uses umask 002, so keep NLTK data under the home directory.
NLTK_DIR = Path.home() / "nltk_data"
NLTK_DIR.mkdir(parents=True, exist_ok=True)
NLTK_DIR.chmod(0o700)
os.environ["NLTK_DATA"] = str(NLTK_DIR)

import chromadb
import nltk
import pymupdf
from llama_index.core import Document, StorageContext, VectorStoreIndex
from llama_index.core.node_parser import SentenceSplitter
from llama_index.core.settings import Settings
from llama_index.embeddings.huggingface import HuggingFaceEmbedding
from llama_index.vector_stores.chroma import ChromaVectorStore

from src.rag.config import get_config  # noqa: E402

QUERY = "Phân biệt supervised learning và unsupervised learning"


def pick_pdf(argv: list[str]) -> Path:
    if len(argv) > 1:
        path = Path(argv[1])
        if not path.is_absolute():
            path = (Path.cwd() / path).resolve()
        if not path.is_file():
            raise FileNotFoundError(f"PDF not found: {path}")
        return path

    knowledge = get_config().knowledge_dir
    pdfs = sorted(knowledge.glob("*.pdf"))
    if not pdfs:
        raise FileNotFoundError(f"No PDF in {knowledge}")
    return pdfs[0]


def pdf_to_markdown(pdf_path: Path) -> str:
    doc = pymupdf.open(pdf_path)
    try:
        markdown = doc.to_markdown()
    finally:
        doc.close()
    if not markdown or not markdown.strip():
        raise RuntimeError(f"Empty Markdown from {pdf_path}")
    return markdown


def ensure_nltk() -> None:
    nltk.data.path.insert(0, str(NLTK_DIR))
    for package in ("stopwords", "punkt_tab"):
        nltk.download(package, download_dir=str(NLTK_DIR), quiet=True)
        target = NLTK_DIR / ("corpora" if package == "stopwords" else "tokenizers")
        if target.exists():
            for path in [target, *target.rglob("*")]:
                path.chmod(0o700 if path.is_dir() else 0o600)


def main() -> int:
    ensure_nltk()
    cfg = get_config()
    pdf_path = pick_pdf(sys.argv)
    markdown = pdf_to_markdown(pdf_path)

    splitter = SentenceSplitter(chunk_size=256, chunk_overlap=32)
    nodes = splitter.get_nodes_from_documents(
        [
            Document(
                text=markdown,
                metadata={
                    "file_name": pdf_path.name,
                    "doc_type": "tai_lieu",
                },
            )
        ]
    )
    if not nodes:
        raise RuntimeError("Chunking produced no nodes")

    embed_model = HuggingFaceEmbedding(
        model_name=cfg.embedding_model,
        device=cfg.embedding_device,
    )
    Settings.embed_model = embed_model
    Settings.llm = None

    cfg.chroma_path.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=str(cfg.chroma_path))
    collection = client.get_or_create_collection("day1_smoke")
    vector_store = ChromaVectorStore(chroma_collection=collection)
    storage_context = StorageContext.from_defaults(vector_store=vector_store)

    index = VectorStoreIndex(
        nodes,
        storage_context=storage_context,
        embed_model=embed_model,
    )
    retriever = index.as_retriever(similarity_top_k=min(3, len(nodes)))
    hits = retriever.retrieve(QUERY)

    print(f"pdf: {pdf_path}")
    print(f"markdown_chars: {len(markdown)}")
    print(f"chunks: {len(nodes)}")
    print(f"embedding_model: {cfg.embedding_model}")
    print(f"chroma_path: {cfg.chroma_path}")
    print(f"query: {QUERY}")
    print(f"hits: {len(hits)}")
    for i, hit in enumerate(hits, start=1):
        preview = " ".join(hit.node.get_content().split())[:240]
        score = hit.score if hit.score is not None else float("nan")
        print(f"--- hit {i} score={score:.4f} ---")
        print(preview)

    if not hits:
        raise RuntimeError("Retriever returned no hits")
    print("SMOKE_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
