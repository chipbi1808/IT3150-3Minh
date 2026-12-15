"""Retrieval benchmark: hit_rate and MRR at k = 1, 3, 5.

Relevance is labeled by Markdown section, not by chunk id, so the same gold
file works for heading and window chunking. Expected ids are the chunks whose
section matches the gold labels; LlamaIndex `RetrieverEvaluator` then scores
hit_rate and MRR against those ids.

    python -m src.eval.eval_retrieval --chunking heading --embedding BAAI/bge-m3
    python -m src.eval.eval_retrieval --chunking window --embedding intfloat/multilingual-e5-small
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from llama_index.core import VectorStoreIndex
from llama_index.core.evaluation import RetrieverEvaluator
from llama_index.vector_stores.chroma import ChromaVectorStore

from src.eval.dataset import BENCHMARK_DIR, docs_dir, load_retrieval, validate_retrieval_labels
from src.eval.kb import default_collection, ensure_collection, make_kb
from src.eval.metrics import hit_rate_at_k, is_relevant_hit, mean, mrr_at_k
from src.rag.config import CHUNKING_MODES, ROOT


def list_chunks(kb, collection: str) -> list[dict]:
    chroma = kb._get(collection)
    payload = chroma.get(include=["metadatas"])
    rows = []
    for chunk_id, meta in zip(payload.get("ids") or [], payload.get("metadatas") or []):
        meta = meta or {}
        rows.append(
            {
                "chunk_id": chunk_id,
                "file_name": meta.get("file_name"),
                "section": meta.get("section") or "",
            }
        )
    return rows


def expected_chunk_ids(chunks: list[dict], query: dict) -> list[str]:
    return [chunk["chunk_id"] for chunk in chunks if is_relevant_hit(chunk, query)]


def make_retriever(kb, collection: str, top_k: int):
    chroma = kb._get(collection)
    kb._check_embedding(collection, chroma.metadata or {})
    index = VectorStoreIndex.from_vector_store(
        ChromaVectorStore(chroma_collection=chroma), embed_model=kb.embed_model
    )
    return index.as_retriever(similarity_top_k=top_k)


def evaluate_retrieval(kb, collection: str, spec: dict, ks: list[int] | None = None) -> dict:
    ks = ks or spec["ks"]
    top_k = max(ks)
    chunks = list_chunks(kb, collection)
    evaluators = {
        k: RetrieverEvaluator.from_metric_names(["hit_rate", "mrr"], retriever=make_retriever(kb, collection, k))
        for k in ks
    }
    rows = []
    mismatches = 0
    for query in spec["queries"]:
        hits = kb.retrieve(collection, query["query"], top_k=top_k)
        expected = expected_chunk_ids(chunks, query)
        row = {
            "id": query["id"],
            "query": query["query"],
            "relevant_sections": query["relevant_sections"],
            "expected_ids": expected,
            "hits": [
                {
                    "rank": h["rank"],
                    "chunk_id": h["chunk_id"],
                    "file_name": h["file_name"],
                    "section": h["section"],
                    "score": h["score"],
                }
                for h in hits
            ],
        }
        for k in ks:
            if not expected:
                hit = mrr = 0.0
            else:
                result = evaluators[k].evaluate(query["query"], expected_ids=expected)
                scores = result.metric_vals_dict
                hit = float(scores["hit_rate"])
                mrr = float(scores["mrr"])
            # Same gold labels, scored two ways: section match vs RetrieverEvaluator ids.
            if hit != hit_rate_at_k(hits, query, k) or abs(mrr - mrr_at_k(hits, query, k)) > 1e-9:
                mismatches += 1
            row[f"hit_rate@{k}"] = hit
            row[f"mrr@{k}"] = mrr
        rows.append(row)

    summary = {"n": len(rows), "ks": ks, "metric_mismatches": mismatches}
    for k in ks:
        summary[f"hit_rate@{k}"] = mean(r[f"hit_rate@{k}"] for r in rows)
        summary[f"mrr@{k}"] = mean(r[f"mrr@{k}"] for r in rows)
    return {
        "evaluator": "RetrieverEvaluator",
        "metrics": ["hit_rate", "mrr"],
        "summary": summary,
        "queries": rows,
    }


def write_csv(path: Path, result: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    ks = result["summary"]["ks"]
    fieldnames = ["id", "query", *[f"hit_rate@{k}" for k in ks], *[f"mrr@{k}" for k in ks], "top_section", "top_file"]
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for row in result["queries"]:
            top = row["hits"][0] if row["hits"] else {}
            writer.writerow(
                {
                    "id": row["id"],
                    "query": row["query"],
                    **{f"hit_rate@{k}": row[f"hit_rate@{k}"] for k in ks},
                    **{f"mrr@{k}": row[f"mrr@{k}"] for k in ks},
                    "top_section": top.get("section", ""),
                    "top_file": top.get("file_name", ""),
                }
            )
        writer.writerow(
            {
                "id": "MEAN",
                "query": "",
                **{f"hit_rate@{k}": result["summary"][f"hit_rate@{k}"] for k in ks},
                **{f"mrr@{k}": result["summary"][f"mrr@{k}"] for k in ks},
                "top_section": "",
                "top_file": "",
            }
        )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Evaluate retrieval on the ML sample benchmark")
    parser.add_argument("--benchmark-dir", default=str(BENCHMARK_DIR))
    parser.add_argument("--chunking", choices=CHUNKING_MODES, default=None)
    parser.add_argument("--embedding", default=None, help="override EMBEDDING_MODEL")
    parser.add_argument("--device", default=None, help="override EMBEDDING_DEVICE")
    parser.add_argument("--collection", default=None, help="default: eval_<chunking>_<embedding>")
    parser.add_argument("--chroma", default=None, help="override CHROMA_PATH")
    parser.add_argument("--rebuild", action="store_true", help="drop and recreate the eval collection")
    parser.add_argument("--ks", type=int, nargs="+", default=None)
    parser.add_argument("--out", default=None, help="CSV path; default outputs/eval/retrieval_<collection>.csv")
    parser.add_argument("--json", action="store_true", help="print the full result as JSON")
    return parser


def main(argv: list[str] | None = None, kb=None) -> int:
    args = build_parser().parse_args(argv)
    benchmark_dir = Path(args.benchmark_dir)
    spec = load_retrieval(benchmark_dir=benchmark_dir)
    directory = docs_dir(spec, benchmark_dir)
    problems = validate_retrieval_labels(spec, directory)
    if problems:
        print("benchmark label errors:", file=sys.stderr)
        for item in problems:
            print(f"  {item}", file=sys.stderr)
        return 1

    kb = kb or make_kb(
        chroma_path=args.chroma,
        embedding_model=args.embedding,
        embedding_device=args.device,
        chunking=args.chunking,
    )
    chunking = args.chunking or kb.config.chunking
    collection = args.collection or default_collection(chunking, kb._embedding_name())
    info = ensure_collection(kb, collection, directory, chunking=chunking, rebuild=args.rebuild)
    result = evaluate_retrieval(kb, collection, spec, ks=args.ks)
    result["collection"] = info
    result["embedding_model"] = kb._embedding_name()

    out = Path(args.out) if args.out else ROOT / "outputs" / "eval" / f"retrieval_{collection}.csv"
    write_csv(out, result)
    json_path = out.with_suffix(".json")
    json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.json:
        print(json.dumps(result["summary"], ensure_ascii=False, indent=2))
    else:
        print(
            f"collection {collection}: chunking={info['chunking']} "
            f"embedding={kb._embedding_name()} docs={info['documents']} chunks={info['chunks']} "
            f"evaluator={result['evaluator']}"
        )
        summary = result["summary"]
        for k in summary["ks"]:
            hit = summary[f"hit_rate@{k}"]
            mrr = summary[f"mrr@{k}"]
            print(f"k={k:<2}  hit_rate={hit:.3f}  mrr={mrr:.3f}")
        if summary["metric_mismatches"]:
            print(f"warning: {summary['metric_mismatches']} RetrieverEvaluator/section mismatches", file=sys.stderr)
        print(f"wrote {out}")
        print(f"wrote {json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
