"""Retrieval and grading metrics. Pure functions, no model calls."""

from __future__ import annotations

import math
import unicodedata
from collections.abc import Iterable, Sequence


def fold(text: str) -> str:
    text = unicodedata.normalize("NFD", (text or "").lower().replace("đ", "d"))
    return "".join(ch for ch in text if unicodedata.category(ch) != "Mn")


def is_relevant_hit(hit: dict, query: dict) -> bool:
    """A chunk is relevant when its file is allowed and its section matches a gold label."""
    files = query.get("relevant_files") or []
    if files and hit.get("file_name") not in files:
        return False
    section = fold(hit.get("section") or "")
    return any(fold(label) in section for label in query.get("relevant_sections") or [])


def first_relevant_rank(hits: Sequence[dict], query: dict) -> int | None:
    for hit in hits:
        if is_relevant_hit(hit, query):
            return int(hit.get("rank") or 0) or None
    return None


def hit_rate_at_k(hits: Sequence[dict], query: dict, k: int) -> float:
    return 1.0 if first_relevant_rank(hits[:k], query) is not None else 0.0


def mrr_at_k(hits: Sequence[dict], query: dict, k: int) -> float:
    rank = first_relevant_rank(hits[:k], query)
    return 0.0 if rank is None else 1.0 / rank


def mean(values: Iterable[float]) -> float:
    vals = list(values)
    return sum(vals) / len(vals) if vals else 0.0


def mae(predicted: Sequence[float], reference: Sequence[float]) -> float:
    if len(predicted) != len(reference):
        raise ValueError("predicted and reference must have the same length")
    if not predicted:
        return 0.0
    return mean(abs(p - r) for p, r in zip(predicted, reference))


def within_tolerance(predicted: Sequence[float], reference: Sequence[float], tol: float = 0.5) -> float:
    if len(predicted) != len(reference):
        raise ValueError("predicted and reference must have the same length")
    if not predicted:
        return 0.0
    return mean(1.0 if abs(p - r) <= tol + 1e-9 else 0.0 for p, r in zip(predicted, reference))


def pearson(xs: Sequence[float], ys: Sequence[float]) -> float | None:
    if len(xs) != len(ys) or len(xs) < 2:
        return None
    mx, my = mean(xs), mean(ys)
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    dx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    dy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if dx == 0 or dy == 0:
        return None
    return num / (dx * dy)
