"""Read verified preprocessing snapshots and persist exclusive OCR artifacts."""

import os
import re
from hashlib import sha256
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw

from src.contracts.io import loads_json, relative_path, resolve_path
from src.contracts.validators import validate_bundle
from src.preprocessing.contract import validate_manifest
from src.preprocessing.io import read_snapshot

from .errors import OCRError


def save_bytes(path: Path, data: bytes) -> str:
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    return sha256(data).hexdigest()


def save_image(path: Path, image: Image.Image) -> str:
    stream = BytesIO()
    image.save(stream, format="PNG")
    return save_bytes(path, stream.getvalue())


def checked_bytes(root: Path, relative: str, digest: str) -> bytes:
    data = resolve_path(root, relative).read_bytes()
    if sha256(data).hexdigest() != digest:
        raise OCRError(
            "ARTIFACT_HASH_MISMATCH", "Preprocessing artifact SHA-256 does not match"
        )
    return data


def load_preprocessing(root: Path, manifest_path: Path) -> tuple[dict, dict, bytes]:
    path = Path(manifest_path)
    path = path if path.is_absolute() else root / path
    relative = path.absolute().relative_to(root).as_posix()
    content = resolve_path(root, relative).read_bytes()
    manifest = loads_json(content.decode("utf-8"))
    try:
        if manifest["artifact_format_version"] != 1 or manifest["status"] not in (
            "success",
            "review_required",
            "failed",
        ):
            raise ValueError("Invalid preprocessing manifest version/status")
        bundle = loads_json(
            checked_bytes(
                root, manifest["bundle_path"], manifest["bundle_sha256"]
            ).decode("utf-8")
        )
        validate_bundle(bundle)
        if bundle["stage"] != "preprocessing" or bundle["run_id"] != manifest["run_id"]:
            raise ValueError("Expected a completed preprocessing run")
        expected = [
            (p["page_id"], p["page_index"])
            for p in sorted(bundle["pages"], key=lambda p: p["page_index"])
        ]
        actual = [(p["page_id"], p["page_index"]) for p in manifest["pages"]]
        if not expected or expected != actual:
            raise ValueError(
                "Preprocessing manifest page inventory does not match bundle"
            )
        for entry in manifest["pages"]:
            if entry["status"] not in ("success", "review_required", "failed"):
                raise ValueError("Invalid preprocessing page status")
            relative_path(entry["sidecar_path"])
            if not isinstance(entry["sidecar_sha256"], str) or not re.fullmatch(
                r"[0-9a-f]{64}", entry["sidecar_sha256"]
            ):
                raise ValueError("Invalid preprocessing sidecar SHA-256")
        status = aggregate_status([p["status"] for p in manifest["pages"]])
        if status != manifest["status"]:
            raise ValueError(
                "Preprocessing manifest aggregate status does not match pages"
            )
    except (KeyError, TypeError) as error:
        raise ValueError("Incomplete preprocessing manifest") from error
    return manifest, bundle, content


def load_page(
    root: Path, entry: dict, bundle: dict
) -> tuple[dict, bytes | None, Image.Image | None]:
    sidecar = loads_json(
        checked_bytes(root, entry["sidecar_path"], entry["sidecar_sha256"]).decode(
            "utf-8"
        )
    )
    validate_manifest(sidecar)
    if sidecar["page_id"] != entry["page_id"] or sidecar["status"] != entry["status"]:
        raise OCRError(
            "PREPROCESSING_MISMATCH",
            "Preprocessing sidecar does not match manifest page",
        )
    if sidecar["run_id"] != bundle["run_id"]:
        raise OCRError(
            "PREPROCESSING_MISMATCH", "Preprocessing sidecar run does not match bundle"
        )
    canonical = bundle.get("preprocessing_records")
    if canonical is not None and sidecar not in canonical:
        raise OCRError(
            "PREPROCESSING_MISMATCH",
            "Preprocessing sidecar is not the canonical record",
        )
    record = sidecar["output"]
    if record is None or sidecar["status"] == "failed":
        return sidecar, None, None
    if record not in bundle["images"]:
        raise OCRError(
            "PREPROCESSING_MISMATCH", "Normalized image is not in preprocessing bundle"
        )
    data = read_snapshot(root, record["path"], sidecar["config"])
    if sha256(data).hexdigest() != record["sha256"]:
        raise OCRError(
            "ARTIFACT_HASH_MISMATCH", "Normalized image SHA-256 does not match"
        )
    with Image.open(BytesIO(data)) as source:
        if (
            source.format != "PNG"
            or source.mode != "L"
            or source.size != (record["size"]["width"], record["size"]["height"])
        ):
            raise OCRError(
                "PREPROCESSING_MISMATCH",
                "Normalized PNG dimensions/mode differ from metadata",
            )
        source.load()
        image = source.copy()
    return sidecar, data, image


def aggregate_status(statuses: list[str]) -> str:
    if any(
        s not in ("success", "no_content", "review_required", "failed")
        for s in statuses
    ):
        raise ValueError("Unknown page status")
    if "failed" in statuses:
        return "failed"
    if "review_required" in statuses:
        return "review_required"
    return "success"


def render_lines(
    root: Path, directory: Path, image: Image.Image, lines: list[dict]
) -> dict:
    overlay = image.convert("RGB")
    draw = ImageDraw.Draw(overlay)
    crops = directory / "crops"
    crops.mkdir()
    for line in lines:
        x0, y0, x1, y1 = line["bbox"]
        crop = crops / f"line_{line['reading_order']:04d}.png"
        line["crop_path"] = crop.relative_to(root).as_posix()
        line["crop_sha256"] = save_image(crop, image.crop((x0, y0, x1, y1)))
        # xyxy uses exclusive right/bottom pixel edges; Pillow drawing is inclusive.
        draw.rectangle((x0, y0, x1 - 1, y1 - 1), outline="red", width=2)
        draw.text((x0, y0), str(line["reading_order"]), fill="blue")
    path = directory / "overlay.png"
    return {
        "path": path.relative_to(root).as_posix(),
        "sha256": save_image(path, overlay),
    }
