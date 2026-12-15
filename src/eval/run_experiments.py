"""Day-5 experiment runner: retrieval grid, grading modes, combined CSV tables.

    python -m src.eval.run_experiments --retrieval
    python -m src.eval.run_experiments --grading --cache-dir storage/eval --max-calls 200
    python -m src.eval.run_experiments --summarize
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from src.eval import eval_grading, eval_retrieval
from src.eval.kb import default_collection
from src.rag.config import CHUNKING_MODES, ROOT

EMBEDDINGS = ("BAAI/bge-m3", "intfloat/multilingual-e5-small")
GRADE_COLLECTION = "eval_grade"
DEFAULT_OUT = ROOT / "outputs" / "eval"
DEFAULT_CACHE = ROOT / "storage" / "eval"


def retrieval_jobs() -> list[tuple[str, str]]:
    return [(chunking, embedding) for chunking in CHUNKING_MODES for embedding in EMBEDDINGS]


def retrieval_csv_name(chunking: str, embedding: str) -> str:
    return f"retrieval_{default_collection(chunking, embedding)}.csv"


def _load_json(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def summarize_retrieval(out_dir: Path) -> Path:
    rows = []
    for path in sorted(out_dir.glob("retrieval_*.json")):
        if path.name.startswith("retrieval_summary"):
            continue
        data = _load_json(path)
        if not data or "summary" not in data:
            continue
        info = data.get("collection") or {}
        summary = data["summary"]
        row = {
            "chunking": info.get("chunking", ""),
            "embedding": data.get("embedding_model") or info.get("embedding_model", ""),
            "collection": info.get("name", ""),
            "documents": info.get("documents", ""),
            "chunks": info.get("chunks", ""),
            "n": summary.get("n", ""),
            "evaluator": data.get("evaluator", ""),
        }
        for key, value in summary.items():
            if key.startswith("hit_rate@") or key.startswith("mrr@"):
                row[key] = value
        rows.append(row)

    metric_cols = sorted({k for row in rows for k in row if k.startswith(("hit_rate@", "mrr@"))}, key=_metric_key)
    fieldnames = ["chunking", "embedding", "collection", "documents", "chunks", "n", "evaluator", *metric_cols]
    path = out_dir / "retrieval_summary.csv"
    _write_table(path, fieldnames, rows)
    (out_dir / "retrieval_summary.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return path


def summarize_grading(out_dir: Path) -> Path:
    rows = []
    sample_rows = []
    for path in sorted(out_dir.glob("grading_*.json")):
        if path.name.startswith("grading_summary") or path.name == "grading_all.json":
            continue
        data = _load_json(path)
        if not data or "variants" not in data:
            continue
        gap = data.get("ocr_gap") or {}
        usage = data.get("llm_usage") or {}
        for variant, block in data["variants"].items():
            summary = block.get("summary") or {}
            rows.append(
                {
                    "mode": data.get("mode", ""),
                    "variant": variant,
                    "collection": data.get("collection", ""),
                    "model": data.get("model", ""),
                    "n": summary.get("n", ""),
                    "mae": summary.get("mae", ""),
                    "within_0_5": summary.get("within_0_5", ""),
                    "pearson": summary.get("pearson", ""),
                    "needs_review": summary.get("needs_review", ""),
                    "mae_clean_vs_ocr": gap.get("mae_clean_vs_ocr", ""),
                    "within_0_5_clean_vs_ocr": gap.get("within_0_5_clean_vs_ocr", ""),
                    "api_calls": usage.get("api_calls", ""),
                    "cache_hits": usage.get("cache_hits", ""),
                    "source": path.name,
                }
            )
            sample_rows.extend(block.get("samples") or [])

    fieldnames = [
        "mode",
        "variant",
        "collection",
        "model",
        "n",
        "mae",
        "within_0_5",
        "pearson",
        "needs_review",
        "mae_clean_vs_ocr",
        "within_0_5_clean_vs_ocr",
        "api_calls",
        "cache_hits",
        "source",
    ]
    path = out_dir / "grading_summary.csv"
    _write_table(path, fieldnames, rows)
    (out_dir / "grading_summary.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    if sample_rows:
        sample_fields = [
            "sample_id",
            "question_id",
            "band",
            "variant",
            "mode",
            "reference_score",
            "predicted_score",
            "abs_error",
            "within_0_5",
            "status",
            "max_score",
            "collection",
        ]
        _write_table(out_dir / "grading_all.csv", sample_fields, sample_rows)
    return path


def _metric_key(name: str) -> tuple:
    kind, _, raw_k = name.partition("@")
    try:
        k = int(raw_k)
    except ValueError:
        k = 0
    return (0 if kind == "hit_rate" else 1, k)


def _write_table(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def run_retrieval(args) -> int:
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    for chunking, embedding in retrieval_jobs():
        csv_path = out_dir / retrieval_csv_name(chunking, embedding)
        json_path = csv_path.with_suffix(".json")
        if args.reuse and json_path.is_file():
            data = _load_json(json_path) or {}
            if data.get("evaluator") == "RetrieverEvaluator":
                print(f"reuse {json_path.name}")
                continue
        argv = [
            "--chunking",
            chunking,
            "--embedding",
            embedding,
            "--out",
            str(csv_path),
        ]
        if args.device:
            argv += ["--device", args.device]
        if args.chroma:
            argv += ["--chroma", args.chroma]
        if args.rebuild:
            argv.append("--rebuild")
        print(f"== retrieval chunking={chunking} embedding={embedding}")
        code = eval_retrieval.main(argv)
        if code != 0:
            return code
    path = summarize_retrieval(out_dir)
    print(f"wrote {path}")
    return 0


def run_grading(args) -> int:
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    cache_dir = Path(args.cache_dir)
    modes = args.modes or list(eval_grading.MODES)
    for mode in modes:
        tag = f"grading_{mode}_{args.variant}_{args.collection}"
        out = out_dir / f"{tag}.csv"
        argv = [
            "--mode",
            mode,
            "--variant",
            args.variant,
            "--collection",
            args.collection,
            "--cache-dir",
            str(cache_dir),
            "--max-calls",
            str(args.max_calls),
            "--out",
            str(out),
        ]
        if args.chunking:
            argv += ["--chunking", args.chunking]
        if args.embedding:
            argv += ["--embedding", args.embedding]
        if args.device:
            argv += ["--device", args.device]
        if args.chroma:
            argv += ["--chroma", args.chroma]
        if args.rebuild:
            argv.append("--rebuild")
        if args.top_k is not None:
            argv += ["--top-k", str(args.top_k)]
        if args.limit is not None:
            argv += ["--limit", str(args.limit)]
        if args.offline:
            argv.append("--offline")
        print(f"== grading mode={mode} variant={args.variant} collection={args.collection}")
        code = eval_grading.main(argv)
        if code != 0:
            summarize_grading(out_dir)
            return code
    path = summarize_grading(out_dir)
    print(f"wrote {path}")
    all_csv = out_dir / "grading_all.csv"
    if all_csv.is_file():
        print(f"wrote {all_csv}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run day-5 retrieval and grading experiments")
    parser.add_argument("--retrieval", action="store_true", help="2 chunking × 2 embedding, RetrieverEvaluator")
    parser.add_argument("--grading", action="store_true", help="no-rag / rag / rag-rubric on clean and OCR answers")
    parser.add_argument("--summarize", action="store_true", help="only rebuild combined CSV tables from existing JSON")
    parser.add_argument("--reuse", action="store_true", help="skip retrieval configs already scored by RetrieverEvaluator")
    parser.add_argument("--rebuild", action="store_true")
    parser.add_argument("--modes", nargs="+", choices=eval_grading.MODES, default=None)
    parser.add_argument("--variant", choices=eval_grading.VARIANTS, default="both")
    parser.add_argument("--collection", default=GRADE_COLLECTION)
    parser.add_argument("--chunking", default="heading")
    parser.add_argument("--embedding", default="BAAI/bge-m3")
    parser.add_argument("--device", default=None)
    parser.add_argument("--chroma", default=None)
    parser.add_argument("--top-k", type=int, default=None)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--max-calls", type=int, default=200)
    parser.add_argument("--cache-dir", default=str(DEFAULT_CACHE))
    parser.add_argument("--out-dir", default=str(DEFAULT_OUT))
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not (args.retrieval or args.grading or args.summarize):
        build_parser().print_help()
        return 2

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    if args.retrieval:
        code = run_retrieval(args)
        if code != 0:
            return code
    if args.grading:
        code = run_grading(args)
        if code != 0:
            return code
    if args.summarize or args.retrieval or args.grading:
        retrieval_csv = summarize_retrieval(out_dir)
        grading_csv = summarize_grading(out_dir)
        print(f"wrote {retrieval_csv}")
        print(f"wrote {grading_csv}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
