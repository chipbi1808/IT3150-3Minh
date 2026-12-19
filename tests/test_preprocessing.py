"""Safe decoding and the first complete single-page path."""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path

import pytest
from PIL import Image

from src.contracts.io import read_json
from src.preprocessing.core import normalize_image
from src.preprocessing.io import InputError, load_source, save_png


def profile():
    return read_json(
        Path(__file__).resolve().parents[1] / "examples/preprocessing_config.json"
    )


def source(root, mode="RGB", suffix=".png"):
    p = root / ("input" + suffix)
    Image.new(mode, (80, 100), "white").save(p)
    return {
        "image_id": "original",
        "revision_id": "original-r1",
        "page_id": "p1",
        "role": "original",
        "status": "ready",
        "path": p.name,
        "size": {"width": 80, "height": 100},
        "sha256": sha256(p.read_bytes()).hexdigest(),
    }


@pytest.mark.parametrize("suffix", [".png", ".jpg", ".tiff"])
def test_decode_normalize_and_save_preserves_source(tmp_path, suffix):
    record = source(tmp_path, suffix=suffix)
    before = (tmp_path / record["path"]).read_bytes()
    image, digest = load_source(tmp_path, record, profile())
    result = normalize_image(image, profile())
    save_png(tmp_path / "normalized.png", result.image)
    with Image.open(tmp_path / "normalized.png") as output:
        assert output.mode == "L" and output.size == (80, 100)
    assert digest == record["sha256"]
    assert (tmp_path / record["path"]).read_bytes() == before
    assert image.mode == "RGB"  # core never mutates the input
    assert result.transform == [[1, 0, 0], [0, 1, 0], [0, 0, 1]]


def test_alpha_composite_is_white_and_png_strips_exif(tmp_path):
    image = Image.new("RGBA", (10, 10), (0, 0, 0, 0))
    image.getexif()[274] = 1
    result = normalize_image(image, profile())
    save_png(tmp_path / "normalized.png", result.image)
    with Image.open(tmp_path / "normalized.png") as output:
        assert output.getpixel((0, 0)) == 255
        assert not output.getexif()


@pytest.mark.parametrize(
    "kind",
    [
        "empty",
        "corrupt",
        "truncated",
        "format",
        "frames",
        "bytes",
        "pixels",
        "dimension",
        "hash",
        "size",
        "escape",
        "masked",
    ],
)
def test_invalid_source_fails_explicitly(tmp_path, kind):
    record = source(tmp_path)
    config = profile()
    path = tmp_path / record["path"]
    if kind == "empty":
        path.write_bytes(b"")
    elif kind == "corrupt":
        path.write_bytes(b"not an image")
    elif kind == "truncated":
        path.write_bytes(path.read_bytes()[:45])
    elif kind == "format":
        Image.new("RGB", (80, 100)).save(path, format="BMP")
    elif kind == "frames":
        Image.new("RGB", (80, 100)).save(
            path, save_all=True, append_images=[Image.new("RGB", (80, 100), "red")]
        )
    elif kind == "bytes":
        config["max_bytes"] = 5
    elif kind == "pixels":
        config["max_pixels"] = 10
    elif kind == "dimension":
        config["max_dimension"] = 10
    elif kind == "hash":
        record["sha256"] = "0" * 64
    elif kind == "size":
        record["size"]["width"] = 79
    elif kind == "escape":
        record["path"] = "../outside.png"
    else:
        record["role"] = "masked"
    # Rehash malformed uploads so the decoder, rather than the integrity gate, is tested.
    if kind in ("empty", "corrupt", "truncated", "format", "frames"):
        record["sha256"] = sha256(path.read_bytes()).hexdigest()
    with pytest.raises((InputError, ValueError)):
        load_source(tmp_path, record, config)


def test_existing_output_and_hardlink_are_not_overwritten(tmp_path):
    record = source(tmp_path)
    image = Image.new("L", (10, 10))
    path = tmp_path / record["path"]
    before = path.read_bytes()
    with pytest.raises(FileExistsError):
        save_png(path, image)
    (tmp_path / "alias.png").hardlink_to(path)
    with pytest.raises(FileExistsError):
        save_png(tmp_path / "alias.png", image)
    assert path.read_bytes() == before


def test_input_config_is_unchanged():
    config = profile()
    before = deepcopy(config)
    normalize_image(Image.new("L", (10, 10), 255), config)
    assert config == before


def test_decoder_bomb_limit_is_an_explicit_failure(tmp_path, monkeypatch):
    record = source(tmp_path)
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 10)
    with pytest.raises(InputError, match="decoded safely"):
        load_source(tmp_path, record, profile())
