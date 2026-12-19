"""The CLI calls the same processing service and reports partial outcomes."""

import json
import subprocess
import sys
from pathlib import Path

import pytest

from src.contracts.io import write_json
from tests.test_preprocessing import profile
from tests.test_preprocessing_geometry import HINT
from tests.test_preprocessing_integration import make_bundle

ROOT = Path(__file__).resolve().parents[1]


def call(root, run="cli", *extra):
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "src.preprocessing",
            "--input-bundle",
            str(root / "input.json"),
            "--artifact-root",
            str(root),
            "--config",
            str(root / "config.json"),
            "--run-id",
            run,
            *extra,
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize(
    "confirmed,code,status", [(True, 0, "success"), (False, 2, "review_required")]
)
def test_cli_success_and_review(tmp_path, confirmed, code, status):
    write_json(tmp_path / "input.json", make_bundle(tmp_path))
    write_json(tmp_path / "config.json", profile())
    write_json(tmp_path / "hints.json", {"p1": HINT})
    result = call(
        tmp_path,
        "cli",
        *(["--orientation-hints", str(tmp_path / "hints.json")] if confirmed else []),
    )
    assert result.returncode == code, result.stderr
    assert json.loads(result.stdout)["status"] == status


def test_cli_failed_batch_and_invalid_config(tmp_path):
    bundle = make_bundle(tmp_path, 2)
    write_json(tmp_path / "input.json", bundle)
    write_json(tmp_path / "config.json", profile())
    (tmp_path / "p1.png").write_bytes(b"changed")
    result = call(tmp_path)
    assert result.returncode == 1 and json.loads(result.stdout)["status"] == "failed"
    bad = profile()
    bad["max_bytes"] = 0
    write_json(tmp_path / "config.json", bad)
    result = call(tmp_path, "invalid")
    assert result.returncode == 1 and json.loads(result.stderr)["status"] == "failed"
    assert not (tmp_path / "outputs/preprocessing/invalid").exists()


def test_cli_help():
    result = subprocess.run(
        [sys.executable, "-m", "src.preprocessing", "--help"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0 and "--orientation-hints" in result.stdout


def test_directory_mode_needs_only_input_dir_and_saves_scan_inventory(
    tmp_path, monkeypatch, capsys
):
    from src.contracts.io import read_json
    from src.contracts.validators import validate_bundle
    from src.preprocessing.__main__ import main

    folder = tmp_path / "upload"
    folder.mkdir()
    make_bundle(folder, 2)
    write_json(folder / "input_bundle.json", {"unrelated": "must not be used"})
    monkeypatch.chdir(tmp_path)
    code = main(["--input-dir", "upload"])
    report = json.loads(capsys.readouterr().out)
    assert code == 2 and report["status"] == "review_required"
    bundle = read_json(tmp_path / report["bundle_path"])
    validate_bundle(bundle)
    assert len(bundle["pages"]) == 2
    assert report["scan_path"].endswith("/scan.json")
    inventory = read_json(tmp_path / report["scan_path"])
    assert len(inventory["files"]) == 2
    assert inventory["ignored"] == [
        {"name": "input_bundle.json", "reason": "metadata JSON"}
    ]
    assert sorted(p.name for p in folder.iterdir()) == [
        "input_bundle.json",
        "p1.png",
        "p2.png",
    ]
    assert all(
        (tmp_path / i["path"]).is_file()
        for i in bundle["images"]
        if i["role"] == "normalized"
    )
    # Automatic run names allow another invocation without overwriting the first run.
    assert main(["--input-dir", "upload"]) == 2
    second = json.loads(capsys.readouterr().out)
    assert second["run_id"] != report["run_id"]


def test_directory_mode_corrupt_page_retains_decode_failure(tmp_path, capsys):
    from src.contracts.io import read_json
    from src.preprocessing.__main__ import main

    folder = tmp_path / "upload"
    folder.mkdir()
    make_bundle(folder, 1)
    (folder / "p2.jpg").write_bytes(b"corrupt")
    code = main(
        [
            "--input-dir",
            str(folder),
            "--artifact-root",
            str(tmp_path),
            "--run-id",
            "scan-corrupt",
        ]
    )
    report = json.loads(capsys.readouterr().out)
    assert code == 1 and [p["status"] for p in report["pages"]] == [
        "review_required",
        "failed",
    ]
    bundle = read_json(tmp_path / report["bundle_path"])
    assert bundle["pages"][1]["issues"][0]["code"] == "IMAGE_DECODE_FAILED"


def test_input_bundle_and_directory_are_mutually_exclusive(tmp_path):
    result = call(tmp_path, "conflict", "--input-dir", str(tmp_path))
    assert result.returncode == 2 and "not allowed" in result.stderr


@pytest.mark.parametrize("value", [None, [], 3, {"submission_id": []}])
def test_default_run_name_does_not_hide_invalid_bundle(tmp_path, capsys, value):
    from src.preprocessing.__main__ import main

    write_json(tmp_path / "bad.json", value)
    code = main(
        ["--input-bundle", str(tmp_path / "bad.json"), "--artifact-root", str(tmp_path)]
    )
    assert code == 1
    assert json.loads(capsys.readouterr().err)["status"] == "failed"
