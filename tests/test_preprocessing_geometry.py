"""Matrices are checked against image pixels, not only matrix algebra."""

import math
from hashlib import sha256

import numpy as np
import pytest
from PIL import Image

from src.preprocessing.core import normalize_image
from src.preprocessing.geometry import (
    invert,
    map_bbox,
    map_point,
    multiply,
    rotate_expand,
)
from src.preprocessing.io import load_source
from tests.test_preprocessing import profile

HINT = {
    "rotation_ccw": 0,
    "actor": "synthetic-tester",
    "reason": "Known fixture orientation",
}


def marked():
    image = Image.new("L", (31, 19), 255)
    for x, y, v in [(2, 3, 10), (25, 4, 70), (7, 15, 130)]:
        image.putpixel((x, y), v)
    return image


@pytest.mark.parametrize("exif", range(1, 9))
def test_all_exif_matrices_match_pixel_centers(exif):
    image = marked()
    image.getexif()[274] = exif
    result = normalize_image(image, profile(), HINT)
    assert not result.issues
    for x, y in [(2, 3), (25, 4), (7, 15)]:
        nx, ny = map_point(result.transform, (x + 0.5, y + 0.5))
        assert result.image.getpixel((int(nx), int(ny))) == image.getpixel((x, y))
        assert map_point(invert(result.transform), (nx, ny)) == pytest.approx(
            (x + 0.5, y + 0.5), abs=1e-10
        )
    assert image.getexif()[274] == exif


@pytest.mark.parametrize("angle", [0, 90, 180, 270])
def test_hint_after_exif_and_resize(angle):
    config = profile()
    config["target_long_edge"] = 62
    config["allow_upscale"] = True
    image = marked()
    image.getexif()[274] = 6
    result = normalize_image(image, config, {**HINT, "rotation_ccw": angle})
    assert max(result.image.size) == 62
    assert result.image.size in ((38, 62), (62, 38))
    assert map_point(
        invert(result.transform), map_point(result.transform, (3.5, 4.5))
    ) == pytest.approx((3.5, 4.5), abs=1e-10)


@pytest.mark.parametrize("angle", [-7.5, 7.5, 90, 180])
def test_rotation_canvas_and_pixel_landmark(angle):
    image = Image.new("L", (61, 41), 255)
    for x in range(18, 23):
        for y in range(13, 18):
            image.putpixel((x, y), 0)
    output, matrix = rotate_expand(image, angle)
    for point in ((0, 0), (61, 0), (61, 41), (0, 41)):
        x, y = map_point(matrix, point)
        assert -1e-10 <= x <= output.width + 1e-10
        assert -1e-10 <= y <= output.height + 1e-10
    x, y = map_point(matrix, (20.5, 15.5))
    assert output.getpixel((int(x), int(y))) < 40


def test_bbox_four_corners_and_outward_rounding():
    m = [[1, 0.5, 2], [0, 1, 3], [0, 0, 1]]
    polygon, bbox = map_bbox(m, [0, 0, 4, 6])
    assert polygon == [[2, 3], [6, 3], [9, 9], [5, 9]]
    assert bbox == [2, 3, 9, 9]
    assert multiply(invert(m), m) == [[1, 0, 0], [0, 1, 0], [0, 0, 1]]


@pytest.mark.parametrize(
    "matrix",
    [
        [[0, 0, 0], [0, 0, 0], [0, 0, 1]],
        [[1, 0, 0], [0, 1, 0], [1, 0, 1]],
        [[math.inf, 0, 0], [0, 1, 0], [0, 0, 1]],
        [[1, 0], [0, 1]],
    ],
)
def test_invalid_matrix_rejected(matrix):
    with pytest.raises(ValueError):
        invert(matrix)


def test_unknown_orientation_and_invalid_hint_are_explicit():
    assert (
        normalize_image(marked(), profile()).issues[0][0] == "ORIENTATION_UNCONFIRMED"
    )
    with pytest.raises(ValueError):
        normalize_image(marked(), profile(), {**HINT, "rotation_ccw": True})


def test_clean_identity_does_not_resample():
    image = marked()
    before = np.array(image)
    result = normalize_image(image, profile(), HINT)
    assert np.array_equal(before, np.array(result.image))
    assert result.transform == [[1, 0, 0], [0, 1, 0], [0, 0, 1]]


@pytest.mark.parametrize("suffix", [".png", ".tiff"])
@pytest.mark.parametrize("exif", range(1, 9))
def test_file_decoder_preserves_raw_frame_before_exif(tmp_path, suffix, exif):
    image = marked()
    image.getexif()[274] = exif
    path = tmp_path / ("marked" + suffix)
    image.save(path, exif=image.getexif())
    record = {
        "image_id": "source",
        "revision_id": "r1",
        "page_id": "p1",
        "role": "original",
        "status": "ready",
        "path": path.name,
        "size": {"width": 31, "height": 19},
        "sha256": sha256(path.read_bytes()).hexdigest(),
    }
    decoded, _ = load_source(tmp_path, record, profile())
    assert decoded.size == image.size
    assert np.array_equal(np.array(decoded), np.array(image))
    result = normalize_image(decoded, profile(), HINT)
    for x, y in ((2, 3), (25, 4), (7, 15)):
        nx, ny = map_point(result.transform, (x + 0.5, y + 0.5))
        assert result.image.getpixel((int(nx), int(ny))) == image.getpixel((x, y))
