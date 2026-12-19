"""Prepare fixed-width SVTR inputs without horizontally squeezing long lines."""

from io import BytesIO

import numpy as np
from PIL import Image

MAX_PIXELS = 40_000_000
PREPROCESSING = {
    "policy": "vertical_white_padding",
    "version": 1,
    "color": "BGR",
    "shape": [3, 48, 800],
    "interpolation": "opencv_linear",
    "vertical_padding_pixel_value": 255,
    "right_padding_normalized_value": 0,
    "normalization": "(x/255 - 0.5)/0.5",
}


def prepare_crop(data: bytes, max_pixels: int = MAX_PIXELS):
    """Return NCHW tensor, padded RGB image, and auditable geometry metadata.

    White pixel padding happens before resize/normalization. Right tensor
    padding happens after normalization and is zero, as in training.
    """
    import cv2

    if type(max_pixels) is not int or max_pixels < 1:
        raise ValueError("max_pixels must be a positive integer")
    with Image.open(BytesIO(data)) as source:
        width, height = source.size
        padded_height = max(height, (width * 48 + 799) // 800)
        if width * padded_height > max_pixels:
            raise ValueError("Padded recognition input exceeds max_pixels")
        # Resolve transparency against white, rather than introducing black ink.
        if source.mode in ("RGBA", "LA") or "transparency" in source.info:
            rgba = source.convert("RGBA")
            image = Image.new("RGB", source.size, "white")
            image.paste(rgba, mask=rgba.getchannel("A"))
        else:
            image = source.convert("RGB")
    top = (padded_height - height) // 2
    bottom = padded_height - height - top
    padded = Image.new("RGB", (width, padded_height), "white")
    padded.paste(image, (0, top))
    resized_width = (48 * width + padded_height - 1) // padded_height
    pixels = np.asarray(padded)[:, :, ::-1]
    resized = cv2.resize(pixels, (resized_width, 48), interpolation=cv2.INTER_LINEAR)
    normalized = resized.astype(np.float32).transpose(2, 0, 1) / 255
    normalized -= 0.5
    normalized /= 0.5
    tensor = np.zeros((1, 3, 48, 800), dtype=np.float32)
    tensor[0, :, :, :resized_width] = normalized
    metadata = {
        "original_size": [width, height],
        "padded_size": [width, padded_height],
        "resized_size": [resized_width, 48],
        "vertical_padding_top_bottom": [top, bottom],
        "valid_ratio": resized_width / 800,
        "warnings": ["LONG_LINE_VERTICAL_PADDED"] if top or bottom else [],
    }
    return tensor, padded, metadata
