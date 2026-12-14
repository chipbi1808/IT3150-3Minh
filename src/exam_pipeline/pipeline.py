"""Thin local adapters for the existing OCR capture and document stages."""

from io import BytesIO
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
import warnings

from PIL import Image, UnidentifiedImageError

from src.contracts.io import output_path, read_json
from src.document_export import export_document
from src.llm_correction.capture import capture_exam_run
from src.llm_correction.capture_progress import atomic_json, digest
from src.llm_correction.client import DeepSeekClient
from src.llm_correction.pipeline import run_correction
from src.llm_correction.full_document import run_full_correction
from .state import CorrectionRetryRequired, check_corrected, read_summary, run_lock, saved_capture, source_hashes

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
                # JPEG's verify() does not decode the pixel stream.
                with Image.open(BytesIO(data)) as image:
                    image.load()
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


def _finish(output, capture, report, *, client, model, retry_correction):
    correction = report["correction"]
    corrected = output_path(output, "corrected.json")
    markdown = output_path(output, "document.md")
    summary = output_path(output, "run-summary.json")
    if corrected.exists():
        if correction["status"] == "not_started":
            raise ValueError("Existing correction has no recorded attempt")
        document, content, corrected_hash = check_corrected(output, correction)
    else:
        if markdown.exists() or correction["status"] == "complete":
            raise ValueError("Previously published correction is missing")
        if correction["status"] == "in_progress" and not retry_correction:
            raise CorrectionRetryRequired("Correction outcome unknown; use --retry-correction explicitly")
        owned = client is None
        whole = correction.get("mode", "spans") == "full-document"
        client = DeepSeekClient(model=model, timeout=(10, 180 if whole else 90),
                                max_tokens=8192 if whole else 4096) if owned else client
        try:
            correction.update(status="in_progress", sources=source_hashes(output),
                              model=getattr(client, "model", "injected-client"))
            if whole:
                attempt = 1
                while output_path(output, f"correction-context/attempt-{attempt:04d}").exists():
                    attempt += 1
                correction["context_dir"] = f"correction-context/attempt-{attempt:04d}"
            report.update(status="correction_incomplete", exit_code=1)
            atomic_json(summary, report)  # Commit intent before the paid API boundary.
            if whole:
                run_full_correction(capture["manifest_path"], corrected, client=client,
                                     context_dir=output_path(output, correction["context_dir"]))
            else:
                run_correction(capture["manifest_path"], corrected, client=client)
        finally:
            if owned:
                client.close()
        document, content, corrected_hash = check_corrected(output, correction)
    correction.update(status="complete", corrected_sha256=corrected_hash)
    if markdown.exists():
        existing = markdown.read_bytes()
        if existing != content or (report["markdown_sha256"] is not None
                                  and digest(existing) != report["markdown_sha256"]):
            raise ValueError("Existing Markdown differs from saved correction")
    else:
        if report["markdown_sha256"] is not None:
            raise ValueError("Previously published Markdown is missing; use the export CLI with a new path")
        report.update(status="export_pending", exit_code=1)
        atomic_json(summary, report)
        export_document(corrected, markdown)
    codes = document["warnings"] if document.get("mode") == "full_document" else [w["code"] for w in document["warnings"]]
    report.update(status=document["status"], exit_code=2 if document["status"] == "review_required" else 0,
                  markdown_sha256=digest(content),
                  warning_codes=sorted(set(codes)))
    report["artifacts"].update(manifest=str(capture["manifest_path"]),
                               corrected=str(corrected), markdown=str(markdown))
    atomic_json(summary, report)
    return report


def run_exam(paths, *, document_id, output_dir, ocr_url, api_key, session=None,
             client=None, model=None, read_timeout=600, wait_timeout=600,
             resume=False, retry_failed=False, retry_correction=False, correction_mode=None):
    """Capture, correct and export, reusing only validated stages on explicit resume.

    A supplied OCR session/correction client remains caller-owned. Completed
    captures can be continued offline without an OCR endpoint or credential.
    """
    if (retry_failed or retry_correction) and not resume:
        raise ValueError("Retry flags require --resume")
    if correction_mode not in (None, "full-document", "spans"):
        raise ValueError("Invalid correction mode")
    images = local_images(paths)
    output = Path(output_dir).absolute()
    with run_lock(output):
        if output.exists() and not resume:
            raise FileExistsError("Choose a new output directory or explicit --resume")
        capture = saved_capture(output, images, document_id) if resume else None
        report = read_summary(output, read_json(output_path(output, "exam-progress.json"))) if resume else None
        if report is not None and correction_mode is not None and correction_mode != report["correction"].get("mode", "spans"):
            raise ValueError("Cannot change correction mode on an existing run; choose a new output")
        if capture is None and report is not None and report["correction"]["status"] != "not_started":
            raise ValueError("An attempted correction cannot have an incomplete OCR inventory")
        if capture is None:
            # Fail configuration before sending any OCR, while retaining offline resume.
            if client is None:
                preflight = DeepSeekClient(model=model)
                preflight.close()
            capture = capture_exam_run(images, list(images), document_id=document_id,
                output_dir=output, base_url=ocr_origin(ocr_url), api_key=api_key,
                session=session, read_timeout=read_timeout, wait_timeout=wait_timeout,
                resume=resume, retry_failed=retry_failed)
        progress = read_json(capture["progress_path"])
        if report is None:
            report = {"schema_version": 1, "document_id": document_id, "run_id": progress["run_id"],
                "status": capture["status"], "exit_code": 1,
                "images": capture["images"], "counts": capture["counts"],
                "model_fingerprint": progress["model_fingerprint"], "warning_codes": [],
                "correction": {"status": "not_started", "mode": correction_mode or "full-document",
                               "sources": {}, "corrected_sha256": None},
                "markdown_sha256": None,
                "artifacts": {"progress": str(capture["progress_path"]), "ocr": str(output / "ocr")}}
        report.update(images=capture["images"], counts=capture["counts"],
                      model_fingerprint=progress["model_fingerprint"])
        if capture["manifest_path"] is None:
            report.update(status=capture["status"], exit_code=1)
            atomic_json(output_path(output, "run-summary.json"), report)
            return report
        return _finish(output, capture, report, client=client, model=model,
                       retry_correction=retry_correction)
