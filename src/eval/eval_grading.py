"""Grading benchmark: MAE and ±0.5 match rate against reference scores.

Modes:
  no-rag      no retrieved context, no generated rubric
  rag         retrieved chunks, no generated rubric
  rag-rubric  retrieved chunks and a generated rubric

    python -m src.eval.eval_grading --mode no-rag --variant both --collection eval_grade --cache-dir storage/eval
    python -m src.eval.eval_grading --mode rag --variant both --collection eval_grade --cache-dir storage/eval
    python -m src.eval.eval_grading --mode rag-rubric --variant both --collection eval_grade --cache-dir storage/eval --max-calls 160
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from src.eval.dataset import BENCHMARK_DIR, docs_dir, load_grading, render_exam
from src.eval.kb import ensure_collection, make_kb
from src.eval.metrics import mae, mean, pearson, within_tolerance
from src.grading.config import get_grading_config
from src.grading.grader import Grader
from src.grading.llm import LLMError, StructuredLLM
from src.pipeline.exam_parser import parse_exam_text
from src.rag.config import ROOT
from src.rubric.generator import RubricGenerator

MODES = ("no-rag", "rag", "rag-rubric")
VARIANTS = ("clean", "ocr", "both")


def grade_sample(sample: dict, question: dict, *, kb, llm, collection: str, mode: str, variant: str, top_k: int | None):
    exam = parse_exam_text(
        render_exam(sample, question, variant=variant, collection=collection),
        f"{sample['id']}_{variant}.md",
    )
    qa = exam.questions[0]
    hits = [] if mode == "no-rag" else kb.retrieve(collection, qa.question, top_k=top_k)
    rubric = None
    if mode == "rag-rubric":
        rubric = RubricGenerator(llm, kb=kb).get(collection, qa, hits).rubric
    grade = Grader(llm).grade(qa, rubric, hits)
    predicted = grade.total_score
    reference = float(sample["reference_score"])
    return {
        "sample_id": sample["id"],
        "question_id": sample["question_id"],
        "band": sample["band"],
        "variant": variant,
        "mode": mode,
        "reference_score": reference,
        "predicted_score": predicted,
        "abs_error": abs(predicted - reference),
        "within_0_5": abs(predicted - reference) <= 0.5,
        "status": grade.status,
        "max_score": question["max_score"],
        "collection": collection,
    }


def summarize(rows: list[dict]) -> dict:
    predicted = [r["predicted_score"] for r in rows]
    reference = [r["reference_score"] for r in rows]
    return {
        "n": len(rows),
        "mae": mae(predicted, reference),
        "within_0_5": within_tolerance(predicted, reference, 0.5),
        "pearson": pearson(predicted, reference),
        "needs_review": sum(1 for r in rows if r["status"] != "ok"),
    }


def ocr_gap(clean_rows: list[dict], ocr_rows: list[dict]) -> dict:
    by_id = {r["sample_id"]: r for r in ocr_rows}
    deltas = []
    for row in clean_rows:
        other = by_id.get(row["sample_id"])
        if other is None:
            continue
        deltas.append(abs(row["predicted_score"] - other["predicted_score"]))
    return {
        "n": len(deltas),
        "mae_clean_vs_ocr": mean(deltas),
        "within_0_5_clean_vs_ocr": mean(1.0 if d <= 0.5 else 0.0 for d in deltas) if deltas else 0.0,
    }


def evaluate_grading(
    spec: dict,
    *,
    kb,
    llm: StructuredLLM,
    collection: str,
    mode: str,
    variant: str,
    top_k: int | None = None,
    limit: int | None = None,
    progress: bool = False,
) -> dict:
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    variants = ["clean", "ocr"] if variant == "both" else [variant]
    samples = spec["samples"][:limit] if limit else spec["samples"]
    questions = spec["questions_by_id"]
    by_variant: dict[str, list[dict]] = {}
    for var in variants:
        rows = []
        for sample in samples:
            row = grade_sample(
                sample,
                questions[sample["question_id"]],
                kb=kb,
                llm=llm,
                collection=collection,
                mode=mode,
                variant=var,
                top_k=top_k,
            )
            rows.append(row)
            if progress:
                print(
                    f"{mode} {var} {row['sample_id']}  "
                    f"{row['predicted_score']:g}/{row['reference_score']:g}  "
                    f"err={row['abs_error']:g}  {row['status']}",
                    flush=True,
                )
        by_variant[var] = rows

    result = {
        "mode": mode,
        "variant": variant,
        "collection": collection,
        "model": llm.model_name,
        "llm_usage": {"api_calls": llm.calls, "cache_hits": llm.cache_hits},
        "variants": {var: {"summary": summarize(rows), "samples": rows} for var, rows in by_variant.items()},
    }
    if "clean" in by_variant and "ocr" in by_variant:
        result["ocr_gap"] = ocr_gap(by_variant["clean"], by_variant["ocr"])
    return result


def write_csv(path: Path, result: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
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
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for block in result["variants"].values():
            for row in block["samples"]:
                writer.writerow(row)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Evaluate grading on the ML sample benchmark")
    parser.add_argument("--benchmark-dir", default=str(BENCHMARK_DIR))
    parser.add_argument("--mode", choices=MODES, default="rag-rubric")
    parser.add_argument("--variant", choices=VARIANTS, default="clean")
    parser.add_argument("--collection", default=None, help="default: the benchmark collection name")
    parser.add_argument("--chunking", default=None)
    parser.add_argument("--embedding", default=None)
    parser.add_argument("--device", default=None)
    parser.add_argument("--chroma", default=None)
    parser.add_argument("--rebuild", action="store_true")
    parser.add_argument("--top-k", type=int, default=None)
    parser.add_argument("--limit", type=int, default=None, help="grade only the first N samples")
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--max-calls", type=int, default=None)
    parser.add_argument("--cache-dir", default=None, help="override LLM_CACHE_DIR and RUBRIC_CACHE_DIR parent")
    parser.add_argument("--out", default=None)
    parser.add_argument("--json", action="store_true")
    return parser


def _llm(args) -> StructuredLLM:
    overrides: dict = {}
    if args.offline:
        overrides["offline"] = True
    if args.max_calls is not None:
        overrides["max_calls"] = args.max_calls
    if args.cache_dir:
        root = Path(args.cache_dir)
        overrides["llm_cache_dir"] = root / "llm"
        overrides["rubric_cache_dir"] = root / "rubrics"
    return StructuredLLM(get_grading_config(**overrides))


def main(argv: list[str] | None = None, kb=None, llm: StructuredLLM | None = None) -> int:
    args = build_parser().parse_args(argv)
    benchmark_dir = Path(args.benchmark_dir)
    spec = load_grading(benchmark_dir=benchmark_dir)
    collection = args.collection or spec.get("collection") or "ml101"
    kb = kb or make_kb(
        chroma_path=args.chroma,
        embedding_model=args.embedding,
        embedding_device=args.device,
        chunking=args.chunking,
    )
    try:
        ensure_collection(
            kb,
            collection,
            docs_dir(spec, benchmark_dir),
            chunking=args.chunking or kb.config.chunking,
            rebuild=args.rebuild,
        )
        llm = llm or _llm(args)
        result = evaluate_grading(
            spec,
            kb=kb,
            llm=llm,
            collection=collection,
            mode=args.mode,
            variant=args.variant,
            top_k=args.top_k,
            limit=args.limit,
            progress=not args.json,
        )
    except (LLMError, ValueError, LookupError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        from google.genai.errors import APIError

        if not isinstance(exc, APIError):
            raise
        print(f"error: Gemini {exc.code} {exc.status}: {exc.message}", file=sys.stderr)
        print("cached answers are kept; rerun the same command to resume.", file=sys.stderr)
        return 1

    tag = f"grading_{args.mode}_{args.variant}_{collection}"
    out = Path(args.out) if args.out else ROOT / "outputs" / "eval" / f"{tag}.csv"
    write_csv(out, result)
    json_path = out.with_suffix(".json")
    json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.json:
        payload = {k: v for k, v in result.items() if k != "variants"}
        payload["summaries"] = {var: block["summary"] for var, block in result["variants"].items()}
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"mode={args.mode} variant={args.variant} collection={collection} model={result['model']}")
        for var, block in result["variants"].items():
            s = block["summary"]
            pearson_txt = "-" if s["pearson"] is None else f"{s['pearson']:.3f}"
            print(
                f"{var:<5}  n={s['n']}  MAE={s['mae']:.3f}  "
                f"within±0.5={s['within_0_5']:.3f}  pearson={pearson_txt}  "
                f"needs_review={s['needs_review']}"
            )
        if "ocr_gap" in result:
            gap = result["ocr_gap"]
            print(
                f"ocr    MAE(clean, ocr)={gap['mae_clean_vs_ocr']:.3f}  "
                f"within±0.5={gap['within_0_5_clean_vs_ocr']:.3f}"
            )
        usage = result["llm_usage"]
        print(f"gemini {usage['api_calls']} API calls, {usage['cache_hits']} cache hits")
        print(f"wrote {out}")
        print(f"wrote {json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
