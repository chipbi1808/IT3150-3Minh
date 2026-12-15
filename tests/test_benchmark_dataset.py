from src.eval.dataset import (
    BENCHMARK_DIR,
    docs_dir,
    list_docs,
    load_grading,
    load_retrieval,
    render_exam,
    validate_retrieval_labels,
)
from src.eval.ocr import ocr_noise, strip_diacritics
from src.pipeline.exam_parser import parse_exam_text
from src.rag.parsers import parse_document


def test_sample_docs_are_three_markdown_files():
    spec = load_retrieval()
    files = list_docs(docs_dir(spec))
    assert [p.name for p in files] == [
        "01_hoc_co_va_khong_giam_sat.md",
        "02_mo_hinh_hoi_quy_knn_cay.md",
        "03_danh_gia_overfitting_phan_cum.md",
    ]
    for path in files:
        text = parse_document(path)[0].text
        assert text.startswith("# ")
        assert "## " in text


def test_retrieval_benchmark_has_twenty_labeled_queries():
    spec = load_retrieval()
    assert len(spec["queries"]) == 20
    assert spec["ks"] == [1, 3, 5]
    assert validate_retrieval_labels(spec, docs_dir(spec)) == []
    queries = [q["query"] for q in spec["queries"]]
    assert len(set(queries)) == 20


def test_grading_benchmark_has_thirty_samples_and_ocr_twins():
    spec = load_grading()
    assert len(spec["questions"]) == 10
    assert len(spec["samples"]) == 30
    bands = {s["band"] for s in spec["samples"]}
    assert bands == {"full", "partial", "wrong"}
    by_q = {}
    for sample in spec["samples"]:
        by_q.setdefault(sample["question_id"], []).append(sample)
        assert sample["answer_ocr"] != sample["answer"]
        assert "á" not in sample["answer_ocr"] and "ơ" not in sample["answer_ocr"]
        exam = parse_exam_text(render_exam(sample, spec["questions_by_id"][sample["question_id"]], variant="ocr"))
        assert exam.questions[0].answer == sample["answer_ocr"]
        clean = parse_exam_text(render_exam(sample, spec["questions_by_id"][sample["question_id"]], variant="clean"))
        assert clean.questions[0].answer == sample["answer"]
        assert clean.questions[0].question == spec["questions_by_id"][sample["question_id"]]["question"]
    assert all(len(rows) == 3 for rows in by_q.values())
    assert {s["band"] for rows in by_q.values() for s in rows} == {"full", "partial", "wrong"}


def test_ocr_noise_is_deterministic_and_strips_marks():
    text = "Học có giám sát dùng dữ liệu có nhãn."
    a = ocr_noise(text, seed="g01")
    b = ocr_noise(text, seed="g01")
    assert a == b
    assert a != text
    assert strip_diacritics(text) == "Hoc co giam sat dung du lieu co nhan."
    assert isinstance(ocr_noise(text, seed="other"), str)


def test_benchmark_files_live_under_data_benchmark():
    assert (BENCHMARK_DIR / "retrieval.json").is_file()
    assert (BENCHMARK_DIR / "grading.json").is_file()
