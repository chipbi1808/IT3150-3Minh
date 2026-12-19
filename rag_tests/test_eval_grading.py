from src.eval.dataset import docs_dir, load_grading
from src.eval.eval_grading import evaluate_grading, main
from src.eval.kb import ensure_collection
from src.grading.llm import StructuredLLM


def _ready(kb):
    spec = load_grading()
    ensure_collection(kb, "ml101", docs_dir(spec), chunking="heading")
    return spec


def test_grading_eval_with_mocked_llm_never_calls_provider(kb, llm, fake_llm):
    spec = _ready(kb)
    result = evaluate_grading(
        spec, kb=kb, llm=llm, collection="ml101", mode="rag-rubric", variant="both", limit=3
    )
    assert set(result["variants"]) == {"clean", "ocr"}
    clean = result["variants"]["clean"]["samples"]
    assert len(clean) == 3
    # FakeLLM awards half of every generated criterion, so each  predicted score is half of max.
    by_id = spec["questions_by_id"]
    for row in clean:
        assert row["predicted_score"] == by_id[row["question_id"]]["max_score"] / 2
        assert row["status"] == "ok"
    summary = result["variants"]["clean"]["summary"]
    assert summary["n"] == 3
    assert summary["mae"] >= 0
    assert 0.0 <= summary["within_0_5"] <= 1.0
    assert result["ocr_gap"]["n"] == 3
    # g01–g03 share question q01, so one rubric is generated and reused.
    # 3 samples x 2 variants => 6 grades; OCR answers change the grading prompt.
    assert fake_llm.count("Rubric") == 1
    assert fake_llm.count("GradingResult") == 6


def test_no_rag_mode_skips_retrieval_and_rubric(kb, llm, fake_llm):
    spec = _ready(kb)
    result = evaluate_grading(
        spec, kb=kb, llm=llm, collection="ml101", mode="no-rag", variant="clean", limit=2
    )
    assert fake_llm.count("Rubric") == 0
    assert fake_llm.count("GradingResult") == 2
    grade_args = [args for name, args, _ in fake_llm.calls if name == "GradingResult"]
    assert all("không có tài liệu tham khảo" in args["context"] for args in grade_args)
    assert all("không có barem" in args["rubric"] for args in grade_args)
    assert result["variants"]["clean"]["summary"]["n"] == 2


def test_rag_mode_retrieves_but_does_not_generate_rubric(kb, llm, fake_llm):
    spec = _ready(kb)
    evaluate_grading(spec, kb=kb, llm=llm, collection="ml101", mode="rag", variant="clean", limit=1)
    assert fake_llm.count("Rubric") == 0
    args = next(args for name, args, _ in fake_llm.calls if name == "GradingResult")
    assert "không có tài liệu tham khảo" not in args["context"]
    assert "không có barem" in args["rubric"]


def test_eval_grading_cli_with_injected_fakes(kb, llm, tmp_path, monkeypatch, capsys):
    _ready(kb)
    out = tmp_path / "grading.csv"
    monkeypatch.setattr("src.eval.eval_grading.make_kb", lambda **kwargs: kb)
    code = main(
        ["--mode", "rag-rubric", "--variant", "clean", "--limit", "2", "--out", str(out), "--collection", "ml101"],
        kb=kb,
        llm=llm,
    )
    captured = capsys.readouterr()
    assert code == 0
    assert "MAE=" in captured.out
    assert out.is_file() and out.with_suffix(".json").is_file()
    assert "g01" in out.read_text(encoding="utf-8")


def test_second_grading_eval_uses_cache(kb, llm, fake_llm, grading_config):
    spec = _ready(kb)
    evaluate_grading(spec, kb=kb, llm=llm, collection="ml101", mode="rag-rubric", variant="clean", limit=1)
    calls = len(fake_llm.calls)
    again = StructuredLLM(grading_config, llm=fake_llm)
    result = evaluate_grading(
        spec, kb=kb, llm=again, collection="ml101", mode="rag-rubric", variant="clean", limit=1
    )
    assert len(fake_llm.calls) == calls
    assert result["llm_usage"]["api_calls"] == 0
    assert result["llm_usage"]["cache_hits"] == 1
