"""Conditional quality operations preserve explicit uncertainty."""

import numpy as np
import pytest
from PIL import Image, ImageDraw

from src.preprocessing.analysis import estimate_skew
from src.preprocessing.core import normalize_image
from src.preprocessing.geometry import map_point, rotate_expand
from tests.test_preprocessing import profile
from tests.test_preprocessing_geometry import HINT


def text_pattern():
    image = Image.new("L", (360, 240), 255)
    draw = ImageDraw.Draw(image)
    for y in range(35, 220, 28):
        for x in range(20, 320, 16):
            draw.rectangle((x, y, x + 6, y + 9), fill=0)
    return image


@pytest.mark.parametrize("angle", [-3, 3])
def test_skew_estimate_on_known_pattern_is_recorded_not_automatically_applied(angle):
    image, _ = rotate_expand(text_pattern(), angle)
    config = profile()
    config["deskew"]["mode"] = "analyze"
    estimate = estimate_skew(image, config["deskew"])
    assert estimate["suggested_correction_ccw"] == pytest.approx(-angle, abs=0.5)
    result = normalize_image(image, config, HINT)
    assert np.array_equal(np.array(image), np.array(result.image))
    assert any(code == "DESKEW_REVIEW_REQUIRED" for code, _ in result.issues)


def test_manual_deskew_expands_canvas_and_updates_transform():
    image = text_pattern()
    config = profile()
    config["deskew"].update(
        mode="manual", angle=3, actor="fixture-author", reason="Known synthetic skew"
    )
    result = normalize_image(image, config, HINT)
    assert not result.issues
    assert result.image.width > image.width and result.image.height > image.height
    for point in ((0, 0), (360, 240)):
        x, y = map_point(result.transform, point)
        assert 0 <= x <= result.image.width and 0 <= y <= result.image.height


def test_blank_analysis_is_explicitly_unavailable():
    config = profile()
    config["deskew"]["mode"] = "analyze"
    result = normalize_image(Image.new("L", (100, 100), 255), config, HINT)
    op = next(o for o in result.operations if o["name"] == "deskew")
    assert op["measurements"]["suggested_correction_ccw"] is None
    assert any(code == "BLANK_OR_LOW_INFORMATION" for code, _ in result.issues)


def test_default_quality_operations_leave_pixels_unchanged():
    image = text_pattern()
    result = normalize_image(image, profile(), HINT)
    assert np.array_equal(np.array(image), np.array(result.image))
    assert all(
        o["status"] == "skipped"
        for o in result.operations
        if o["name"] in ("denoise", "deskew")
    )


def test_denoise_preserves_dots_and_fills_only_bright_impulses():
    image = Image.new("L", (100, 80), 255)
    draw = ImageDraw.Draw(image)
    draw.rectangle((20, 30, 70, 40), fill=0)
    image.putpixel((40, 35), 255)  # a bright impulse inside a dark stroke
    for point in ((20, 20), (45, 15), (67, 24)):
        image.putpixel(point, 0)  # isolated dots/accents
    config = profile()
    config["denoise"].update(
        mode="median", actor="fixture-author", reason="Known bright impulse"
    )
    result = normalize_image(image, config, HINT)
    assert result.image.getpixel((40, 35)) == 0
    assert all(
        result.image.getpixel(point) == 0 for point in ((20, 20), (45, 15), (67, 24))
    )
    assert np.all(np.array(result.image) <= np.array(image))
    op = next(o for o in result.operations if o["name"] == "denoise")
    assert op["status"] == "applied" and op["measurements"]["changed_pixels"] > 0
    assert result.transform == [[1, 0, 0], [0, 1, 0], [0, 0, 1]]


def test_denoise_then_deskew_then_resize_order():
    config = profile()
    config["denoise"].update(
        mode="median", actor="fixture-author", reason="Known fixture"
    )
    config["deskew"].update(
        mode="manual", angle=3, actor="fixture-author", reason="Known angle"
    )
    config["target_long_edge"] = 180
    result = normalize_image(text_pattern(), config, HINT)
    names = [o["name"] for o in result.operations]
    assert names.index("denoise") < names.index("deskew") < names.index("resize")
    assert max(result.image.size) == 180
