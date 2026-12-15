import json

from src.eval.run_experiments import main, summarize_grading, summarize_retrieval


def test_summarize_writes_combined_csv(tmp_path):
    retrieval = {
        "evaluator": "RetrieverEvaluator",
        "embedding_model": "BAAI/bge-m3",
        "collection": {
            "name": "eval_heading_baai_bge_m3",
            "chunking": "heading",
            "embedding_model": "BAAI/bge-m3",
            "documents": 3,
            "chunks": 25,
        },
        "summary": {
            "n": 20,
            "ks": [1, 3, 5],
            "hit_rate@1": 1.0,
            "mrr@1": 1.0,
            "hit_rate@5": 1.0,
            "mrr@5": 1.0,
        },
    }
    grading = {
        "mode": "rag",
        "variant": "both",
        "collection": "eval_grade",
        "model": "gemini-3.5-flash-lite",
        "llm_usage": {"api_calls": 4, "cache_hits": 2},
        "ocr_gap": {"mae_clean_vs_ocr": 0.2, "within_0_5_clean_vs_ocr": 0.8},
        "variants": {
            "clean": {
                "summary": {"n": 2, "mae": 0.1, "within_0_5": 1.0, "pearson": 0.9, "needs_review": 0},
                "samples": [
                    {
                        "sample_id": "g01",
                        "question_id": "q01",
                        "band": "full",
                        "variant": "clean",
                        "mode": "rag",
                        "reference_score": 4.0,
                        "predicted_score": 4.0,
                        "abs_error": 0.0,
                        "within_0_5": True,
                        "status": "ok",
                        "max_score": 4,
                        "collection": "eval_grade",
                    }
                ],
            },
            "ocr": {
                "summary": {"n": 2, "mae": 0.3, "within_0_5": 0.5, "pearson": 0.7, "needs_review": 0},
                "samples": [
                    {
                        "sample_id": "g01",
                        "question_id": "q01",
                        "band": "full",
                        "variant": "ocr",
                        "mode": "rag",
                        "reference_score": 4.0,
                        "predicted_score": 3.5,
                        "abs_error": 0.5,
                        "within_0_5": True,
                        "status": "ok",
                        "max_score": 4,
                        "collection": "eval_grade",
                    }
                ],
            },
        },
    }
    (tmp_path / "retrieval_eval_heading_baai_bge_m3.json").write_text(
        json.dumps(retrieval), encoding="utf-8"
    )
    (tmp_path / "grading_rag_both_eval_grade.json").write_text(json.dumps(grading), encoding="utf-8")

    retrieval_csv = summarize_retrieval(tmp_path)
    grading_csv = summarize_grading(tmp_path)
    retrieval_text = retrieval_csv.read_text(encoding="utf-8")
    grading_text = grading_csv.read_text(encoding="utf-8")
    assert "RetrieverEvaluator" in retrieval_text
    assert "hit_rate@1" in retrieval_text
    assert "mae_clean_vs_ocr" in grading_text
    assert "clean" in grading_text and "ocr" in grading_text
    all_csv = (tmp_path / "grading_all.csv").read_text(encoding="utf-8")
    assert "g01" in all_csv and "ocr" in all_csv


def test_run_experiments_summarize_cli(tmp_path, capsys):
    (tmp_path / "retrieval_eval_window_baai_bge_m3.json").write_text(
        json.dumps(
            {
                "evaluator": "RetrieverEvaluator",
                "embedding_model": "BAAI/bge-m3",
                "collection": {"name": "eval_window_baai_bge_m3", "chunking": "window", "chunks": 12, "documents": 3},
                "summary": {"n": 20, "hit_rate@1": 0.6, "mrr@1": 0.6},
            }
        ),
        encoding="utf-8",
    )
    code = main(["--summarize", "--out-dir", str(tmp_path)])
    captured = capsys.readouterr()
    assert code == 0
    assert (tmp_path / "retrieval_summary.csv").is_file()
    assert "retrieval_summary.csv" in captured.out
