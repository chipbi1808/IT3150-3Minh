import pytest

from src.eval.metrics import (
    first_relevant_rank,
    hit_rate_at_k,
    is_relevant_hit,
    mae,
    mrr_at_k,
    pearson,
    within_tolerance,
)

QUERY = {
    "relevant_sections": ["Overfitting"],
    "relevant_files": ["03_danh_gia_overfitting_phan_cum.md"],
}

HITS = [
    {"rank": 1, "file_name": "02_mo_hinh_hoi_quy_knn_cay.md", "section": "Cây quyết định"},
    {"rank": 2, "file_name": "03_danh_gia_overfitting_phan_cum.md", "section": "Đánh giá > Overfitting"},
    {"rank": 3, "file_name": "03_danh_gia_overfitting_phan_cum.md", "section": "Underfitting"},
]


def test_section_match_ignores_parent_heading_and_diacritics():
    assert is_relevant_hit(HITS[1], QUERY)
    assert not is_relevant_hit(HITS[0], QUERY)
    folded = {"rank": 1, "file_name": "03_danh_gia_overfitting_phan_cum.md", "section": "overfitting"}
    assert is_relevant_hit(folded, QUERY)


def test_hit_rate_and_mrr():
    assert first_relevant_rank(HITS, QUERY) == 2
    assert hit_rate_at_k(HITS, QUERY, 1) == 0.0
    assert hit_rate_at_k(HITS, QUERY, 3) == 1.0
    assert mrr_at_k(HITS, QUERY, 1) == 0.0
    assert mrr_at_k(HITS, QUERY, 3) == 0.5


def test_grading_error_metrics():
    pred = [4.0, 1.0, 0.0]
    ref = [4.0, 2.0, 0.5]
    assert mae(pred, ref) == 0.5
    assert within_tolerance(pred, ref, 0.5) == 2 / 3
    assert pearson([1, 2, 3], [1, 2, 3]) == pytest.approx(1.0)
    assert pearson([1, 1, 1], [1, 2, 3]) is None
