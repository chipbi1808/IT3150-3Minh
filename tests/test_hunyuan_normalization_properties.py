"""Synthetic context/encoding invariants for Hunyuan JSON normalization.

These cases describe source strings, rather than a particular scanner algorithm.
They deliberately include arbitrary command names absent from a TeX dictionary.
"""
import json
import random
import string

import pytest

from src.hunyuan_ocr.errors import OCRError
from src.hunyuan_ocr.parser import parse_model_output


def raw_row(text):
    """Place already-serialized string content into a minimal region."""
    return '[{"box":[0,0,10,10],"text":"' + text + '"}]'


@pytest.mark.parametrize("command", [
    "operatorname", "underbrace", "myFutureMacro", "geqslantExtra",
    "nabla", "nu", "rho", "text", "beta", "frac", "unknown",
])
@pytest.mark.parametrize("opening,closing", [
    ("$", "$"), ("$$", "$$"), (r"\(", r"\)"), (r"\[", r"\]"),
])
def test_arbitrary_control_words_are_recovered_in_every_bounded_math_region(command, opening, closing):
    content = opening + "\\" + command + "{x}" + closing
    raw = raw_row(content)
    with pytest.raises(OCRError):
        parse_model_output(raw, mode="strict")

    result = parse_model_output(raw, mode="guarded")

    assert result["lines"][0]["text"] == content
    assert result["raw_output"] == raw
    assert result["repair_events"]
    normalized = parse_model_output(result["fixed_output"], mode="guarded")
    assert normalized["fixed_output"] == result["fixed_output"]
    assert normalized["repair_events"] == []


@pytest.mark.parametrize("symbol", ["%", "_", "{", "}", ",", ";", "!", " ", "$"])
def test_raw_control_symbols_are_recovered_without_a_symbol_dictionary(symbol):
    content = "$x+\\" + symbol + "y$"
    result = parse_model_output(raw_row(content), mode="guarded")
    assert result["lines"][0]["text"] == content


@pytest.mark.parametrize("backslashes", [2, 4, 6, 8])
@pytest.mark.parametrize("opening,closing", [("$", "$"), ("$$", "$$"), (r"\(", r"\)"), (r"\[", r"\]")])
def test_correct_json_backslash_runs_are_byte_preserved_and_idempotent(backslashes, opening, closing):
    content = opening + "x" + "\\" * (backslashes // 2) + "futureMacro" + closing
    raw = json.dumps([{"box": [0, 0, 10, 10], "text": content}], ensure_ascii=False)
    result = parse_model_output(raw, mode="guarded")
    assert result["fixed_output"] == raw
    assert result["lines"][0]["text"] == content
    assert result["repair_events"] == []
    assert parse_model_output(result["fixed_output"], mode="strict")["fixed_output"] == raw


@pytest.mark.parametrize("backslashes", [3, 5, 7])
def test_odd_backslash_runs_remain_ambiguous(backslashes):
    with pytest.raises(OCRError):
        parse_model_output(raw_row("$" + "\\" * backslashes + "futureMacro$"), mode="guarded")


def test_offsets_refer_to_original_unicode_raw_including_whitespace_and_fence():
    body = raw_row(r"Tiếng Việt $\operatorname{x}+\underbrace{y}$")
    raw = "  \n```json\n" + body + "\n``` \n"
    result = parse_model_output(raw, mode="guarded", generation={"tokens": 7})
    assert result["raw_output"] == raw
    assert result["generation"] == {"tokens": 7}
    assert result["parser_mode"] == "guarded"
    assert [event["offset"] for event in result["repair_events"]] == [
        raw.index(r"\operatorname"), raw.index(r"\underbrace"),
    ]
    assert [event["command"] for event in result["repair_events"]] == ["operatorname", "underbrace"]


def test_json_quote_slash_unicode_and_standalone_whitespace_keep_json_meaning_inside_math():
    raw = raw_row(r'$a\"b\/c+\u03b1+\u0061Macro\n\r\t+d$')
    result = parse_model_output(raw, mode="guarded")
    assert result["fixed_output"] == raw
    assert result["repair_events"] == []
    assert result["lines"][0]["text"] == '$a"b/c+α+aMacro\n\r\t+d$'


@pytest.mark.parametrize("escape", [r"\b", r"\f"])
def test_single_letter_control_escape_in_math_is_rejected_as_ambiguous(escape):
    with pytest.raises(OCRError):
        parse_model_output(raw_row("$x+" + escape + "$"), mode="guarded")


def test_valid_json_escapes_outside_math_are_unchanged_while_inside_commands_are_repaired():
    raw = raw_row(r'ngoài\n\t\"\u03b1 $\newFuture{x}$')
    result = parse_model_output(raw, mode="guarded")
    assert result["lines"][0]["text"] == 'ngoài\n\t"α ' + r'$\newFuture{x}$'
    assert result["fixed_output"] == raw.replace(r"\newFuture", r"\\newFuture")


def test_encoded_literal_dollar_is_not_a_math_opener():
    raw = raw_row(r'giá \\$5; $\futureMacro{x}$')
    result = parse_model_output(raw, mode="guarded")
    assert result["lines"][0]["text"] == r'giá \$5; $\futureMacro{x}$'
    assert len(result["repair_events"]) == 1


def test_json_encoded_row_key_is_recognized_as_text():
    raw = r'[{"box":[0,0,10,10],"te\u0078t":"$\futureMacro{x}$"}]'
    result = parse_model_output(raw, mode="guarded")
    assert result["lines"][0]["text"] == r'$\futureMacro{x}$'
    assert '"te\\u0078t"' in result["fixed_output"]


def test_nested_text_is_not_a_repair_target():
    raw = r'[{"box":[0,0,10,10],"text":"plain","metadata":{"text":"$\myFutureMacro{x}$"}}]'
    with pytest.raises(OCRError):
        parse_model_output(raw, mode="guarded")


def test_text_looking_substrings_inside_another_string_do_not_create_regions():
    text = 'a literal "text": "$\\futureMacro{x}$" outside actual math context'
    raw = json.dumps([{"box": [0, 0, 10, 10], "text": text}], ensure_ascii=False)
    result = parse_model_output(raw, mode="guarded")
    assert result["fixed_output"] == raw
    assert result["lines"][0]["text"] == text
    assert result["repair_events"] == []


@pytest.mark.parametrize("text", [
    r"$\futureMacro{x}", r"\(\futureMacro{x}\]", r"$x $$y$$ z$",
    r"\[x \(y\) z\]", r"\)x", r"$$", r"$ $", r"$x\]$",
])
def test_unclosed_mismatched_nested_or_empty_math_is_not_salvaged(text):
    with pytest.raises(OCRError):
        parse_model_output(raw_row(text), mode="guarded")


@pytest.mark.parametrize("raw", [
    r'[{"box":[0,0,10,10],"text":"$\futureMacro$","text":"duplicate"}]',
    r'[{"box":[0,0,10,10],"text":"$\futureMacro$","extra":NaN}]',
    r'[{"box":[true,0,10,10],"text":"$\futureMacro$"}]',
    r'[{"box":[0,0,0,10],"text":"$\futureMacro$"}]',
    r'[{"box":[0,0,10,10],"text":"$\futureMacro$\ud800"}]',
    r'[{"box":[0,0,10,10],"text":"$\futureMacro$',
    r'[{"box":[0,0,10,10],"text":"outside \myFutureMacro"}]',
])
def test_structural_geometry_unicode_and_outside_escape_guards_remain(raw):
    with pytest.raises(OCRError):
        parse_model_output(raw, mode="guarded")


def test_truncation_metadata_is_not_hidden_by_successful_escape_repair():
    with pytest.raises(OCRError) as error:
        parse_model_output(raw_row(r"$\futureMacro{x}$"), mode="guarded", generation={"truncated": True})
    assert error.value.code == "OUTPUT_TRUNCATED"


def test_seeded_arbitrary_macro_corpus_preserves_content_order_and_repair_idempotence():
    rng = random.Random(20261213)
    commands = ["future" + "".join(rng.choice(string.ascii_letters) for _ in range(18)) for _ in range(64)]
    rows = ['{"box":[0,0,10,10],"text":"Câu ' + str(index) + ' $' + chr(92) + name + '{x}$"}' for index, name in enumerate(commands)]
    raw = "[" + ",".join(rows) + "]"
    result = parse_model_output(raw, mode="guarded")
    assert [row["text"] for row in result["lines"]] == [
        "Câu " + str(index) + " $\\" + name + "{x}$" for index, name in enumerate(commands)
    ]
    assert len(result["repair_events"]) == len(commands)
    assert [event["offset"] for event in result["repair_events"]] == [raw.index("\\" + name) for name in commands]
    second = parse_model_output(result["fixed_output"], mode="guarded")
    assert second["fixed_output"] == result["fixed_output"]
    assert second["repair_events"] == []


def test_long_text_keeps_all_nonrepair_characters_without_a_timing_threshold():
    prefix = "Nội dung bài làm và số 123; " * 6000
    content = prefix + r"$\futureMacro{x}$" + prefix
    result = parse_model_output(raw_row(content), mode="guarded")
    assert result["lines"][0]["text"] == content
    assert result["fixed_output"] == raw_row(prefix + r"$\\futureMacro{x}$" + prefix)
    assert len(result["repair_events"]) == 1


@pytest.mark.parametrize("opening,closing", [(r"\(", r"\)"), (r"\[", r"\]")])
@pytest.mark.parametrize("linebreaks", [1, 2, 3])
def test_json_encoded_linebreaks_immediately_before_closing_delimiter_are_preserved(opening, closing, linebreaks):
    # TeX \\ pairs precede the final singleton \) or \] delimiter.
    content = opening + "x" + "\\\\" * linebreaks + closing
    raw = json.dumps([{"box": [0, 0, 10, 10], "text": content}])
    result = parse_model_output(raw, mode="strict")
    assert result["lines"][0]["text"] == content
    assert result["fixed_output"] == raw
    assert result["repair_events"] == []


@pytest.mark.parametrize("opening,closing", [(r"\(", r"\)"), (r"\[", r"\]")])
def test_json_encoded_escape_pairs_before_opening_delimiter_do_not_hide_the_delimiter(opening, closing):
    content = "\\\\" + opening + "x" + closing
    raw = json.dumps([{"box": [0, 0, 10, 10], "text": content}])
    result = parse_model_output(raw, mode="strict")
    assert result["lines"][0]["text"] == content
    assert result["fixed_output"] == raw
    assert result["repair_events"] == []


@pytest.mark.parametrize("control", ["0000", "0001", "0008", "000b", "000c", "001f"])
def test_unicode_encoded_backslash_cannot_hide_disallowed_math_control_characters(control):
    raw = raw_row(r"$x\u005c\u" + control + "y$")
    with pytest.raises(OCRError):
        parse_model_output(raw, mode="guarded")
