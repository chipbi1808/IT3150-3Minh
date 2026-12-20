"""Prepare canonical upload metadata from a non-recursive directory scan."""

import re
import warnings
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from PIL import Image

from src.contracts.validators import STAGES, validate_bundle

from .contract import InputError, fingerprint, validate_config
from .io import load_source, read_snapshot

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".tif", ".tiff"}


@dataclass
class ScannedInput:
    bundle: dict
    inventory: dict


def _natural_key(path: Path) -> tuple:
    parts = tuple(
        (1, int(p)) if p.isdecimal() else (0, p.casefold())
        for p in re.split(r"([0-9]+)", path.name)
    )
    return parts, path.name


def _source(root: Path, path: Path, page_id: str, config: dict) -> tuple[dict, list]:
    relative = path.relative_to(root).as_posix()
    record = {
        "image_id": page_id + "-original",
        "revision_id": page_id + "-unread",
        "page_id": page_id,
        "role": "original",
        "path": relative,
        "status": "failed",
    }
    issues = []
    try:
        data = read_snapshot(root, relative, config)
        record["sha256"] = sha256(data).hexdigest()
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(data)) as image:
                size = (
                    (image.tag_v2[256], image.tag_v2[257])
                    if image.format == "TIFF"
                    else image.size
                )
        record.update(status="ready", size={"width": size[0], "height": size[1]})
        load_source(root, record, config)
    except (
        InputError,
        OSError,
        ValueError,
        SyntaxError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ) as error:
        record["status"] = "failed"
        record.pop("size", None)
        issues = [
            {
                "code": error.code
                if isinstance(error, InputError)
                else "IMAGE_DECODE_FAILED",
                "stage": "preprocessing",
                "severity": "error",
                "message": str(error) or "Image cannot be decoded safely",
                "refs": [{"type": "page", "id": page_id}],
            }
        ]
    record["revision_id"] = str(
        uuid5(
            NAMESPACE_URL,
            fingerprint([relative, record.get("sha256"), record["status"]]),
        )
    )
    return record, issues


def scan_directory(
    directory: Path, artifact_root: Path, config: dict, run_id: str
) -> ScannedInput:
    """Scan one folder; JSON/subdirectories are recorded, unsupported inputs refused."""
    validate_config(config)
    root = Path(artifact_root).resolve(strict=True)
    given = Path(directory)
    if given.is_symlink():
        raise ValueError("Input directory must not be a symlink")
    folder = given.resolve(strict=True)
    if not folder.is_dir() or not folder.is_relative_to(root):
        raise ValueError("Input directory must be within artifact root")
    files = []
    ignored = []
    for path in folder.iterdir():
        if path.is_symlink():
            raise ValueError(f"Symlink input refused: {path.name}")
        if path.is_dir():
            ignored.append(
                {"name": path.name, "reason": "subdirectory; scan is not recursive"}
            )
        elif path.suffix.lower() in IMAGE_SUFFIXES:
            files.append(path)
        elif path.suffix.lower() == ".json":
            ignored.append({"name": path.name, "reason": "metadata JSON"})
        else:
            raise ValueError(
                f"Unsupported input file: {path.name}; expected PNG/JPEG/TIFF or metadata JSON"
            )
    if not files:
        raise ValueError("No supported image files found in input directory")
    return _scan_files(folder, files, ignored, root, config, run_id)


def scan_image(
    path: Path, artifact_root: Path, config: dict, run_id: str
) -> ScannedInput:
    """Use the same decoder, identity and inventory rules for a single image."""
    validate_config(config)
    root = Path(artifact_root).resolve(strict=True)
    given = Path(path)
    if given.is_symlink():
        raise ValueError("Symlink input refused")
    path = given.resolve(strict=True)
    if (
        not path.is_relative_to(root)
        or not path.is_file()
        or path.suffix.lower() not in IMAGE_SUFFIXES
    ):
        raise ValueError("Expected a PNG/JPEG/TIFF image within artifact root")
    return _scan_files(path.parent, [path], [], root, config, run_id)


def _scan_files(folder, files, ignored, root, config, run_id):
    relative = folder.relative_to(root).as_posix()
    identity = str(uuid5(NAMESPACE_URL, "local-preprocessing:" + relative))
    bundle = {
        "schema_version": 2,
        "exam_id": "local-exam-" + identity,
        "submission_id": folder.name + "-" + identity,
        "run_id": run_id,
        "stage": "preprocessing",
        "input_snapshot_sha256": "0" * 64,
        "pages": [],
        "images": [],
        "stage_outcomes": [],
        **{
            key: []
            for key in (
                "formula_regions",
                "formula_predictions",
                "masks",
                "text_lines",
                "text_segments",
                "layouts",
                "revisions",
            )
        },
    }
    for index, path in enumerate(sorted(files, key=_natural_key), 1):
        page_id = "page-" + str(uuid5(NAMESPACE_URL, path.relative_to(root).as_posix()))
        image, issues = _source(root, path, page_id, config)
        bundle["pages"].append(
            {
                "page_id": page_id,
                "page_index": index,
                "status": "failed" if issues else "ok",
                "issues": issues,
            }
        )
        bundle["images"].append(image)
        for stage in STAGES:
            outcome = {
                "page_id": page_id,
                "stage": stage,
                "status": "not_run",
                "issues": [],
            }
            if stage == "preprocessing" and issues:
                outcome.update(
                    status="failed", config_sha256=fingerprint(config), issues=issues
                )
            bundle["stage_outcomes"].append(outcome)
    bundle["input_snapshot_sha256"] = fingerprint(
        {
            "version": 1,
            "config": config,
            "images": bundle["images"],
            "pages": [[p["page_id"], p["page_index"]] for p in bundle["pages"]],
        }
    )
    validate_bundle(bundle)
    inventory = {
        "version": 1,
        "input_directory": relative,
        "recursive": False,
        "ordering": "natural filename",
        "files": [
            {
                "page_id": image["page_id"],
                "path": image["path"],
                "status": image["status"],
            }
            for image in bundle["images"]
        ],
        "ignored": sorted(ignored, key=lambda e: e["name"]),
    }
    return ScannedInput(bundle, inventory)
