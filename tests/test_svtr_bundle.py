"""Bundle integrity and import provenance, using tiny local fixtures."""

from hashlib import sha256

import pytest

from src.contracts.io import read_json, write_json
from src.svtr.model import inspect_bundle
from src.svtr.prepare import import_bundle


@pytest.fixture
def bundles(tmp_path):
    source, training = tmp_path / "export", tmp_path / "training"
    source.mkdir()
    training.mkdir()
    contents = {
        "inference.json": b"graph", "inference.pdiparams": b"export weights",
        "architecture.yml": b"architecture", "validation_inputs.npz": b"inputs",
        "dynamic_outputs.npz": b"outputs",
        "dictionary.txt": ("\n".join(chr(0x1000 + i) for i in range(401)) + "\n").encode(),
    }
    for name, value in contents.items():
        (source / name).write_bytes(value)
    for name in ("dictionary.txt", "architecture.yml"):
        (training / name).write_bytes(contents[name])
    (training / "best_accuracy.pdparams").write_bytes(b"checkpoint")
    files = {
        kind: {"path": name, "sha256": sha256((training / name).read_bytes()).hexdigest()}
        for kind, name in {"weights": "best_accuracy.pdparams", "dictionary": "dictionary.txt", "architecture": "architecture.yml"}.items()
    }
    write_json(training / "model_manifest.json", {
        "algorithm": "SVTR", "paddle_version": "3.0.0", "paddleocr_commit": "pinned",
        "files": files,
    })
    manifest = {
        "artifact_format_version": 1, "model": "svtr", "ir": "pir", "dtype": "float32",
        "runtime": {"paddle": "3.0.0"},
        "input": {"name": "images", "shape": [-1, 3, 48, 800]},
        "output": {"name": "output", "shape": [-1, 200, 403], "semantics": "ctc_probabilities"},
        "ctc": {"blank_id": 0, "use_space_char": True, "dictionary_entries": 401, "num_classes": 403, "space_ids": [402]},
        "preprocessing": {"color": "BGR", "shape": [3, 48, 800], "resize": "letterbox, squeeze if too wide", "normalization": "(x/255 - 0.5)/0.5"},
        "source": {"paddleocr_revision": "pinned", "manifest_sha256": "a" * 64,
                   "files": {value["path"]: value["sha256"] for value in files.values()}},
        "files": {name: sha256(value).hexdigest() for name, value in contents.items()},
    }
    write_json(source / "export_manifest.json", manifest)
    write_json(source / "verification.json", {"status": "passed", "manifest_sha256": sha256((source / "export_manifest.json").read_bytes()).hexdigest()})
    return source, training


def test_import_preserves_export_and_records_digest_discrepancy(tmp_path, bundles):
    source, training = bundles
    destination = tmp_path / "imported"
    report = import_bundle(source, destination, training)
    assert report["source_files_match"] and not report["training_manifest_bytes_match"]
    assert (destination / "export_manifest.json").read_bytes() == (source / "export_manifest.json").read_bytes()
    assert (destination / "verification.json").read_bytes() == (source / "verification.json").read_bytes()
    _, vocabulary = inspect_bundle(destination)
    assert len(vocabulary) == 403 and vocabulary[0] == "" and vocabulary[402] == " "
    with pytest.raises(FileExistsError):
        import_bundle(source, destination, training)


@pytest.mark.parametrize("failure", ["weights", "dictionary", "architecture", "revision"])
def test_import_rejects_source_mismatch_before_creating_target(tmp_path, bundles, failure):
    source, training = bundles
    if failure == "revision":
        value = read_json(training / "model_manifest.json")
        value["paddleocr_commit"] = "other"
        write_json(training / "model_manifest.json", value)
    else:
        name = {"weights": "best_accuracy.pdparams", "dictionary": "dictionary.txt", "architecture": "architecture.yml"}[failure]
        (training / name).write_bytes(b"different")
    with pytest.raises(ValueError):
        import_bundle(source, tmp_path / "rejected", training)
    assert not (tmp_path / "rejected").exists()


def test_bundle_corruption_and_unsafe_path_rejected(bundles):
    source, _ = bundles
    value = read_json(source / "export_manifest.json")
    value["files"]["../outside"] = "a" * 64
    write_json(source / "export_manifest.json", value)
    with pytest.raises(ValueError):
        inspect_bundle(source)
    del value["files"]["../outside"]
    write_json(source / "export_manifest.json", value)
    (source / "dictionary.txt").write_text("wrong")
    with pytest.raises(ValueError, match="checksum"):
        inspect_bundle(source)


def test_import_refuses_symlink_destination_tree(tmp_path, bundles):
    source, training = bundles
    (tmp_path / "alias").symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(ValueError, match="symlink"):
        import_bundle(source, tmp_path / "alias/imported", training)
