import json

from src.eval.dataset import docs_dir, load_retrieval
from src.eval.eval_retrieval import evaluate_retrieval, main
from src.eval.kb import ensure_collection


def test_retrieval_eval_runs_on_sample_docs_with_hash_embedding(kb):
    spec = load_retrieval()
    info = ensure_collection(kb, "ml101", docs_dir(spec), chunking="heading")
    assert info["documents"] == 3
    assert info["chunks"] > 3

    result = evaluate_retrieval(kb, "ml101", spec, ks=[1, 3, 5])
    assert result["evaluator"] == "RetrieverEvaluator"
    assert result["summary"]["n"] == 20
    assert result["summary"]["metric_mismatches"] == 0
    for k in (1, 3, 5):
        assert 0.0 <= result["summary"][f"hit_rate@{k}"] <= 1.0
        assert 0.0 <= result["summary"][f"mrr@{k}"] <= 1.0
    # Hash embeddings still retrieve by token overlap, so a distinctive query should hit.
    overfit = next(row for row in result["queries"] if row["id"] == "r07")
    assert overfit["hits"]
    assert overfit["hit_rate@5"] == 1.0


def test_eval_retrieval_cli_writes_csv(kb, tmp_path, monkeypatch):
    out = tmp_path / "retrieval.csv"
    monkeypatch.setattr("src.eval.eval_retrieval.make_kb", lambda **kwargs: kb)
    code = main(["--collection", "ml101", "--out", str(out), "--ks", "1", "3"])
    assert code == 0
    text = out.read_text(encoding="utf-8")
    assert "hit_rate@1" in text and "MEAN" in text
    payload = json.loads(out.with_suffix(".json").read_text(encoding="utf-8"))
    assert payload["evaluator"] == "RetrieverEvaluator"
