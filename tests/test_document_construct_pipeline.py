"""Replay real JSON snapshots, including legacy SVTR, without images or models."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from src.contracts.io import read_json, write_json
from src.document_construct.__main__ import main
from src.document_construct.pipeline import run_construct
from src.document_construct.validation import validate_document
from tests.test_document_construct import line, page

FIXTURE = Path(__file__).parent / "fixtures/document_construct"
CAPTURES = read_json(FIXTURE / "captures.json")


@pytest.fixture
def snapshots(tmp_path):
    shutil.copytree(FIXTURE / "outputs", tmp_path / "outputs")
    return tmp_path


def document(root, report):
    return read_json(root / report["exports"]["document.json"]["path"])


def change_sidecar(root, manifest_path, mutate, *, index=0, enriched=True):
    manifest = read_json(root / manifest_path)
    entry = manifest["pages"][index]
    prefix = "ocr" if enriched and entry.get("ocr_path") else "sidecar"
    path = root / entry[f"{prefix}_path"]
    value = read_json(path)
    mutate(value)
    write_json(path, value)
    entry[f"{prefix}_sha256"] = sha256(path.read_bytes()).hexdigest()
    write_json(root / manifest_path, manifest)
    return value


def test_fixture_is_exact_real_metadata_without_images():
    for path, digest in CAPTURES["source_sha256"].items():
        assert sha256((FIXTURE / path).read_bytes()).hexdigest() == digest
    assert not list(FIXTURE.rglob("*.png"))


@pytest.mark.parametrize("capture,count,pending", [
    ("svtr_enriched", 19, 1), ("svtr_legacy", 19, 1),
    ("formula_mixed", 11, 0), ("multipage", 72, 0),
])
def test_real_json_only_runs_preserve_sources_and_publish_all_exports(snapshots, capture, count, pending):
    before = {p: p.read_bytes() for p in snapshots.rglob("*") if p.is_file()}
    manifest = CAPTURES["manifests"][capture]
    report = run_construct(manifest, snapshots, capture)
    doc = document(snapshots, report)
    assert report["export_completed"] and report["exit_code"] == 2
    assert report["is_complete"] and report["is_provisional"] and not report["is_fully_verified"]
    assert doc["verification_summary"] == {"total_lines": count, "verified": 0,
                                            "unverified": count - pending, "pending_review": pending}
    assert len(doc["pages"]) == (3 if capture == "multipage" else 1)
    content = validate_document(doc)
    for name, ref in report["exports"].items():
        data = (snapshots / ref["path"]).read_bytes()
        assert sha256(data).hexdigest() == ref["sha256"]
        if name != "document.json":
            assert data == content
    assert (snapshots / report["source"]["snapshot_path"]).read_bytes() == (snapshots / manifest).read_bytes()
    assert all(p.read_bytes() == data for p, data in before.items())
    assert doc["policy"]["image_bytes_checked"] is False


def test_legacy_and_enriched_exports_match(snapshots):
    reports = [run_construct(CAPTURES["manifests"][name], snapshots, name) for name in ("svtr_legacy", "svtr_enriched")]
    assert [document(snapshots, r)["verification_summary"] for r in reports][0] == reports[1]["verification_summary"]
    assert (snapshots / reports[0]["exports"]["document.txt"]["path"]).read_bytes() == (snapshots / reports[1]["exports"]["document.txt"]["path"]).read_bytes()


def test_all_unverified_with_no_review_still_exits_two(snapshots, capsys):
    code = main(["--input-manifest", CAPTURES["manifests"]["svtr_enriched"],
                 "--artifact-root", str(snapshots), "--run-id", "no-review", "--svtr-review-threshold", "0.9"])
    report = json.loads(capsys.readouterr().out)
    assert code == 2 and report["export_completed"] and report["is_complete"]
    assert report["verification_summary"] == {"total_lines": 19, "verified": 0, "unverified": 19, "pending_review": 0}


def test_missing_enriched_line_is_a_gap_without_filling_from_raw_ocr(snapshots):
    source = CAPTURES["manifests"]["svtr_enriched"]
    change_sidecar(snapshots, source, lambda p: p["lines"].pop(3))
    report = run_construct(source, snapshots, "missing-line")
    doc = document(snapshots, report)
    assert report["export_completed"] and report["exit_code"] == 1 and not report["is_complete"]
    assert doc["verification_summary"]["total_lines"] == 18
    assert any(g.get("reading_order") == 4 for g in doc["gaps"])
    assert all(l["reading_order"] != 4 for l in doc["pages"][0]["lines"])


def test_duplicate_enriched_line_quarantines_all_candidates(snapshots):
    source = CAPTURES["manifests"]["svtr_enriched"]
    change_sidecar(snapshots, source, lambda p: p["lines"].append(deepcopy(p["lines"][0])))
    report = run_construct(source, snapshots, "duplicate")
    doc = document(snapshots, report)
    assert len(doc["unresolved"]) == 2 and doc["verification_summary"]["total_lines"] == 18


def test_ambiguous_enriched_order_quarantines_lines_without_losing_page(snapshots):
    source = CAPTURES["manifests"]["svtr_enriched"]
    change_sidecar(snapshots, source, lambda p: p["lines"][1].update(reading_order=1))
    report = run_construct(source, snapshots, "duplicate-order")
    doc = document(snapshots, report)
    assert len(doc["unresolved"]) == 2 and doc["verification_summary"]["total_lines"] == 17
    assert not doc["is_complete"] and report["exit_code"] == 1


@pytest.mark.parametrize("failure", ["missing", "hash", "identity", "prediction", "geometry"])
def test_bad_page_isolated_and_never_constructed_from_invalid_bytes(snapshots, failure):
    source = CAPTURES["manifests"]["svtr_enriched"]
    manifest = read_json(snapshots / source)
    path = snapshots / manifest["pages"][0]["ocr_path"]
    if failure == "missing":
        path.unlink()
    elif failure == "hash":
        path.write_bytes(path.read_bytes() + b" ")
    elif failure == "identity":
        change_sidecar(snapshots, source, lambda p: p.update(page_id="wrong"))
    elif failure == "prediction":
        change_sidecar(snapshots, source, lambda p: p["lines"][0]["svtr"].update(text="tampered"))
    else:
        change_sidecar(snapshots, source, lambda p: p["lines"][0].update(bbox=[0, 0, 1, 1]))
    report = run_construct(source, snapshots, failure)
    assert report["export_completed"] and report["exit_code"] == 1 and not report["is_complete"]
    assert document(snapshots, report)["pages"][0]["lines"] == []


def test_bad_first_page_does_not_discard_later_pages(snapshots):
    source = CAPTURES["manifests"]["multipage"]
    manifest = read_json(snapshots / source)
    (snapshots / manifest["pages"][0]["sidecar_path"]).unlink()
    report = run_construct(source, snapshots, "partial")
    doc = document(snapshots, report)
    assert len(doc["pages"]) == 3 and not doc["pages"][0]["lines"]
    assert [len(p["lines"]) for p in doc["pages"]][1:] == [13, 32]
    assert report["exit_code"] == 1 and report["export_completed"]


def test_missing_last_page_detected_from_preprocessing_inventory(snapshots):
    source = CAPTURES["manifests"]["multipage"]
    manifest = read_json(snapshots / source)
    manifest["pages"].pop()
    write_json(snapshots / source, manifest)
    report = run_construct(source, snapshots, "missing-last-page")
    doc = document(snapshots, report)
    assert len(doc["pages"]) == 3 and not doc["pages"][2]["lines"]
    assert any(g.get("page_index") == 3 and g["kind"] == "page" for g in doc["gaps"])
    assert not report["is_complete"]


@pytest.mark.parametrize("mutation", [
    lambda m: m.update(stage="unknown"),
    lambda m: m.update(mode="crop"),
    lambda m: m.update(artifact_format_version=True),
    lambda m: m["pages"].append(deepcopy(m["pages"][0])),
    lambda m: m["pages"][0].update(sidecar_path="../escape"),
    lambda m: m["pages"][0].update(line_count=-1),
    lambda m: m.update(status="success"),
])
def test_bad_manifest_is_rejected_without_reserving_output(snapshots, mutation):
    source = CAPTURES["manifests"]["svtr_enriched"]
    manifest = read_json(snapshots / source)
    mutation(manifest)
    write_json(snapshots / source, manifest)
    with pytest.raises(ValueError):
        run_construct(source, snapshots, "bad-manifest")
    assert not (snapshots / "outputs/document_construct/bad-manifest").exists()


def test_run_is_exclusive(snapshots):
    source = CAPTURES["manifests"]["svtr_enriched"]
    run_construct(source, snapshots, "exclusive")
    with pytest.raises(FileExistsError):
        run_construct(source, snapshots, "exclusive")


@pytest.mark.parametrize("name", ["document.md", "document.txt", "document.json", "manifest.json"])
def test_write_failure_never_publishes_completion(snapshots, monkeypatch, name):
    import src.document_construct.pipeline as pipeline

    original_bytes, original_json = pipeline.write_bytes_exclusive, pipeline.write_json_exclusive

    def write_bytes(path, content):
        if path.name == name:
            raise OSError("disk full")
        return original_bytes(path, content)

    def write_json_output(path, content):
        if path.name == name:
            raise OSError("disk full")
        return original_json(path, content)

    monkeypatch.setattr(pipeline, "write_bytes_exclusive", write_bytes)
    monkeypatch.setattr(pipeline, "write_json_exclusive", write_json_output)
    with pytest.raises(OSError, match="disk full"):
        run_construct(CAPTURES["manifests"]["svtr_enriched"], snapshots, "io-failure")
    run = snapshots / "outputs/document_construct/io-failure"
    assert (run / "failure.json").is_file() and not (run / "manifest.json").exists()


def test_cli_runs_without_network_images_env_or_model_runtime(snapshots):
    code = """
import importlib.abc
import sys
class Block(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'paddle', 'cv2', 'PIL', 'numpy', 'requests', 'dotenv', 'torch', 'sympy'} or fullname.startswith(('src.svtr', 'src.hunyuan_ocr', 'src.preprocessing')):
            raise AssertionError('Unexpected runtime import: ' + fullname)
sys.meta_path.insert(0, Block())
import socket
socket.socket = lambda *a, **k: (_ for _ in ()).throw(AssertionError('network'))
from src.document_construct.__main__ import main
raise SystemExit(main(sys.argv[1:]))
"""
    result = subprocess.run([sys.executable, "-c", code, "--input-manifest", CAPTURES["manifests"]["svtr_enriched"],
                             "--artifact-root", str(snapshots), "--run-id", "offline"], capture_output=True, text=True)
    assert result.returncode == 2, result.stderr
    assert json.loads(result.stdout)["export_completed"]


def test_cli_reports_input_errors_without_completion(snapshots, capsys):
    assert main(["--input-manifest", "missing/manifest.json", "--artifact-root", str(snapshots)]) == 1
    assert json.loads(capsys.readouterr().err)["export_completed"] is False


def synthetic_run(root, lines):
    """Explicitly synthetic metadata for confirmation and zero-content behavior."""
    folder = root / "synthetic"
    folder.mkdir()
    value = page(lines, run_id="ocr", artifact_format_version=1,
                 status="success" if lines else "no_content",
                 content_status="detected" if lines else "no_content", issues=[])
    write_json(folder / "ocr.json", value)
    entry = {"page_id": "p1", "page_index": 1, "line_count": len(lines),
             "status": value["status"], "content_status": value["content_status"],
             "sidecar_path": "synthetic/ocr.json", "sidecar_sha256": sha256((folder / "ocr.json").read_bytes()).hexdigest()}
    pre = {"artifact_format_version": 1, "run_id": "pre", "status": "success", "pages": [{
        "page_id": "p1", "page_index": 1, "status": "success",
        "sidecar_path": "synthetic/pre.json", "sidecar_sha256": "a" * 64,
    }]}
    write_json(folder / "preprocessing_manifest.json", pre)
    manifest = {"artifact_format_version": 1, "stage": "hunyuan_ocr", "run_id": "ocr", "status": "success",
                "pages": [entry], "preprocessing_run_id": "pre", "preprocessing_manifest_path": "synthetic/preprocessing_manifest.json",
                "preprocessing_manifest_sha256": sha256((folder / "preprocessing_manifest.json").read_bytes()).hexdigest()}
    write_json(folder / "manifest.json", manifest)
    return "synthetic/manifest.json"


@pytest.mark.parametrize("lines,fully_verified", [
    ([], False), ([line(status="reviewed", final_text="")], True),
    ([line(status="reviewed", final_content="đã xác nhận")], True),
])
def test_exit_zero_with_confirmed_or_explicit_zero_inventory(tmp_path, lines, fully_verified):
    source = synthetic_run(tmp_path, lines)
    report = run_construct(source, tmp_path, "confirmed")
    assert report["exit_code"] == 0 and report["export_completed"] and report["is_complete"]
    assert not report["is_provisional"] and report["is_fully_verified"] == fully_verified
    validate_document(document(tmp_path, report))


def test_confirmed_lines_do_not_clear_upstream_page_warnings(snapshots):
    source = CAPTURES["manifests"]["svtr_enriched"]

    def confirm(value):
        for record in value["lines"]:
            record.update(status="reviewed", final_text=record["svtr"]["text"])

    change_sidecar(snapshots, source, confirm)
    report = run_construct(source, snapshots, "confirmed-with-warnings")
    assert report["is_complete"] and report["is_fully_verified"] and not report["is_provisional"]
    assert report["exit_code"] == 2 and report["verification_summary"]["pending_review"] == 0


def test_missing_upstream_manifest_marks_inventory_uncertainty(snapshots):
    source = CAPTURES["manifests"]["svtr_enriched"]
    manifest = read_json(snapshots / source)
    (snapshots / manifest["source_classification"]["snapshot_path"]).unlink()
    report = run_construct(source, snapshots, "upstream-missing")
    assert report["exit_code"] == 1 and not report["is_complete"] and report["export_completed"]
    assert report["verification_summary"]["total_lines"] == 19
    assert any(g["kind"] == "source_inventory" for g in document(snapshots, report)["gaps"])


def test_changed_recognition_hash_is_not_hidden_by_enriched_ocr(snapshots):
    source = CAPTURES["manifests"]["svtr_enriched"]
    manifest = read_json(snapshots / source)
    path = snapshots / manifest["pages"][0]["sidecar_path"]
    path.write_bytes(path.read_bytes() + b" ")
    report = run_construct(source, snapshots, "recognition-hash")
    assert report["exit_code"] == 1 and not report["is_complete"]
    assert report["verification_summary"]["total_lines"] == 0


@pytest.mark.parametrize("run_id", ["../escape", "", "a/b", "a" * 81])
def test_invalid_run_id_rejected_without_output(snapshots, run_id):
    with pytest.raises(ValueError, match="run ID"):
        run_construct(CAPTURES["manifests"]["svtr_enriched"], snapshots, run_id)
    assert not (snapshots / "outputs/document_construct").exists()


def test_output_symlink_rejected(snapshots, tmp_path_factory):
    outside = tmp_path_factory.mktemp("outside")
    (snapshots / "outputs/document_construct").symlink_to(outside, target_is_directory=True)
    with pytest.raises(ValueError, match="symlink"):
        run_construct(CAPTURES["manifests"]["svtr_enriched"], snapshots, "escape")
    assert not list(outside.iterdir())
