"""Response contract and coordinate rules, independent of GPU and transport."""

import json
from copy import deepcopy
from pathlib import Path

import pytest

from src.contracts.io import read_json
from src.hunyuan_ocr.adapter import adapt_lines, parse_response, pixel_box
from src.hunyuan_ocr.errors import OCRError

FIXTURE = Path(__file__).resolve().parents[1] / "examples/hunyuan_response.json"


def test_real_response_replays_all_19_lines_without_correcting_text():
    response = parse_response(FIXTURE.read_bytes())
    before = deepcopy(response)
    lines = adapt_lines(response, (600, 1200), "p01")
    assert len(lines) == 19
    assert [l["hunyuan_content"] for l in lines] == [
        l["text"] for l in response["lines"]
    ]
    assert [l["reading_order"] for l in lines] == list(range(1, 20))
    assert lines[0]["hunyuan_content"] == "mang pha hợp với tinh hình, lánh đạo"
    assert lines[7]["original_box"] == [-2, 379, 888, 444]
    assert lines[7]["warnings"] == ["bbox_clipped"]
    assert response == before == read_json(FIXTURE)
    assert json.loads(response["raw_output"])[7]["box"][0] == -2


def test_text_whitespace_decomposed_unicode_and_formula_remain_exact():
    texts = ["  tiếng Việt\t\n", r"$x^2+2x=0$", "", "sai chín tả"]
    payload = {
        "raw_output": "opaque, not JSON",
        "lines": [{"box": [0, 0, 1000, 1000], "text": t} for t in texts],
    }
    parsed = parse_response(json.dumps(payload, ensure_ascii=False).encode())
    lines = adapt_lines(parsed, (21, 31), "p")
    assert [l["hunyuan_content"] for l in lines] == texts
    assert parsed["raw_output"] == "opaque, not JSON"


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"not json",
        b'{"lines": []',
        b"{} trailing",
        b"\xff",
        b'{"raw_output":"", "lines":[], "lines":[]}',
        b'{"raw_output":"", "lines":[{"box":[0,0,NaN,100],"text":"x"}]}',
        b'{"raw_output":"\\ud800", "lines":[]}',
        b'{"raw_output":"", "lines":[{"box":[0,0,1e999,100],"text":"x"}]}',
    ],
)
def test_invalid_json_is_rejected(body):
    with pytest.raises(OCRError) as caught:
        parse_response(body)
    assert caught.value.code == "INVALID_JSON"


@pytest.mark.parametrize(
    "payload",
    [
        None,
        [],
        {},
        {"raw_output": ""},
        {"lines": []},
        {"raw_output": None, "lines": []},
        {"raw_output": "", "lines": {}},
        {"raw_output": "", "lines": [{"text": "x"}]},
        *[
            {"raw_output": "", "lines": [{"box": box, "text": "x"}]}
            for box in ([1, 2, 3], [0, 0, "1", 2], [False, 0, 2, 2], [0, 0, 1, 2, 3])
        ],
        {"raw_output": "", "lines": [{"box": [0, 0, 1, 2], "text": 7}]},
        {
            "raw_output": "",
            "lines": [{"box": [0, 0, 1, 2], "text": "", "warnings": "bbox_clipped"}],
        },
        {
            "raw_output": "",
            "lines": [{"box": [0, 0, 1, 2], "text": "", "original_box": [0]}],
        },
    ],
)
def test_invalid_schema_is_rejected(payload):
    with pytest.raises(OCRError) as caught:
        parse_response(json.dumps(payload).encode())
    assert caught.value.code == "INVALID_RESPONSE_SCHEMA"


@pytest.mark.parametrize(
    "box,size,expected,warnings",
    [
        ([0, 0, 1000, 1000], (333, 777), [0, 0, 333, 777], []),
        ([26, 12, 908, 94], (600, 1200), [15, 14, 545, 113], []),
        ([-2, 379, 888, 444], (1000, 1000), [0, 379, 888, 444], ["bbox_clipped"]),
        ([-50, -5, 1100, 1200], (300, 400), [0, 0, 300, 400], ["bbox_clipped"]),
        ([999.9, 999.9, 1000, 1000], (2, 3), [1, 2, 2, 3], []),
        ([35, 35, 70, 70], (600, 600), [21, 21, 42, 42], []),
        ([175, 175, 350, 350], (360, 360), [63, 63, 126, 126], []),
    ],
)
def test_pixel_edges_clip_and_outer_rounding(box, size, expected, warnings):
    original = box[:]
    clipped, pixels, observed = pixel_box(box, size)
    assert pixels == expected and observed == warnings and box == original
    assert all(0 <= v <= 1000 for v in clipped)


@pytest.mark.parametrize(
    "box",
    [
        [2, 0, 1, 1],
        [0, 2, 1, 1],
        [1, 1, 1, 2],
        [0, 0, 1, 0],
        [-100, 0, -1, 500],
        [1001, 0, 1200, 500],
        [0, 1100, 500, 1200],
        [0, -100, 500, 0],
        [0, 0, float("inf"), 1],
        [True, 0, 2, 3],
    ],
)
def test_invalid_boxes_fail_without_silently_dropping_lines(box):
    with pytest.raises(OCRError) as caught:
        pixel_box(box, (100, 200))
    assert caught.value.code == "INVALID_BBOX"
