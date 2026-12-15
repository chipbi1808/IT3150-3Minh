"""Command line entry point. This is the "upload" UI until the web app exists.

    python -m src.cli kb create ml101 [--chunking heading|window]
    python -m src.cli kb collections
    python -m src.cli kb add ml101 docs/*.pdf docs/ [--doc-type tai_lieu|dap_an|rubric]
    python -m src.cli kb list ml101
    python -m src.cli kb delete ml101 <doc_id or prefix>
    python -m src.cli kb drop ml101 --yes
    python -m src.cli retrieve ml101 "câu hỏi" [--top-k 5] [--doc-type dap_an] [--json]
    python -m src.cli parse file.pdf [--out file.md]
    python -m src.cli grade --exam data/mock/exam_01.md [--collection ml101] [--out outputs/]
                            [--top-k 5] [--refresh-rubric] [--offline] [--max-calls N]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from src.rag.config import CHUNKING_MODES, DOC_TYPES


def _kb():
    # Imported lazily so `--help` and `parse` stay fast.
    from src.rag.knowledge_base import KnowledgeBase

    return KnowledgeBase()


def _print_json(data) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def cmd_create(args) -> int:
    info = _kb().create_collection(args.name, chunking=args.chunking, exist_ok=args.exist_ok)
    print(
        f"collection {info['name']}: chunking={info['chunking']} "
        f"embedding={info['embedding_model']} documents={info['documents']}"
    )
    return 0


def cmd_collections(args) -> int:
    rows = _kb().list_collections()
    if args.json:
        _print_json(rows)
        return 0
    if not rows:
        print("no collections. Create one: python -m src.cli kb create <name>")
        return 0
    print(f"{'NAME':<20} {'CHUNKING':<9} {'DOCS':>5} {'CHUNKS':>7}  EMBEDDING")
    for r in rows:
        print(f"{r['name']:<20} {r['chunking']:<9} {r['documents']:>5} {r['chunks']:>7}  {r['embedding_model']}")
    return 0


def cmd_add(args) -> int:
    reports = _kb().add_documents(args.name, args.paths, doc_type=args.doc_type)
    failed = not reports or any(r["status"] == "error" for r in reports)
    if args.json:
        _print_json(reports)
        return 1 if failed else 0
    if not reports:
        print("no supported files found", file=sys.stderr)
    for r in reports:
        if r["status"] == "added":
            print(f"added    {r['doc_id']}  {r['file_name']}  ({r['chunks']} chunks, {r['pages']} pages)")
        elif r["status"] == "skipped":
            print(f"skipped  {r['doc_id']}  {r['file_name']}  ({r['reason']})")
        else:
            print(f"error    {r.get('doc_id', '-'):<16}  {r['file_name']}  {r['error']}", file=sys.stderr)
    return 1 if failed else 0


def cmd_list(args) -> int:
    docs = _kb().list_documents(args.name)
    if args.json:
        _print_json(docs)
        return 0
    if not docs:
        print(f"collection {args.name} is empty")
        return 0
    print(f"{'DOC_ID':<16}  {'TYPE':<8} {'CHUNKS':>6} {'PAGES':>5}  FILE")
    for d in docs:
        pages = d["pages"] if d["pages"] is not None else "-"
        print(f"{d['doc_id']:<16}  {d['doc_type']:<8} {d['chunks']:>6} {pages:>5}  {d['file_name']}")
    return 0


def cmd_delete(args) -> int:
    doc = _kb().delete_document(args.name, args.doc_id)
    print(f"deleted  {doc['doc_id']}  {doc['file_name']}  ({doc['chunks']} chunks)")
    return 0


def cmd_drop(args) -> int:
    if not args.yes:
        print(f"refusing to drop {args.name!r} without --yes", file=sys.stderr)
        return 2
    _kb().delete_collection(args.name)
    print(f"dropped collection {args.name}")
    return 0


def cmd_retrieve(args) -> int:
    hits = _kb().retrieve(args.name, args.query, top_k=args.top_k, doc_type=args.doc_type)
    if args.json:
        _print_json(hits)
        return 0
    if not hits:
        print("no results")
        return 0
    for h in hits:
        where = h["file_name"] + (f" p.{h['page']}" if h["page"] is not None else "")
        section = f"  [{h['section']}]" if h["section"] else ""
        print(f"--- #{h['rank']} score={h['score']:.4f}  {where}{section}  ({h['chunk_id']})")
        text = " ".join(h["text"].split())
        print(text if args.full else text[:300] + ("..." if len(text) > 300 else ""))
    return 0


def cmd_parse(args) -> int:
    from src.rag.parsers import parse_document

    pages = parse_document(args.path)
    markdown = "\n\n".join(
        (f"<!-- page {p.page} -->\n" if p.page is not None else "") + p.text for p in pages
    )
    if args.out:
        Path(args.out).write_text(markdown + "\n", encoding="utf-8")
        print(f"wrote {args.out} ({len(pages)} pages, {len(markdown)} chars)")
    else:
        print(markdown)
    return 0


def _llm(offline: bool, max_calls: int | None):
    from src.grading.config import get_grading_config
    from src.grading.llm import StructuredLLM

    overrides: dict = {}
    if offline:
        overrides["offline"] = True
    if max_calls is not None:
        overrides["max_calls"] = max_calls
    return StructuredLLM(get_grading_config(**overrides))


def cmd_grade(args) -> int:
    from src.pipeline.grading_pipeline import grade_exam

    llm = _llm(args.offline, args.max_calls)
    try:
        report = grade_exam(
            args.exam,
            collection=args.collection,
            out_dir=args.out,
            kb=_kb(),
            llm=llm,
            top_k=args.top_k,
            refresh_rubric=args.refresh_rubric,
        )
    except (ValueError, LookupError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    for q in report["questions"]:
        score = "-" if q["total_score"] is None else f"{q['total_score']:g}"
        print(f"{q['id']:<8} {score:>5} / {q['max_score']:g}  {q['status']}")
        for issue in q["issues"]:
            print(f"         ! {issue}")
    total = "-" if report["total_score"] is None else f"{report['total_score']:g}"
    print(f"total    {total:>5} / {report['max_score']:g}  {report['status']}")
    usage = report["llm_usage"]
    print(f"DeepSeek {usage['api_calls']} API calls, {usage['cache_hits']} cache hits ({report['model']})")
    print(f"wrote    {report['output_dir']}/grading.json, feedback.md")
    return 1 if report["status"] == "error" else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m src.cli", description="RAG knowledge base CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    kb = sub.add_parser("kb", help="manage collections and documents").add_subparsers(
        dest="kb_command", required=True
    )

    p = kb.add_parser("create", help="create a collection")
    p.add_argument("name")
    p.add_argument("--chunking", choices=CHUNKING_MODES, help="default: CHUNKING from .env")
    p.add_argument("--exist-ok", action="store_true")
    p.set_defaults(func=cmd_create)

    p = kb.add_parser("collections", help="list collections")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_collections)

    p = kb.add_parser("add", help="add files or directories to a collection")
    p.add_argument("name")
    p.add_argument("paths", nargs="+")
    p.add_argument("--doc-type", choices=DOC_TYPES, default="tai_lieu")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_add)

    p = kb.add_parser("list", help="list documents in a collection")
    p.add_argument("name")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_list)

    p = kb.add_parser("delete", help="delete one document (doc_id or unique prefix)")
    p.add_argument("name")
    p.add_argument("doc_id")
    p.set_defaults(func=cmd_delete)

    p = kb.add_parser("drop", help="delete a whole collection")
    p.add_argument("name")
    p.add_argument("--yes", action="store_true")
    p.set_defaults(func=cmd_drop)

    p = sub.add_parser("retrieve", help="top-k chunks for a query within one collection")
    p.add_argument("name")
    p.add_argument("query")
    p.add_argument("--top-k", type=int, default=None, help="default: TOP_K from .env")
    p.add_argument("--doc-type", choices=DOC_TYPES)
    p.add_argument("--full", action="store_true", help="print full chunk text")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_retrieve)

    p = sub.add_parser("parse", help="convert one file to Markdown (parser preview)")
    p.add_argument("path")
    p.add_argument("--out")
    p.set_defaults(func=cmd_parse)

    p = sub.add_parser("grade", help="grade one exam.md with RAG + rubric + DeepSeek")
    p.add_argument("--exam", required=True)
    p.add_argument("--collection", help="default: the exam's 'collection:' metadata")
    p.add_argument("--out", default="outputs")
    p.add_argument("--top-k", type=int, default=None, help="default: TOP_K from .env")
    p.add_argument("--refresh-rubric", action="store_true", help="regenerate cached rubrics")
    p.add_argument("--offline", action="store_true", help="use cached DeepSeek responses only, never call the API")
    p.add_argument("--max-calls", type=int, default=None, help="cap real API calls (default: DEEPSEEK_MAX_CALLS)")
    p.set_defaults(func=cmd_grade)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (ValueError, LookupError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
