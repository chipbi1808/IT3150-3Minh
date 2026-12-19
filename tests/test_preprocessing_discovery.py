"""Directory input prepares real image metadata and retains invalid uploads."""

from hashlib import sha256

import pytest
from PIL import Image

from src.contracts.validators import validate_bundle
from src.preprocessing.discovery import scan_directory
from tests.test_preprocessing import profile


def images(root):
    folder = root / "upload"
    folder.mkdir()
    for name in ("10.jpg", "2.jpg", "1.jpg"):
        image = Image.new("RGB", (32, 48), "white")
        image.putpixel((2, 3), (0, 0, 0))
        image.save(folder / name)
    return folder


def test_scan_natural_order_stable_ids_and_hashes(tmp_path):
    folder = images(tmp_path)
    (folder / "input_bundle.json").write_text("{}")
    first = scan_directory(folder, tmp_path, profile(), "first")
    second = scan_directory(folder, tmp_path, profile(), "second")
    validate_bundle(first.bundle)
    assert [i["path"].split("/")[-1] for i in first.bundle["images"]] == [
        "1.jpg",
        "2.jpg",
        "10.jpg",
    ]
    assert first.bundle["images"] == second.bundle["images"]
    assert (
        first.bundle["input_snapshot_sha256"] == second.bundle["input_snapshot_sha256"]
    )
    for image in first.bundle["images"]:
        assert (
            image["sha256"]
            == sha256((tmp_path / image["path"]).read_bytes()).hexdigest()
        )
        assert image["size"] == {"width": 32, "height": 48}
    assert first.inventory["ignored"] == [
        {"name": "input_bundle.json", "reason": "metadata JSON"}
    ]
    assert all(o["status"] == "not_run" for o in first.bundle["stage_outcomes"])


def test_inserting_an_earlier_page_does_not_renumber_existing_identities(tmp_path):
    folder = images(tmp_path)
    before = scan_directory(folder, tmp_path, profile(), "before")
    Image.new("RGB", (32, 48)).save(folder / "0.jpg")
    after = scan_directory(folder, tmp_path, profile(), "after")
    by_path = {i["path"]: i["image_id"] for i in after.bundle["images"]}
    assert all(by_path[i["path"]] == i["image_id"] for i in before.bundle["images"])
    assert (
        before.bundle["images"][0]["image_id"] == after.bundle["images"][1]["image_id"]
    )


def test_corrupt_image_is_failed_without_invented_dimensions(tmp_path):
    folder = images(tmp_path)
    (folder / "3.jpg").write_bytes(b"corrupt image")
    result = scan_directory(folder, tmp_path, profile(), "mixed")
    validate_bundle(result.bundle)
    failed = next(i for i in result.bundle["images"] if i["path"].endswith("/3.jpg"))
    assert failed["status"] == "failed" and "size" not in failed
    page = next(p for p in result.bundle["pages"] if p["page_id"] == failed["page_id"])
    assert page["issues"][0]["code"] == "IMAGE_DECODE_FAILED"


@pytest.mark.parametrize(
    "case", ["empty", "missing", "symlink", "unsupported", "outside"]
)
def test_scan_rejects_unsafe_or_unusable_input(tmp_path, case):
    folder = tmp_path / "upload"
    if case != "missing":
        folder.mkdir()
    if case == "symlink":
        source = tmp_path / "source.jpg"
        Image.new("RGB", (10, 10)).save(source)
        (folder / "1.jpg").symlink_to(source)
    elif case == "unsupported":
        (folder / "1.pdf").write_bytes(b"unsupported upload")
    elif case == "outside":
        folder = tmp_path.parent
    with pytest.raises((ValueError, OSError)):
        scan_directory(folder, tmp_path, profile(), "bad")


def test_nested_images_are_explicitly_reported_not_recursively_processed(tmp_path):
    folder = images(tmp_path)
    (folder / "nested").mkdir()
    Image.new("RGB", (10, 10)).save(folder / "nested" / "4.jpg")
    result = scan_directory(folder, tmp_path, profile(), "flat")
    assert len(result.bundle["pages"]) == 3
    assert {
        "name": "nested",
        "reason": "subdirectory; scan is not recursive",
    } in result.inventory["ignored"]


@pytest.mark.parametrize("case", ["bytes", "pixels", "frames"])
def test_invalid_upload_limits_and_frames_are_retained(tmp_path, case):
    folder = images(tmp_path)
    config = profile()
    if case == "bytes":
        config["max_bytes"] = 10
    elif case == "pixels":
        config["max_pixels"] = 10
    else:
        Image.new("RGB", (32, 48)).save(
            folder / "1.tiff", save_all=True, append_images=[Image.new("RGB", (32, 48))]
        )
    result = scan_directory(folder, tmp_path, config, "limits")
    validate_bundle(result.bundle)
    assert any(p["status"] == "failed" for p in result.bundle["pages"])
    assert all(
        "size" not in i for i in result.bundle["images"] if i["status"] == "failed"
    )
