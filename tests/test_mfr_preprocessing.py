"""Padding preserves pixels and uses the same scale in both directions."""

from io import BytesIO

import numpy as np
from PIL import Image
import pytest

from src.mfr.preprocessing import prepare_crop


def encoded(image):
    stream = BytesIO()
    image.save(stream, format="PNG")
    return stream.getvalue()


@pytest.mark.parametrize("size,padding", [
    ((1200, 100), [0, 550, 0, 550]),
    ((100, 1200), [550, 0, 550, 0]),
    ((20, 11), [0, 4, 0, 5]),
    ((11, 20), [4, 0, 5, 0]),
    ((20, 20), [0, 0, 0, 0]),
])
def test_white_square_padding_preserves_all_pixels(size, padding):
    width, height = size
    pixels = np.arange(width * height * 3, dtype=np.uint8).reshape(height, width, 3)
    image = Image.fromarray(pixels)
    padded, metadata = prepare_crop(encoded(image))
    left, top, right, bottom = padding
    assert metadata["padding_left_top_right_bottom"] == padding
    assert metadata["original_size"] == list(size)
    assert metadata["padded_size"] == [max(size)] * 2
    assert metadata["resized_size"] == [384, 384]
    assert metadata["scale"] == 384 / max(size)
    assert np.array_equal(np.asarray(padded)[top:top + height, left:left + width], pixels)
    expected = Image.new("RGB", (max(size), max(size)), "white")
    expected.paste(image, (left, top))
    assert padded.tobytes() == expected.tobytes()
    assert padded.mode == "RGB"


@pytest.mark.parametrize("mode", ["L", "RGBA", "LA", "P"])
def test_grayscale_and_transparency_have_white_background(mode):
    if mode == "P":
        image = Image.new("P", (7, 3), 0)
        image.info["transparency"] = 0
    else:
        image = Image.new(mode, (7, 3), 0)
    padded, metadata = prepare_crop(encoded(image))
    assert padded.getpixel((0, 0)) == (255, 255, 255)
    assert padded.getpixel((0, 2)) == ((0, 0, 0) if mode == "L" else (255, 255, 255))
    assert metadata["policy"] == "square_white_padding"


def test_budget_rejects_square_allocation_before_image_decode(monkeypatch):
    data = encoded(Image.new("RGB", (1000, 1)))
    monkeypatch.setattr(Image.Image, "convert", lambda *_: pytest.fail("must check budget first"))
    with pytest.raises(ValueError, match="max_pixels"):
        prepare_crop(data, max_pixels=100_000)


@pytest.mark.parametrize("limit", [True, 0, -1, 2.5])
def test_invalid_pixel_budget(limit):
    with pytest.raises(ValueError, match="max_pixels"):
        prepare_crop(b"", limit)
