"""KnowledgeBase: the upload API. Each user collection maps to one Chroma collection.

A future web backend only needs to call these methods:
create_collection / list_collections / delete_collection,
add_documents / list_documents / delete_document, retrieve.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic
from typing import Any
from uuid import uuid4

import chromadb
from chromadb.config import Settings as ChromaSettings
from llama_index.core import VectorStoreIndex
from llama_index.core.base.embeddings.base import BaseEmbedding
from llama_index.core.ingestion import IngestionPipeline
from llama_index.core.schema import NodeRelationship, RelatedNodeInfo
from llama_index.core.vector_stores import ExactMatchFilter, MetadataFilters
from llama_index.vector_stores.chroma import ChromaVectorStore

from src.rag.chunking import chunk_pages
from src.rag.config import CHUNKING_MODES, DOC_TYPES, RagConfig, get_config
from src.rag.parsers import SUPPORTED_EXTS, parse_document

CHROMA_PREFIX = "kb_"
_NAME_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9_-]{0,61}[A-Za-z0-9])?$")
_DOC_ID_CHARS = 16
_MIN_PREFIX = 4

# Only the section title is worth embedding; the rest is bookkeeping.
_EMBED_EXCLUDED = ["doc_id", "source_sha256", "file_name", "page", "doc_type", "chunk_index", "chunking", "added_at"]
_LLM_EXCLUDED = ["doc_id", "source_sha256", "doc_type", "chunk_index", "chunking", "added_at"]


class CollectionNotFoundError(LookupError):
    pass


class DocumentNotFoundError(LookupError):
    pass


def file_hash(path: str | Path) -> str:
    return file_sha256(path)[:_DOC_ID_CHARS]


def file_sha256(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def expand_paths(paths: Iterable[str | Path]) -> list[Path]:
    """Files are kept as given; directories expand to supported files inside them."""
    out: list[Path] = []
    for raw in paths:
        path = Path(raw).expanduser()
        if path.is_dir():
            out += sorted(p for p in path.rglob("*") if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS)
        else:
            out.append(path)
    return out


class KnowledgeBase:
    def __init__(
        self,
        config: RagConfig | None = None,
        embed_model: BaseEmbedding | None = None,
    ) -> None:
        self.config = config or get_config()
        self._embed_model = embed_model
        self.config.chroma_path.mkdir(parents=True, exist_ok=True)
        self.client = chromadb.PersistentClient(
            path=str(self.config.chroma_path),
            settings=ChromaSettings(anonymized_telemetry=False),
        )

    # ------------------------------------------------------------------ embedding

    @property
    def embed_model(self) -> BaseEmbedding:
        """Loaded lazily so list/delete never pay for loading bge-m3."""
        if self._embed_model is None:
            from llama_index.embeddings.huggingface import HuggingFaceEmbedding

            name = self.config.embedding_model
            kwargs: dict[str, Any] = {}
            if "e5" in name.lower():
                kwargs = {"query_instruction": "query: ", "text_instruction": "passage: "}
            self._embed_model = HuggingFaceEmbedding(
                model_name=name, device=self.config.embedding_device, **kwargs
            )
        return self._embed_model

    def _embedding_name(self) -> str:
        if self._embed_model is not None and getattr(self._embed_model, "model_name", None):
            return self._embed_model.model_name
        return self.config.embedding_model

    # ---------------------------------------------------------------- collections

    def create_collection(self, name: str, chunking: str | None = None, exist_ok: bool = False) -> dict:
        _validate_name(name)
        chunking = chunking or self.config.chunking
        if chunking not in CHUNKING_MODES:
            raise ValueError(f"chunking must be one of {CHUNKING_MODES}, got {chunking!r}")
        if self._exists(name):
            if exist_ok:
                return self._collection_info(name)
            raise ValueError(f"Collection {name!r} already exists")
        self.client.create_collection(
            CHROMA_PREFIX + name,
            metadata={
                "kb_name": name,
                "embedding_model": self._embedding_name(),
                "chunking": chunking,
                "chunk_size": self.config.chunk_size,
                "chunk_overlap": self.config.chunk_overlap,
                "generation_id": uuid4().hex,
                "created_at": _now(),
                "hnsw:space": "cosine",
            },
        )
        return self._collection_info(name)

    def list_collections(self) -> list[dict]:
        names = sorted(
            c.name[len(CHROMA_PREFIX):]
            for c in self.client.list_collections()
            if c.name.startswith(CHROMA_PREFIX)
        )
        return [self._collection_info(n) for n in names]

    def delete_collection(self, name: str) -> None:
        self._get(name)
        self.client.delete_collection(CHROMA_PREFIX + name)

    # ------------------------------------------------------------------ documents

    def add_documents(
        self,
        collection: str,
        paths: Iterable[str | Path],
        doc_type: str = "tai_lieu",
        *,
        max_file_bytes: int | None = None,
        max_pages: int | None = None,
        max_chunks: int | None = None,
        deadline_seconds: float | None = None,
    ) -> list[dict]:
        """Parse, chunk, embed and store files. Returns one report per file.

        A file whose content hash is already in the collection is skipped.
        A file that fails to parse is reported with status "error"; others continue.
        """
        if doc_type not in DOC_TYPES:
            raise ValueError(f"doc_type must be one of {DOC_TYPES}, got {doc_type!r}")
        started = monotonic()

        def check_deadline() -> None:
            if deadline_seconds is not None and monotonic() - started > deadline_seconds:
                raise TimeoutError("knowledge index deadline exceeded")

        chroma = self._get(collection)
        meta = chroma.metadata or {}
        self._check_embedding(collection, meta)
        chunking = meta.get("chunking", self.config.chunking)
        chunk_size = int(meta.get("chunk_size", self.config.chunk_size))
        chunk_overlap = int(meta.get("chunk_overlap", self.config.chunk_overlap))
        vector_store = ChromaVectorStore(chroma_collection=chroma)
        files = expand_paths(paths)
        # Load the model before the loop: a model failure is not a per-file error.
        embed_model = self.embed_model if files else None
        check_deadline()

        reports: list[dict] = []
        chunk_count = 0
        for path in files:
            report: dict[str, Any] = {"file": str(path), "file_name": path.name}
            try:
                check_deadline()
                if max_file_bytes is not None and path.stat().st_size > max_file_bytes:
                    raise ValueError("source exceeds file byte limit")
                source_sha256 = file_sha256(path)
                doc_id = source_sha256[:_DOC_ID_CHARS]
                report["doc_id"] = doc_id
                existing = chroma.get(where={"doc_id": doc_id}, limit=1, include=["metadatas"])
                if existing["ids"]:
                    report |= {
                        "status": "skipped",
                        "reason": f"already added as {existing['metadatas'][0].get('file_name')}",
                    }
                    reports.append(report)
                    continue

                pages = parse_document(path)
                if max_pages is not None and len(pages) > max_pages:
                    raise ValueError("source exceeds parsed page limit")
                nodes = chunk_pages(pages, chunking, chunk_size, chunk_overlap)
                if not nodes:
                    raise ValueError("chunking produced no chunks")
                if max_chunks is not None and chunk_count + len(nodes) > max_chunks:
                    raise ValueError("generation exceeds chunk limit")
                check_deadline()
                added_at = _now()
                for i, node in enumerate(nodes):
                    node.id_ = f"{doc_id}:{i:04d}"
                    node.metadata |= {
                        "doc_id": doc_id,
                        "source_sha256": source_sha256,
                        "file_name": path.name,
                        "doc_type": doc_type,
                        "chunk_index": i,
                        "chunking": chunking,
                        "added_at": added_at,
                    }
                    node.excluded_embed_metadata_keys = list(_EMBED_EXCLUDED)
                    node.excluded_llm_metadata_keys = list(_LLM_EXCLUDED)
                    # ref_doc_id = doc_id lets ChromaVectorStore.delete(doc_id) drop the whole file.
                    node.relationships[NodeRelationship.SOURCE] = RelatedNodeInfo(node_id=doc_id)

                IngestionPipeline(transformations=[embed_model], vector_store=vector_store).run(
                    nodes=nodes
                )
                check_deadline()
                chunk_count += len(nodes)
                report |= {"status": "added", "chunks": len(nodes), "pages": len(pages)}
            except Exception as exc:  # one bad upload must not abort the batch
                report |= {"status": "error", "error": f"{type(exc).__name__}: {exc}"}
            reports.append(report)
        return reports

    def list_documents(self, collection: str) -> list[dict]:
        chroma = self._get(collection)
        docs: dict[str, dict] = {}
        for meta in chroma.get(include=["metadatas"])["metadatas"] or []:
            doc_id = meta.get("doc_id")
            doc = docs.setdefault(
                doc_id,
                {
                    "doc_id": doc_id,
                    "sha256": meta.get("source_sha256") or doc_id,
                    "file_name": meta.get("file_name"),
                    "doc_type": meta.get("doc_type"),
                    "chunks": 0,
                    "pages": set(),
                    "added_at": meta.get("added_at"),
                },
            )
            doc["chunks"] += 1
            if "page" in meta:
                doc["pages"].add(meta["page"])
        out = []
        for doc in docs.values():
            doc["pages"] = len(doc["pages"]) or None
            out.append(doc)
        return sorted(out, key=lambda d: (d["added_at"] or "", d["file_name"] or ""))

    def manifest(self, collection: str) -> dict:
        """Stable source/config identity for cache invalidation and provenance."""
        info = self._collection_info(collection)
        chunk_ids = sorted(self._get(collection).get(include=["metadatas"])["ids"])
        return {
            "generation_id": info["generation_id"],
            "embedding_model": info["embedding_model"],
            "chunking": info["chunking"],
            "chunk_size": info["chunk_size"],
            "chunk_overlap": info["chunk_overlap"],
            "chunk_ids": chunk_ids,
            "documents": [
                {
                    "doc_id": item["doc_id"],
                    "sha256": item["sha256"],
                    "file_name": item["file_name"],
                    "doc_type": item["doc_type"],
                    "chunks": item["chunks"],
                    "pages": item["pages"],
                }
                for item in sorted(self.list_documents(collection), key=lambda value: value["doc_id"])
            ],
        }

    def delete_document(self, collection: str, doc_id: str) -> dict:
        """Delete a document by doc_id or a unique prefix of it (>= 4 chars)."""
        docs = self.list_documents(collection)
        matches = [d for d in docs if d["doc_id"] == doc_id]
        if not matches and len(doc_id) >= _MIN_PREFIX:
            matches = [d for d in docs if d["doc_id"].startswith(doc_id)]
        if not matches:
            raise DocumentNotFoundError(f"No document {doc_id!r} in collection {collection!r}")
        if len(matches) > 1:
            ids = ", ".join(d["doc_id"] for d in matches)
            raise DocumentNotFoundError(f"Prefix {doc_id!r} is ambiguous: {ids}")
        doc = matches[0]
        ChromaVectorStore(chroma_collection=self._get(collection)).delete(doc["doc_id"])
        return doc

    # ------------------------------------------------------------------ retrieval

    def retrieve(
        self,
        collection: str,
        query: str,
        top_k: int | None = None,
        doc_type: str | None = None,
    ) -> list[dict]:
        chroma = self._get(collection)
        self._check_embedding(collection, chroma.metadata or {})
        if not query.strip():
            raise ValueError("query must not be empty")
        if chroma.count() == 0:
            return []
        filters = None
        if doc_type is not None:
            if doc_type not in DOC_TYPES:
                raise ValueError(f"doc_type must be one of {DOC_TYPES}, got {doc_type!r}")
            filters = MetadataFilters(filters=[ExactMatchFilter(key="doc_type", value=doc_type)])
        index = VectorStoreIndex.from_vector_store(
            ChromaVectorStore(chroma_collection=chroma), embed_model=self.embed_model
        )
        retriever = index.as_retriever(similarity_top_k=top_k or self.config.top_k, filters=filters)
        hits = []
        for rank, hit in enumerate(retriever.retrieve(query), start=1):
            meta = hit.node.metadata
            hits.append(
                {
                    "rank": rank,
                    "score": hit.score,
                    "chunk_id": hit.node.node_id,
                    "doc_id": meta.get("doc_id"),
                    "file_name": meta.get("file_name"),
                    "page": meta.get("page"),
                    "section": meta.get("section") or "",
                    "doc_type": meta.get("doc_type"),
                    "text": hit.node.get_content(),
                }
            )
        return hits

    def get_chunk(self, collection: str, chunk_id: str) -> dict | None:
        """Read one exact indexed chunk without loading the embedding model."""
        if not re.fullmatch(r"[a-f0-9]{16}:\d{4,}", chunk_id or ""):
            return None
        chroma = self._get(collection)
        result = chroma.get(ids=[chunk_id], include=["documents", "metadatas"])
        if not result.get("ids"):
            return None
        meta = (result.get("metadatas") or [{}])[0] or {}
        text = (result.get("documents") or [None])[0]
        if not isinstance(text, str):
            return None
        return {
            "chunk_id": result["ids"][0],
            "text": text,
            "doc_id": meta.get("doc_id"),
            "source_sha256": meta.get("source_sha256"),
            "file_name": meta.get("file_name"),
            "page": meta.get("page"),
            "section": meta.get("section") or "",
            "doc_type": meta.get("doc_type"),
        }

    # -------------------------------------------------------------------- helpers

    def _exists(self, name: str) -> bool:
        return any(c.name == CHROMA_PREFIX + name for c in self.client.list_collections())

    def _get(self, name: str):
        _validate_name(name)
        if not self._exists(name):
            raise CollectionNotFoundError(
                f"Collection {name!r} does not exist. Create it first: python -m src.cli kb create {name}"
            )
        return self.client.get_collection(CHROMA_PREFIX + name)

    def _collection_info(self, name: str) -> dict:
        chroma = self._get(name)
        meta = chroma.metadata or {}
        doc_ids = {m.get("doc_id") for m in chroma.get(include=["metadatas"])["metadatas"] or []}
        return {
            "name": name,
            "chunking": meta.get("chunking"),
            "embedding_model": meta.get("embedding_model"),
            "chunk_size": meta.get("chunk_size"),
            "chunk_overlap": meta.get("chunk_overlap"),
            "generation_id": meta.get("generation_id"),
            "created_at": meta.get("created_at"),
            "documents": len(doc_ids),
            "chunks": chroma.count(),
        }

    def _check_embedding(self, name: str, meta: dict) -> None:
        stored = meta.get("embedding_model")
        current = self._embedding_name()
        if stored and stored != current:
            raise ValueError(
                f"Collection {name!r} was built with embedding {stored!r} but the current "
                f"model is {current!r}. Set EMBEDDING_MODEL={stored} or use another collection."
            )


def _validate_name(name: str) -> None:
    if not _NAME_RE.match(name or ""):
        raise ValueError(
            f"Invalid collection name {name!r}: use 1-63 letters, digits, '_' or '-', "
            "starting and ending with a letter or digit"
        )


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
