"""Load the ML sample benchmark and turn grading samples into exam.md text."""

from __future__ import annotations

import json
import re
from pathlib import Path

from src.eval.ocr import ocr_noise
from src.rag.config import ROOT
from src.rag.parsers import parse_document

BENCHMARK_DIR = ROOT / "data" / "benchmark"
_HEADING = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t#]*$", re.MULTILINE)


class BenchmarkError(ValueError):
    pass


def load_json(path: str | Path) -> dict:
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BenchmarkError(f"cannot read {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise BenchmarkError(f"{path}: expected a JSON object")
    return data


def retrieval_path(benchmark_dir: str | Path = BENCHMARK_DIR) -> Path:
    return Path(benchmark_dir) / "retrieval.json"


def grading_path(benchmark_dir: str | Path = BENCHMARK_DIR) -> Path:
    return Path(benchmark_dir) / "grading.json"


def docs_dir(spec: dict, benchmark_dir: str | Path = BENCHMARK_DIR) -> Path:
    return Path(benchmark_dir) / spec.get("docs_dir", "docs")


def list_docs(directory: str | Path) -> list[Path]:
    directory = Path(directory)
    files = sorted(p for p in directory.iterdir() if p.is_file() and p.suffix.lower() in {".md", ".markdown", ".txt"})
    if not files:
        raise BenchmarkError(f"no markdown documents in {directory}")
    return files


def doc_sections(path: str | Path) -> list[str]:
    text = parse_document(path)[0].text
    return [m.group(2).strip() for m in _HEADING.finditer(text)]


def load_retrieval(path: str | Path | None = None, benchmark_dir: str | Path = BENCHMARK_DIR) -> dict:
    spec = load_json(path or retrieval_path(benchmark_dir))
    queries = spec.get("queries")
    if not isinstance(queries, list) or not queries:
        raise BenchmarkError("retrieval.json: missing queries")
    ids = [q.get("id") for q in queries]
    if len(ids) != len(set(ids)):
        raise BenchmarkError("retrieval.json: duplicate query ids")
    for q in queries:
        if not q.get("query") or not q.get("relevant_sections"):
            raise BenchmarkError(f"retrieval query {q.get('id')}: query and relevant_sections are required")
    spec["ks"] = [int(k) for k in spec.get("ks") or [1, 3, 5]]
    return spec


def load_grading(path: str | Path | None = None, benchmark_dir: str | Path = BENCHMARK_DIR) -> dict:
    spec = load_json(path or grading_path(benchmark_dir))
    questions = spec.get("questions")
    samples = spec.get("samples")
    if not isinstance(questions, list) or not questions:
        raise BenchmarkError("grading.json: missing questions")
    if not isinstance(samples, list) or not samples:
        raise BenchmarkError("grading.json: missing samples")
    by_id = {}
    for q in questions:
        qid = q.get("id")
        if not qid or qid in by_id:
            raise BenchmarkError(f"grading.json: bad question id {qid!r}")
        if not q.get("question") or q.get("max_score") is None:
            raise BenchmarkError(f"grading question {qid}: question and max_score are required")
        by_id[qid] = q
    seen: set[str] = set()
    for sample in samples:
        sid = sample.get("id")
        if not sid or sid in seen:
            raise BenchmarkError(f"grading.json: bad sample id {sid!r}")
        seen.add(sid)
        qid = sample.get("question_id")
        if qid not in by_id:
            raise BenchmarkError(f"sample {sid}: unknown question_id {qid!r}")
        max_score = float(by_id[qid]["max_score"])
        score = float(sample.get("reference_score"))
        if not 0 <= score <= max_score:
            raise BenchmarkError(f"sample {sid}: reference_score {score} outside [0, {max_score}]")
        if sample.get("band") not in {"full", "partial", "wrong"}:
            raise BenchmarkError(f"sample {sid}: band must be full, partial or wrong")
        if not str(sample.get("answer") or "").strip():
            raise BenchmarkError(f"sample {sid}: empty answer")
        sample["answer_ocr"] = ocr_noise(sample["answer"], seed=sid)
    spec["questions_by_id"] = by_id
    return spec


def render_exam(
    sample: dict,
    question: dict,
    *,
    variant: str = "clean",
    collection: str = "ml101",
    exam_id: str | None = None,
) -> str:
    if variant not in {"clean", "ocr"}:
        raise ValueError("variant must be clean or ocr")
    answer = sample["answer_ocr"] if variant == "ocr" else sample["answer"]
    eid = exam_id or f"{sample['id']}_{variant}"
    return (
        f"# Bài làm\n\n"
        f"- exam_id: {eid}\n"
        f"- collection: {collection}\n"
        f"- sample_id: {sample['id']}\n"
        f"- variant: {variant}\n"
        f"- band: {sample['band']}\n\n"
        f"## Câu 1\n\n"
        f"**Đề bài:** {question['question']}\n\n"
        f"**Điểm tối đa:** {question['max_score']}\n\n"
        f"**Bài làm:**\n\n"
        f"{answer}\n"
    )


def validate_retrieval_labels(spec: dict, directory: str | Path) -> list[str]:
    """Return human-readable problems: unknown files or section labels that never appear."""
    files = {p.name: p for p in list_docs(directory)}
    sections = {name: set(doc_sections(path)) for name, path in files.items()}
    all_sections = set().union(*sections.values()) if sections else set()
    problems: list[str] = []
    for query in spec["queries"]:
        for name in query.get("relevant_files") or []:
            if name not in files:
                problems.append(f"{query['id']}: unknown file {name}")
        pool = set()
        for name in query.get("relevant_files") or files:
            pool |= sections.get(name, set())
        if not pool:
            pool = all_sections
        for label in query["relevant_sections"]:
            if label not in pool:
                problems.append(f"{query['id']}: section {label!r} not found in labeled files")
    return problems
