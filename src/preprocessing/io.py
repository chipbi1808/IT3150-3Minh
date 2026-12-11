"""Bounded local image reads and exclusive writes; no model or web dependencies."""

import os
import stat
import warnings
from hashlib import sha256
from io import BytesIO
from pathlib import Path

from PIL import Image

from src.contracts.io import output_path, resolve_path, write_json_exclusive
from src.contracts.validators import validate_structure

from .contract import InputError, check_dimensions, validate_config

__all__ = [
    "InputError",
    "load_source",
    "output_path",
    "read_snapshot",
    "save_png",
    "write_json_exclusive",
]


def read_snapshot(root: Path, relative: str, config: dict) -> bytes:
    """Read a bounded regular file snapshot within the artifact root."""
    validate_config(config)
    try:
        path = resolve_path(root, relative)
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode):
                raise InputError("INVALID_SOURCE", "Source must be a regular file")
            if info.st_size > config["max_bytes"]:
                raise InputError(
                    "IMAGE_LIMIT_EXCEEDED", "Image exceeds configured byte limit"
                )
            data = stream.read(config["max_bytes"] + 1)
    except (OSError, ValueError) as error:
        if isinstance(error, InputError):
            raise
        raise InputError("IMAGE_READ_FAILED", str(error)) from error
    if len(data) > config["max_bytes"]:
        raise InputError("IMAGE_LIMIT_EXCEEDED", "Image exceeds configured byte limit")
    return data


def load_source(root: Path, record: dict, config: dict) -> tuple[Image.Image, str]:
    """Decode a bounded byte snapshot, preserving the raw, pre-EXIF coordinate frame."""
    validate_config(config)
    validate_structure("image", record)
    if record["role"] not in ("original", "edited") or record["status"] != "ready":
        raise InputError(
            "INVALID_SOURCE", "Source must be a ready original or edited page"
        )
    data = read_snapshot(root, record["path"], config)
    path = resolve_path(root, record["path"])
    if not data or len(data) > config["max_bytes"]:
        raise InputError("IMAGE_LIMIT_EXCEEDED", "Image is empty or exceeds byte limit")
    digest = sha256(data).hexdigest()
    if record.get("sha256") is not None and record["sha256"] != digest:
        raise InputError(
            "SOURCE_HASH_MISMATCH", "Source bytes differ from declared SHA-256", digest
        )
    formats = {
        ".png": "PNG",
        ".jpg": "JPEG",
        ".jpeg": "JPEG",
        ".tif": "TIFF",
        ".tiff": "TIFF",
    }
    try:
        # Official Pillow decode limits: https://pillow.readthedocs.io/en/stable/reference/Image.html
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(data)) as image:
                if image.format != formats.get(path.suffix.lower()):
                    raise InputError(
                        "UNSUPPORTED_FORMAT",
                        "Actual image format and allowlisted extension must match",
                    )
                # TIFF reports orientation-adjusted size and transposes on load.
                # Keep the canonical source frame at raw raster edges, as for PNG/JPEG.
                raw_size = (
                    (image.tag_v2[256], image.tag_v2[257])
                    if image.format == "TIFF"
                    else image.size
                )
                tiff_orientation = (
                    image.getexif().get(274, 1) if image.format == "TIFF" else None
                )
                check_dimensions(raw_size, config)
                if getattr(image, "n_frames", 1) != 1:
                    raise InputError(
                        "MULTIPLE_FRAMES",
                        "Multi-frame input must be split explicitly before preprocessing",
                    )
                if record.get("size") != {"width": raw_size[0], "height": raw_size[1]}:
                    raise InputError(
                        "SOURCE_SIZE_MISMATCH",
                        "Declared dimensions differ from raw decoded raster",
                    )
                if image.mode not in ("1", "L", "LA", "P", "RGB", "RGBA", "CMYK"):
                    raise InputError(
                        "UNSUPPORTED_MODE",
                        "Image bit depth/color mode needs explicit conversion",
                    )
                image.verify()
            with Image.open(BytesIO(data)) as image:
                image.load()
                result = image.copy()
                # copy() does not always retain lazily loaded EXIF state.
                result.info = dict(image.info)
                if tiff_orientation is not None:
                    result = _restore_tiff_raw_frame(result, tiff_orientation)
                if result.size != raw_size:
                    raise InputError(
                        "SOURCE_SIZE_MISMATCH",
                        "Decoder did not preserve the expected raw frame",
                    )
        return result, digest
    except InputError as error:
        error.observed_sha256 = digest
        raise
    except (
        OSError,
        ValueError,
        SyntaxError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ) as error:
        raise InputError(
            "IMAGE_DECODE_FAILED", "Image cannot be fully decoded safely", digest
        ) from error


def _restore_tiff_raw_frame(image: Image.Image, orientation: int) -> Image.Image:
    """Undo Pillow 11.3 TIFF's automatic transpose using lossless inverse permutations.

    No private decoder attributes or vendor patches are changed.
    Source: https://github.com/python-pillow/Pillow/blob/11.3.0/src/PIL/TiffImagePlugin.py
    """
    inverse = {
        2: Image.Transpose.FLIP_LEFT_RIGHT,
        3: Image.Transpose.ROTATE_180,
        4: Image.Transpose.FLIP_TOP_BOTTOM,
        5: Image.Transpose.TRANSPOSE,
        6: Image.Transpose.ROTATE_90,
        7: Image.Transpose.TRANSVERSE,
        8: Image.Transpose.ROTATE_270,
    }.get(orientation)
    if inverse is not None:
        image = image.transpose(inverse)
    exif = image.getexif()
    exif[274] = orientation
    image.info["exif"] = exif.tobytes()
    image.info["preprocessing_decoder"] = {
        "tiff_auto_orientation_restored": orientation
    }
    return image


def save_png(path: Path, image: Image.Image) -> str:
    """Create a new, metadata-free PNG. Existing paths (including aliases) are refused."""
    clean = Image.frombytes("L", image.size, image.convert("L").tobytes())
    with Path(path).open("xb") as stream:
        clean.save(stream, format="PNG")
        stream.flush()
        os.fsync(stream.fileno())
    return sha256(Path(path).read_bytes()).hexdigest()
