"""Pixel/geometry and CTC checks independent of the actual model weights."""

from io import BytesIO

import numpy as np
import pytest
from PIL import Image

pytest.importorskip("cv2", reason="Install requirements-svtr-cpu.txt for SVTR preprocessing tests")

from src.svtr.model import SVTRRecognizer, decode_probabilities
from src.svtr.preprocessing import prepare_crop


def png(image):
    stream = BytesIO()
    image.save(stream, format="PNG")
    return stream.getvalue()


@pytest.mark.parametrize("width,height,padding", [
    (200, 80, [0, 0]), (800, 48, [0, 0]), (2000, 80, [20, 20]),
    (2000, 79, [20, 21]), (1, 100, [0, 0]), (801, 48, [0, 1]),
])
def test_preserves_source_pixels_and_ratio(width, height, padding):
    source = Image.new("RGB", (width, height), (20, 80, 130))
    tensor, padded, meta = prepare_crop(png(source))
    top, bottom = padding
    assert meta["vertical_padding_top_bottom"] == padding
    assert padded.size == (width, height + top + bottom)
    assert padded.crop((0, top, width, top + height)).tobytes() == source.tobytes()
    if top:
        assert np.all(np.asarray(padded)[:top] == 255)
    if bottom:
        assert np.all(np.asarray(padded)[-bottom:] == 255)
    resized_width, resized_height = meta["resized_size"]
    assert resized_height == 48 and 1 <= resized_width <= 800
    assert 0 <= resized_width - 48 * width / padded.height < 1
    assert tensor.shape == (1, 3, 48, 800) and tensor.dtype == np.float32
    assert np.all(tensor[:, :, :, resized_width:] == 0)
    assert bool(meta["warnings"]) == bool(top or bottom)


def test_bgr_normalization_and_grayscale():
    tensor, _, _ = prepare_crop(png(Image.new("RGB", (100, 48), (255, 128, 0))))
    np.testing.assert_allclose(tensor[0, :, 20, 20], [-1, 128 / 255 * 2 - 1, 1], atol=1e-7)
    tensor, _, _ = prepare_crop(png(Image.new("L", (100, 48), 255)))
    assert np.all(tensor[0, :, :, :100] == 1)
    tensor, _, _ = prepare_crop(png(Image.new("RGBA", (100, 48), (0, 0, 0, 0))))
    assert np.all(tensor[0, :, :, :100] == 1)


def test_padding_budget_checked_before_allocating():
    data = png(Image.new("L", (2000, 80)))
    with pytest.raises(ValueError, match="max_pixels"):
        prepare_crop(data, max_pixels=200_000)  # source fits, padded image does not
    with pytest.raises((OSError, ValueError)):
        prepare_crop(b"not an image")


def probabilities(path, classes=4):
    values = np.zeros((1, len(path), classes), dtype=np.float32)
    values[0, np.arange(len(path)), path] = 1
    return values


def test_ctc_repetition_blank_unicode_and_space():
    vocabulary = ["", "ế", "đ", " "]
    assert decode_probabilities(probabilities([1, 1, 0, 1, 3, 3, 2]), vocabulary) == [("ếế đ", 1.0)]
    assert decode_probabilities(probabilities([0, 0]), vocabulary) == [("", None)]
    with pytest.raises(ValueError):
        decode_probabilities(np.zeros((1, 3, 4)), vocabulary)
    values = probabilities([1])
    values[0, 0, 1] = np.nan
    with pytest.raises(ValueError):
        decode_probabilities(values, vocabulary)


def lightweight_recognizer(path=(1, 0)):
    recognizer = object.__new__(SVTRRecognizer)
    recognizer.max_pixels = 40_000_000
    recognizer.vocabulary = ["", "ế", "đ", " "]
    recognizer.forward = lambda tensor: probabilities(path)
    return recognizer


def test_recognizer_persists_separate_input_and_handles_failure(tmp_path):
    data = png(Image.new("L", (2000, 80), 200))
    target = tmp_path / "input.png"
    recognizer = lightweight_recognizer()
    result = recognizer.recognize_bytes(data, input_path=target)
    assert result["status"] == "ok" and result["text"] == "ế"
    assert result["preprocessing"]["vertical_padding_top_bottom"] == [20, 20]
    assert target.is_file() and result["model_input"]["sha256"]
    with pytest.raises(FileExistsError):
        recognizer.recognize_bytes(data, input_path=target)
    assert recognizer.recognize_bytes(b"broken")["status"] == "failed"
    recognizer.forward = lambda tensor: (_ for _ in ()).throw(RuntimeError("bad predictor"))
    result = recognizer.recognize_bytes(data)
    assert result["status"] == "failed" and result["preprocessing"] is not None


def test_empty_prediction_has_no_confidence():
    for path in ([0, 0], [3, 3]):
        result = lightweight_recognizer(path).recognize_bytes(png(Image.new("L", (20, 20))))
        assert result["status"] == "empty_prediction" and result["confidence"] is None
