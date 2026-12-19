"""Preserve formula geometry with centered white padding before model resize."""

from io import BytesIO

from PIL import Image

MAX_PIXELS = 40_000_000
PREPROCESSING = {
    "policy": "square_white_padding",
    "version": 1,
    "color": "RGB",
    "shape": [3, 384, 384],
    "interpolation": "pillow_bicubic",
    "padding_pixel_value": 255,
    "normalization": "(x/255 - 0.5)/0.5",
}


def prepare_crop(data, max_pixels=MAX_PIXELS):
    """Return the padded RGB image; the pinned processor performs final resize.

    Padding preserves every source pixel. Check the square allocation budget
    before decoding or allocating so very wide crops cannot exhaust memory.
    """
    if type(max_pixels) is not int or max_pixels < 1:
        raise ValueError("max_pixels must be a positive integer")
    with Image.open(BytesIO(data)) as source:
        width, height = source.size
        side = max(width, height)
        if side * side > max_pixels:
            raise ValueError("Padded recognition input exceeds max_pixels")
        if source.mode in ("RGBA", "LA") or "transparency" in source.info:
            rgba = source.convert("RGBA")
            image = Image.new("RGB", source.size, "white")
            image.paste(rgba, mask=rgba.getchannel("A"))
        else:
            image = source.convert("RGB")
    left, top = (side - width) // 2, (side - height) // 2
    right, bottom = side - width - left, side - height - top
    padded = Image.new("RGB", (side, side), "white")
    padded.paste(image, (left, top))
    metadata = {
        **PREPROCESSING,
        "original_size": [width, height],
        "padded_size": [side, side],
        "resized_size": [384, 384],
        "padding_left_top_right_bottom": [left, top, right, bottom],
        "scale": 384 / side,
        "warnings": ["MFR_SQUARE_PADDED"] if width != height else [],
    }
    return padded, metadata
