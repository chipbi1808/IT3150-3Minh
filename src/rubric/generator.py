"""Rubric generator with a per-(collection, question) cache.

- If the collection holds `rubric` or `dap_an` documents relevant to the question,
  they are given to the model first and it must keep the teacher's split of points
  (source = "document").
- Otherwise the rubric is built from the retrieved course chunks (source = "generated").

Cached rubrics are plain JSON files in RUBRIC_CACHE_DIR/<collection>/<question_hash>.json.
A teacher can edit one by hand; it is used as-is on the next run.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path

from pydantic import BaseModel, ValidationError

from src.contracts.io import fingerprint, write_json_atomic
from src.grading.config import GradingConfig
from src.grading.llm import StructuredLLM
from src.grading.prompts import RUBRIC_PROMPT, RUBRIC_SYSTEM, format_context
from src.grading.schemas import Rubric
from src.grading.validator import check_rubric
from src.pipeline.exam_parser import QuestionAnswer

log = logging.getLogger(__name__)

REFERENCE_TYPES = ("rubric", "dap_an")


class RubricRecord(BaseModel):
    collection: str
    question_hash: str
    question: str
    max_score: float
    source: str
    model: str
    created_at: str
    input_fingerprint: str
    context_chunk_ids: list[str]
    issues: list[str]
    rubric: Rubric


class RubricGenerator:
    def __init__(self, llm: StructuredLLM, kb=None, config: GradingConfig | None = None) -> None:
        self.llm = llm
        self.kb = kb
        self.config = config or llm.config

    def cache_path(self, collection: str, qa: QuestionAnswer) -> Path:
        return self.config.rubric_cache_dir / collection / f"{qa.question_hash}.json"

    def get(
        self,
        collection: str,
        qa: QuestionAnswer,
        hits: Sequence[dict],
        refresh: bool = False,
    ) -> RubricRecord:
        """`hits` are the chunks retrieved for the question (any doc_type)."""
        path = self.cache_path(collection, qa)
        context = self._reference_hits(collection, qa) + [h for h in hits if h["doc_type"] not in REFERENCE_TYPES]
        context = _dedupe(context)
        # Read the snapshot after retrieval so deletions during retrieval are caught.
        collection_manifest = self.kb.manifest(collection) if self.kb is not None else None
        stale_chunk_ids: list[str] = []
        if collection_manifest is not None:
            current_chunk_ids = set(collection_manifest["chunk_ids"])
            stale_chunk_ids = sorted({h["chunk_id"] for h in context if h["chunk_id"] not in current_chunk_ids})
            context = [h for h in context if h["chunk_id"] in current_chunk_ids]
        chunk_ids = [h["chunk_id"] for h in context]
        prompt_args = {
            "question": qa.question,
            "max_score": f"{qa.max_score:g}",
            "context": format_context(context),
        }
        user_text = RUBRIC_PROMPT.format(**prompt_args)
        identity = {
            "collection_manifest": collection_manifest,
            "context_chunk_ids": chunk_ids,
            "llm_cache_key": self.llm.cache_key(Rubric, RUBRIC_SYSTEM, user_text),
        }
        input_fingerprint = fingerprint(identity)
        if not refresh:
            cached = self._load(path, collection, qa, input_fingerprint, chunk_ids)
            if cached is not None:
                return cached

        draft = self.llm.predict(
            Rubric,
            RUBRIC_PROMPT,
            system=RUBRIC_SYSTEM,
            refresh=refresh,
            **prompt_args,
        )
        rubric, issues = check_rubric(draft, qa.max_score, chunk_ids)
        if stale_chunk_ids:
            issues.insert(0, f"rubric: ignored chunks no longer in current knowledge snapshot: {stale_chunk_ids}")

        reference_ids = {h["chunk_id"] for h in context if h["doc_type"] in REFERENCE_TYPES}
        cited = {e for c in rubric.criteria for e in c.evidence}
        record = RubricRecord(
            collection=collection,
            question_hash=qa.question_hash,
            question=qa.question,
            max_score=qa.max_score,
            source="document" if cited & reference_ids else "generated",
            model=self.llm.model_name,
            created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            input_fingerprint=input_fingerprint,
            context_chunk_ids=chunk_ids,
            issues=issues,
            rubric=rubric,
        )
        write_json_atomic(path, record.model_dump(mode="json"))
        return record

    def _reference_hits(self, collection: str, qa: QuestionAnswer) -> list[dict]:
        """Top chunks of uploaded answer keys / rubrics, searched separately so course docs cannot crowd them out."""
        if self.kb is None:
            return []
        out: list[dict] = []
        for doc_type in REFERENCE_TYPES:
            out += self.kb.retrieve(collection, qa.question, top_k=2, doc_type=doc_type)
        return out

    def _load(
        self,
        path: Path,
        collection: str,
        qa: QuestionAnswer,
        input_fingerprint: str,
        context_chunk_ids: list[str],
    ) -> RubricRecord | None:
        if not path.exists():
            return None
        try:
            record = RubricRecord.model_validate_json(path.read_text(encoding="utf-8"))
        except (OSError, ValidationError) as exc:
            log.warning("ignoring invalid rubric cache %s: %s", path, exc)
            return None
        if (
            record.collection != collection
            or record.question_hash != qa.question_hash
            or record.question != qa.question
            or record.max_score != qa.max_score
            or record.model != self.llm.model_name
            or record.input_fingerprint != input_fingerprint
            or record.context_chunk_ids != context_chunk_ids
        ):
            log.info("ignoring stale rubric cache %s", path)
            return None
        # A hand-edited rubric may no longer sum to max_score; fix it without calling the model.
        rubric, issues = check_rubric(record.rubric, qa.max_score, context_chunk_ids)
        if issues:
            record = record.model_copy(update={"rubric": rubric, "issues": record.issues + issues})
        return record


def _dedupe(hits: Sequence[dict]) -> list[dict]:
    seen: set[str] = set()
    out = []
    for h in hits:
        if h["chunk_id"] not in seen:
            seen.add(h["chunk_id"])
            out.append(h)
    return out
