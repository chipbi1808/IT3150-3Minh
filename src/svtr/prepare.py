"""Import an existing SVTR export without rewriting its provenance."""

import argparse
import json
import shutil
import sys
from pathlib import Path

from src.contracts.io import read_json, resolve_path, write_json_exclusive

from .model import DEFAULT_MODEL, file_hash, inspect_bundle
from .pipeline import now

DEFAULT_TRAINING = DEFAULT_MODEL.parents[1] / "svtr_viethtr_bundle"


def import_bundle(source, destination=DEFAULT_MODEL, training_bundle=DEFAULT_TRAINING):
    source = Path(source).resolve(strict=True)
    destination = Path(destination).absolute()
    training = Path(training_bundle).resolve(strict=True)
    manifest, _ = inspect_bundle(source)
    current = read_json(training / "model_manifest.json")
    try:
        if (current["algorithm"] != "SVTR"
                or current["paddle_version"] != manifest["runtime"]["paddle"]
                or current["paddleocr_commit"] != manifest["source"]["paddleocr_revision"]):
            raise ValueError("Export runtime/source revision differs from training bundle")
        for kind in ("weights", "dictionary", "architecture"):
            record = current["files"][kind]
            if (file_hash(resolve_path(training, record["path"])) != record["sha256"]
                    or manifest["source"]["files"][record["path"]] != record["sha256"]):
                raise ValueError(f"Export/training source mismatch: {kind}")
        if (manifest["files"]["dictionary.txt"] != current["files"]["dictionary"]["sha256"]
                or manifest["files"]["architecture.yml"] != current["files"]["architecture"]["sha256"]):
            raise ValueError("Export dictionary/architecture differs from training bundle")
    except (KeyError, TypeError) as error:
        raise ValueError("Incomplete training/export provenance") from error
    # Never copy through a symlinked destination tree, even within the repo.
    if any(path.is_symlink() for path in (destination, *destination.parents)):
        raise ValueError("Destination tree must not contain symlinks")
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.mkdir()
    try:
        for name in manifest["files"]:
            target = resolve_path(destination, name)
            target.parent.mkdir(parents=True, exist_ok=True)
            with resolve_path(source, name).open("rb") as source_stream, target.open("xb") as target_stream:
                shutil.copyfileobj(source_stream, target_stream)
        historical = source / "verification.json"
        if historical.is_file():
            old = read_json(historical)
            if old.get("manifest_sha256") != file_hash(source / "export_manifest.json"):
                raise ValueError("Historical verification is not bound to this export")
            with (destination / "verification.json").open("xb") as stream:
                stream.write(historical.read_bytes())
        report = {
            "created_at": now(), "source_directory": str(source),
            "export_manifest_sha256": file_hash(source / "export_manifest.json"),
            "training_manifest_sha256": file_hash(training / "model_manifest.json"),
            "recorded_training_manifest_sha256": manifest["source"]["manifest_sha256"],
            "source_files_match": True,
            "training_manifest_bytes_match": (
                file_hash(training / "model_manifest.json") == manifest["source"]["manifest_sha256"]
            ),
            "note": "Historical source-manifest digest is retained. Checkpoint, dictionary, architecture and revision matched individually. Run local CPU verification next.",
        }
        write_json_exclusive(destination / "import_report.json", report)
        # Publish the original manifest only after files have been copied and checked.
        for name, expected in manifest["files"].items():
            if file_hash(resolve_path(destination, name)) != expected:
                raise ValueError(f"Imported file checksum mismatch: {name}")
        with (destination / "export_manifest.json").open("xb") as stream:
            stream.write((source / "export_manifest.json").read_bytes())
        return report
    except (OSError, ValueError) as error:
        write_json_exclusive(destination / "import_failure.json", {"error": str(error)})
        raise


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-bundle", type=Path, required=True)
    parser.add_argument("--model-dir", type=Path, default=DEFAULT_MODEL)
    parser.add_argument("--training-bundle", type=Path, default=DEFAULT_TRAINING)
    args = parser.parse_args(argv)
    try:
        report = import_bundle(args.source_bundle, args.model_dir, args.training_bundle)
    except (OSError, ValueError) as error:
        print(json.dumps({"status": "failed", "error": str(error)}), file=sys.stderr)
        return 1
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
