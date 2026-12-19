"""Export live responses and replay the exact body for each normalized image hash."""

import argparse
import re
import sys
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

from src.contracts.io import loads_json, resolve_path, write_json_exclusive

from .adapter import parse_response
from .artifacts import checked_bytes
from .client import APIResponse
from .errors import OCRError


def export_recording(manifests: list[Path], artifact_root: Path, output: Path) -> dict:
    """Export successful remote pages only; never manufacture a response for failures."""
    if not manifests:
        raise ValueError("At least one remote manifest is required")
    root = Path(artifact_root).resolve(strict=True)
    responses = {}
    source_runs = []
    for manifest_path in manifests:
        path = Path(manifest_path)
        path = path if path.is_absolute() else root / path
        relative = path.absolute().relative_to(root).as_posix()
        content = resolve_path(root, relative).read_bytes()
        manifest = loads_json(content.decode("utf-8"))
        if (
            manifest.get("stage") != "hunyuan_ocr"
            or manifest.get("transport", {}).get("mode") != "remote"
        ):
            raise ValueError("Recording requires a completed remote HunyuanOCR run")
        source_runs.append(
            {
                "run_id": manifest["run_id"],
                "manifest_path": relative,
                "manifest_sha256": sha256(content).hexdigest(),
            }
        )
        for entry in manifest["pages"]:
            page = loads_json(
                checked_bytes(
                    root, entry["sidecar_path"], entry["sidecar_sha256"]
                ).decode("utf-8")
            )
            if page["status"] == "failed" or page["raw_response"] is None:
                raise ValueError(
                    "Cannot record a failed page; select successful remote runs"
                )
            raw = page["raw_response"]
            if not 200 <= raw["http_status"] < 300:
                raise ValueError("Cannot record a non-success HTTP response")
            body = checked_bytes(root, raw["path"], raw["sha256"])
            parse_response(body)
            image = page["input_image"]
            checked_bytes(root, image["path"], image["sha256"])
            pre = loads_json(
                checked_bytes(
                    root,
                    page["preprocessing"]["sidecar_path"],
                    page["preprocessing"]["sidecar_sha256"],
                ).decode("utf-8")
            )
            digest = image["sha256"]
            record = responses.setdefault(
                digest,
                {
                    "input_image_sha256": digest,
                    "http_status": raw["http_status"],
                    "response_sha256": raw["sha256"],
                    "response_body_utf8": body.decode("utf-8"),
                    "source_pages": [],
                },
            )
            if (
                record["response_sha256"] != raw["sha256"]
                or record["http_status"] != raw["http_status"]
            ):
                raise ValueError(
                    "Conflicting online responses for the same normalized image; select one capture"
                )
            record["source_pages"].append(
                {
                    "run_id": manifest["run_id"],
                    "page_id": page["page_id"],
                    "source_path": pre["source"]["path"],
                    "source_sha256": pre["source"]["sha256"],
                    "ocr_sidecar_path": entry["sidecar_path"],
                    "ocr_sidecar_sha256": entry["sidecar_sha256"],
                }
            )
    if not responses:
        raise ValueError("No remote responses to record")
    recording = {
        "recording_format_version": 1,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "matching": "normalized_png_sha256",
        "source_runs": source_runs,
        "responses": list(responses.values()),
    }
    # Validate before publishing; output is exclusive like other stage artifacts.
    _responses(recording)
    Path(output).parent.mkdir(parents=True, exist_ok=True)
    write_json_exclusive(Path(output), recording)
    return recording


def _responses(recording: dict) -> dict[str, APIResponse]:
    try:
        if (
            type(recording["recording_format_version"]) is not int
            or recording["recording_format_version"] != 1
            or recording["matching"] != "normalized_png_sha256"
        ):
            raise ValueError("Unsupported HunyuanOCR recording format")
        if not isinstance(recording["responses"], list) or not recording["responses"]:
            raise ValueError("Recording requires at least one response")
        indexed = {}
        for entry in recording["responses"]:
            digest = entry["input_image_sha256"]
            if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
                raise ValueError("Recording requires normalized image SHA-256")
            if digest in indexed:
                raise ValueError("Duplicate normalized image in recording")
            body = entry["response_body_utf8"].encode("utf-8")
            if sha256(body).hexdigest() != entry["response_sha256"]:
                raise ValueError("Recorded response SHA-256 mismatch")
            status = entry["http_status"]
            if type(status) is not int or not 200 <= status < 300:
                raise ValueError("Recording requires a successful HTTP status")
            parse_response(body)
            indexed[digest] = APIResponse(body, status, 0.0)
    except (KeyError, TypeError, AttributeError, UnicodeError) as error:
        raise ValueError("Invalid HunyuanOCR recording structure") from error
    return indexed


class RecordedHunyuanOCRClient:
    """Offline replay only; unknown images fail instead of receiving unrelated text."""

    def __init__(self, path: Path):
        content = Path(path).read_bytes()
        self.recording_sha256 = sha256(content).hexdigest()
        self.responses = _responses(loads_json(content.decode("utf-8")))

    def describe(self) -> dict:
        return {
            "mode": "mock_recording",
            "recording_sha256": self.recording_sha256,
            "matching": "normalized_png_sha256",
            "response_count": len(self.responses),
        }

    def recognize(self, png: bytes) -> APIResponse:
        response = self.responses.get(sha256(png).hexdigest())
        if response is None:
            raise OCRError(
                "MOCK_IMAGE_NOT_RECORDED",
                "No recorded response for this normalized PNG SHA-256; use the original image and preprocessing config",
            )
        return response


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Export exact online responses into a portable offline recording"
    )
    parser.add_argument("--manifest", action="append", type=Path, required=True)
    parser.add_argument("--artifact-root", type=Path, default=Path("."))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        recording = export_recording(args.manifest, args.artifact_root, args.output)
    except (ValueError, OSError) as error:
        print(str(error), file=sys.stderr)
        return 1
    print(f"Recorded {len(recording['responses'])} images in {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
