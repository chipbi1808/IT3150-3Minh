"""Thin local adapters for the existing OCR capture and document stages."""

from io import BytesIO
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
import warnings

from PIL import Image, UnidentifiedImageError

from src.llm_correction.capture import capture_exam_run

MAX_IMAGE_BYTES = 15 * 1024 * 1024
MAX_IMAGE_PIXELS = 20_000_000
FORMATS = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG"}


def ocr_origin(url):
    """Accept the documented /ocr endpoint or origin, without URL credentials."""
    if not isinstance(url, str) or any(ord(c) <= 32 or ord(c) == 127 for c in url):
        raise ValueError("Set a valid OCR endpoint")
    parsed = urlsplit(url)
    if (not parsed.hostname or parsed.username is not None or parsed.password is not None
            or parsed.query or parsed.fragment or parsed.path not in ("", "/", "/ocr", "/ocr/")
            or parsed.scheme not in ("http", "https") or "\\" in url
            or (parsed.scheme == "http" and parsed.hostname not in ("localhost", "127.0.0.1", "::1"))):
        raise ValueError("Use an HTTPS OCR endpoint or localhost without credentials/query")
    parsed.port  # Reject malformed ports before a request.
    return urlunsplit((parsed.scheme, parsed.netloc, "", "", ""))


def local_images(paths):
    """Read a validated, ordered image inventory before creating a run."""
    images = {}
    seen = set()
    for value in paths:
        path = Path(value)
        if path.name in images or path.resolve() in seen or path.suffix.lower() not in FORMATS:
            raise ValueError("Images must have distinct paths/basenames and PNG/JPEG extensions")
        with path.open("rb") as stream:
            data = stream.read(MAX_IMAGE_BYTES + 1)
        if not 0 < len(data) <= MAX_IMAGE_BYTES:
            raise ValueError("Image exceeds the 15 MiB limit or is empty")
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(BytesIO(data)) as image:
                    if image.format != FORMATS[path.suffix.lower()] or image.width * image.height > MAX_IMAGE_PIXELS:
                        raise ValueError("Image format mismatch or more than 20 million pixels")
                    image.verify()
        except (UnidentifiedImageError, Image.DecompressionBombError, Image.DecompressionBombWarning, SyntaxError) as error:
            raise ValueError("Invalid PNG/JPEG image") from error
        seen.add(path.resolve())
        images[path.name] = data
    if not images:
        raise ValueError("Declare at least one image, in page order")
    return images


def capture_local(paths, *, document_id, output_dir, ocr_url, api_key,
                  session=None, read_timeout=600, wait_timeout=600, resume=False, retry_failed=False):
    """Capture original image bytes with the existing durable progress contract."""
    origin = ocr_origin(ocr_url)
    images = local_images(paths)
    return capture_exam_run(images, list(images), document_id=document_id, base_url=origin,
        api_key=api_key, output_dir=output_dir, session=session, read_timeout=read_timeout,
        wait_timeout=wait_timeout, resume=resume, retry_failed=retry_failed)
