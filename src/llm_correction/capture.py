"""Notebook helper: save ordered OCR responses and publish inventory only when complete."""

import math
from pathlib import Path
import shutil
from urllib.parse import urlsplit

import requests

from src.contracts.io import loads_json, write_bytes_exclusive, write_json_exclusive
from .inputs import load_exam, validate_source_document

MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}


def capture_exam(images, image_order, *, document_id, base_url, api_key, output_dir,
                 session=None, read_timeout=600):
    """Save one exam from explicitly ordered uploads; no spelling API is called.

    images maps uploaded basenames to bytes. The caller owns an injected session.
    A failed capture removes only its newly created output directory.
    """
    if (not isinstance(images, dict) or not images or not isinstance(image_order, list)
            or any(not isinstance(n, str) for n in image_order)
            or len(set(image_order)) != len(images) or len(image_order) != len(images)
            or set(image_order) != set(images)):
        raise ValueError("Declare each uploaded image exactly once, in exam page order")
    for name, data in images.items():
        if (not isinstance(name, str) or Path(name).name != name or "\\" in name
                or Path(name).suffix.lower() not in MIME or not isinstance(data, bytes)
                or not 0 < len(data) <= 15 * 1024 * 1024):
            raise ValueError("Expected PNG/JPEG upload basenames and nonempty bytes up to 15 MiB")
    if not isinstance(document_id, str) or not document_id.strip():
        raise ValueError("A document_id is required")
    url = urlsplit(base_url)
    if (not url.hostname or url.username or url.password or url.query or url.fragment
            or url.path not in ("", "/") or url.scheme not in ("http", "https")
            or (url.scheme == "http" and url.hostname not in ("127.0.0.1", "localhost", "::1"))):
        raise ValueError("Use an HTTPS OCR origin or local HTTP origin without URL credentials")
    if (not isinstance(api_key, str) or not api_key
            or any(ord(c) < 33 or ord(c) == 127 for c in api_key)
            or type(read_timeout) not in (int, float) or not math.isfinite(read_timeout) or read_timeout <= 0):
        raise ValueError("Invalid OCR key or read timeout")
    output = Path(output_dir)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.mkdir()  # Exclusive ownership; never clean up somebody else's existing directory.
    owned = session is None
    transport = requests.Session() if owned else session
    if owned:
        transport.trust_env = False
    try:
        (output / "ocr").mkdir()
        manifest = {"document_id": document_id, "pages": []}
        for index, name in enumerate(image_order, 1):
            with transport.post(base_url.rstrip("/") + "/ocr",
                                files={"image": (name, images[name], MIME[Path(name).suffix.lower()])},
                                headers={"Authorization": "Bearer " + api_key},
                                timeout=(10, read_timeout), allow_redirects=False, stream=True) as response:
                if response.status_code != 200:
                    raise RuntimeError(f"OCR_HTTP_{response.status_code}")
                data = bytearray()
                for chunk in response.iter_content(chunk_size=8192):
                    data.extend(chunk)
                    if len(data) > 32 * 1024 * 1024:
                        raise RuntimeError("OCR_RESPONSE_TOO_LARGE")
            document = loads_json(data.decode("utf-8"))
            validate_source_document(document)
            relative = f"ocr/page-{index:04}.json"
            write_bytes_exclusive(output / relative, bytes(data))
            for page in document["pages"]:
                manifest["pages"].append({"page_index": len(manifest["pages"]) + 1,
                                          "source_json": relative, "source_page_id": page["page_id"]})
        path = output / "exam-input.json"
        write_json_exclusive(path, manifest)
        load_exam(path)  # Check the downloaded tree using the actual local consumer.
        return path
    except (requests.RequestException, ValueError, UnicodeError):
        shutil.rmtree(output)
        raise RuntimeError("OCR_CAPTURE_FAILED: check image responses and connection") from None
    except BaseException:
        shutil.rmtree(output)
        raise
    finally:
        if owned:
            transport.close()
