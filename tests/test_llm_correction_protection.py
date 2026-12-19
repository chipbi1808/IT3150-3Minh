"""Only permitted letter spans can change; math, numbers and layout are literal."""

from copy import deepcopy
import unicodedata

import pytest

from src.llm_correction.protection import protect_page, apply_edits, validate_changes


def correction_page(*texts, label="mixed"):
    return {"page_index": 1, "lines": [
        {"line_id": f"l{i}", "reading_order": i, "label": label,
         "original": t, "content": t, "status": "unchanged"}
        for i, t in enumerate(texts, 1)]}


@pytest.mark.parametrize("math", [r"$x=2$", r"$$\frac{1}{2}$$", r"\(x^2+1\)",
                                  r"\[\begin{matrix}1&2\\3&4\end{matrix}\]"])
def test_inline_math_and_numbers_are_never_editable(math):
    original = f"Câu 1. Tính diên tích {math} với -2; 1,25; 1.000; 3/4; 10%; 10⁻³."
    page = correction_page(original)
    before = deepcopy(page)
    protected = protect_page(page)
    span = next(s for s in protected.spans.values() if s.word == "diên")
    corrected = apply_edits(protected, [{"span_id": span.span_id, "replacement": "diện"}])
    assert corrected["l1"] == original.replace("diên", "diện")
    assert all(s.word not in ("x", "frac", "matrix") for s in protected.spans.values())
    assert page == before


def test_multiline_formula_is_scanned_before_line_splitting():
    page = correction_page("Tính diên tích $$", r"\text{khong sua} + x^2", "$$ sau đó tinh tổng.")
    protected = protect_page(page)
    words = {s.word for s in protected.spans.values()}
    assert "diên" in words and "tinh" in words
    assert not {"khong", "sua", "text", "x"} & words


@pytest.mark.parametrize("text", ["Tính $x=2", "Tính \\)x", "Tính $$x$", "Tính $ $", "Tính $x$$y$"])
def test_malformed_math_keeps_whole_page(text):
    protected = protect_page(correction_page(text, "diên tích"))
    assert not protected.spans
    assert protected.warnings[0]["code"] == "MALFORMED_MATH_PAGE"


@pytest.mark.parametrize("text", ["Tính diên tích x+2", "Tính diên tích x = 2", r"Tính diên tích \frac{1}{2}",
                                  "Tính diên tích a/b", "Tính diên tích x-y"])
def test_undelimited_math_is_conservatively_skipped(text):
    protected = protect_page(correction_page(text))
    assert not protected.spans
    assert protected.warnings[0]["code"] == "AMBIGUOUS_MATH_LINE"


def test_variables_units_codes_and_number_words_are_protected():
    page = correction_page("Tính diên tích AB x x2 cm cm2 kg sin log XII hai năm 2026 A12B αβ.")
    protected = protect_page(page)
    assert {s.word for s in protected.spans.values()} == {"Tính", "diên", "tích"}


@pytest.mark.parametrize("label", ["formula", "unknown"])
def test_formula_or_unknown_label_is_not_opened(label):
    assert not protect_page(correction_page("dien tich x", label=label)).spans


@pytest.mark.parametrize("replacement", ["", "diện  tích", "diện2", "$x=3$", "diện.", "diện\n", "diện\x00", "\u0301",
                                        "αβ", "ₓ", "hai", "cm", "X"])
def test_replacement_cannot_introduce_nonletters_or_delete_a_word(replacement):
    protected = protect_page(correction_page("Tính diên tích $x=2$."))
    span = next(s for s in protected.spans.values() if s.word == "diên")
    with pytest.raises(ValueError):
        apply_edits(protected, [{"span_id": span.span_id, "replacement": replacement}])


@pytest.mark.parametrize("edits", [None, {}, [None], [{"span_id": "unknown", "replacement": "diện"}],
                                   [{"span_id": [], "replacement": "diện"}],
                                   [{"span_id": "p1-l1-w1", "replacement": "Tính", "extra": True}]])
def test_unknown_or_malformed_edits_are_rejected(edits):
    with pytest.raises(ValueError):
        apply_edits(protect_page(correction_page("Tính diên tích.")), edits)


def test_duplicate_or_out_of_batch_span_is_rejected():
    protected = protect_page(correction_page("Tính diên tích.", "Tính chu vi."))
    first = next(iter(protected.spans))
    edit = {"span_id": first, "replacement": "Tính"}
    with pytest.raises(ValueError):
        apply_edits(protected, [edit, edit])
    with pytest.raises(ValueError):
        apply_edits(protected, [edit], allowed_ids=set())


def test_combining_marks_are_supported_without_normalizing_protected_text():
    text = "Tính diên tích $\\text{tiếng}=2$."
    protected = protect_page(correction_page(text))
    span = next(s for s in protected.spans.values() if unicodedata.normalize("NFC", s.word) == "diên")
    replacement = unicodedata.normalize("NFD", "diện")
    result = apply_edits(protected, [{"span_id": span.span_id, "replacement": replacement}])
    assert result["l1"] == text.replace(span.word, replacement)


@pytest.mark.parametrize("content", ["Tính diện tích $x=3$.", "Tính diện tích $y=2$.",
                                     "Tính diện tích  $x=2$.", "Tính diện tích $x=2$!",
                                     "Tính diện tích $x=2$. thêm", "Tínhdiệntích $x=2$."])
def test_downstream_validation_rejects_tampering_of_immutable_regions(content):
    page = correction_page("Tính diên tích $x=2$.")
    page["lines"][0]["content"] = content
    with pytest.raises(ValueError):
        validate_changes(page)


def test_downstream_validation_accepts_only_reconstructible_changes():
    page = correction_page("Tính diên tích $x=2$.")
    page["lines"][0]["content"] = "Tính diện tích $x=2$."
    validate_changes(page)


def test_repeated_numeric_set_does_not_allow_swapping_formulas():
    page = correction_page("Tính $x=1$, $y=2$.")
    page["lines"][0]["content"] = "Tính $x=2$, $y=1$."
    with pytest.raises(ValueError):
        validate_changes(page)


def test_unicode_subscript_or_accented_variable_cannot_be_opened_as_prose():
    protected = protect_page(correction_page("Tính diên tích ₓ x́."))
    assert {s.word for s in protected.spans.values()} == {"Tính", "diên", "tích"}
