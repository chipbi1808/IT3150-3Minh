"""Render uploaded PDFs in bounded Poppler subprocesses for the OCR pipeline."""

from pathlib import Path
import os
import re
import shutil
import signal
import subprocess
import tempfile
from time import monotonic

from PIL import Image

from .store import WebError

MAX_PAGES = 20
MAX_PIXELS = 20_000_000
MAX_IMAGE_BYTES = 15 * 1024 * 1024
MAX_PDF_BYTES = 30 * 1024 * 1024


def _run_limited(command, *, cwd, timeout):
    prlimit = shutil.which("prlimit")
    if prlimit:
        command = [
            prlimit,
            "--as=1073741824",
            "--cpu=25",
            "--fsize=33554432",
            "--",
            *command,
        ]
    try:
        process = subprocess.Popen(
            command,
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            close_fds=True,
            start_new_session=True,
        )
    except OSError:
        raise WebError("PDF_RENDERER_UNAVAILABLE", 503) from None
    try:
        output, _ = process.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.communicate()
        raise WebError("PDF_RENDER_TIMEOUT", 422) from None
    if process.returncode:
        raise WebError("INVALID_OR_ENCRYPTED_PDF", 422)
    return output


def render_pdf(data):
    if len(data) > MAX_PDF_BYTES or not data.startswith(b"%PDF-"):
        raise WebError("INVALID_PDF", 422)
    if not shutil.which("pdfinfo") or not shutil.which("pdftoppm"):
        raise WebError("PDF_RENDERER_UNAVAILABLE", 503)
    with tempfile.TemporaryDirectory(prefix="exam-pdf-") as temp_dir:
        root = Path(temp_dir)
        source = root / "source.pdf"
        source.write_bytes(data)
        info = _run_limited([shutil.which("pdfinfo"), str(source)], cwd=root, timeout=30)
        match = re.search(rb"^Pages:\s+(\d+)\s*$", info, re.MULTILINE)
        if not match:
            raise WebError("INVALID_OR_ENCRYPTED_PDF", 422)
        page_count = int(match.group(1))
        if not 1 <= page_count <= MAX_PAGES:
            raise WebError("INVALID_PDF_PAGE_COUNT", 422)
        images = []
        deadline = monotonic() + 180
        for number in range(1, page_count + 1):
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise WebError("PDF_RENDER_TIMEOUT", 422)
            prefix = root / f"page-{number:04d}"
            _run_limited(
                [
                    shutil.which("pdftoppm"),
                    "-f", str(number), "-l", str(number),
                    "-scale-to", "2000", "-jpeg", "-jpegopt", "quality=95",
                    "-singlefile", str(source), str(prefix),
                ],
                cwd=root,
                timeout=min(20, remaining),
            )
            path = prefix.with_suffix(".jpg")
            try:
                encoded = path.read_bytes()
                with Image.open(path) as image:
                    image.load()
                    width, height = image.size
                    if image.format != "JPEG" or width * height > MAX_PIXELS:
                        raise WebError("PDF_PAGE_TOO_LARGE", 422)
            except (OSError, ValueError):
                raise WebError("PDF_RENDER_FAILED", 422) from None
            if not encoded or len(encoded) > MAX_IMAGE_BYTES:
                raise WebError("PDF_PAGE_TOO_LARGE", 422)
            images.append(encoded)
        return images
