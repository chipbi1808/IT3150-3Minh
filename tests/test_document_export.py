"""One Markdown per exam, with offline validation before atomic publication."""

from copy import deepcopy
import os
import subprocess
import sys

import pytest

from src.contracts.io import read_json, write_json
from src.document_export import export_document, render_markdown
from tests.test_llm_correction_inputs import make_exam
from tests.test_llm_correction_pipeline import SpellingClient
from src.llm_correction.pipeline import correct_exam


def corrected(root):
    path = make_exam(root, ("Câu 1. Tính diên tích $r=2$.\nNội dung tiếp", "theo của câu 1.\nCâu 2. Cho $x=1$."))
    return correct_exam(path, client=SpellingClient())


def test_two_images_yield_one_markdown_and_preserve_cross_page_question(tmp_path):
    doc = corrected(tmp_path)
    before = deepcopy(doc)
    expected = "Câu 1. Tính diện tích $r=2$.\nNội dung tiếp\n\ntheo của câu 1.\nCâu 2. Cho $x=1$.".encode()
    assert render_markdown(doc) == expected
    source = tmp_path / "corrected.json"
    write_json(source, doc)
    export_document(source, tmp_path / "output/document.md")
    assert (tmp_path / "output/document.md").read_bytes() == expected
    assert list((tmp_path / "output").glob("*.md")) == [tmp_path / "output/document.md"]
    assert doc == before and read_json(source) == doc


def test_explicit_order_is_used_even_if_arrays_are_shuffled(tmp_path):
    doc = corrected(tmp_path)
    expected = render_markdown(doc)
    doc["pages"].reverse()
    for page in doc["pages"]:
        page["lines"].reverse()
    assert render_markdown(doc) == expected


@pytest.mark.parametrize("new_content", ["Câu 1. Tính diện tích $r=3$.", "Câu 1. Tính diện tích $s=2$.",
                                         "Câu 1. Tính diện tích $r=2$!", "Câu 1.  Tính diện tích $r=2$."])
def test_edited_json_cannot_bypass_numeric_formula_or_layout_guards(tmp_path, new_content):
    doc = corrected(tmp_path)
    doc["pages"][0]["lines"][0]["content"] = new_content
    with pytest.raises(ValueError):
        render_markdown(doc)


def test_fallback_content_is_exported_and_repeated_text_is_not_deduplicated(tmp_path):
    path = make_exam(tmp_path, ("Tính diên tích.", "Tính diên tích."))
    doc = correct_exam(path, client=SpellingClient(fail_at=1, fatal=True))
    assert render_markdown(doc) == "Tính diên tích.\n\nTính diên tích.".encode()


def test_fallback_requires_warning_and_cannot_be_marked_success(tmp_path):
    doc = corrected(tmp_path)
    line = doc["pages"][0]["lines"][0]
    line.update(status="fallback", content=line["original"])
    with pytest.raises(ValueError):
        render_markdown(doc)


def test_no_overwrite_or_partial_markdown_on_io_failure(tmp_path, monkeypatch):
    import src.contracts.io as io
    source, target = tmp_path / "corrected.json", tmp_path / "document.md"
    write_json(source, corrected(tmp_path))
    target.write_bytes(b"original")
    with pytest.raises(FileExistsError):
        export_document(source, target)
    assert target.read_bytes() == b"original"
    target.unlink()
    def fail(*args, **kwargs):
        raise OSError("disk failure")
    monkeypatch.setattr(io.os, "link", fail)
    with pytest.raises(OSError):
        export_document(source, target)
    assert not target.exists() and not list(tmp_path.glob(".*.tmp"))


def test_atomic_byte_writer_preserves_arbitrary_utf8_and_refuses_existing_target(tmp_path):
    from src.contracts.io import write_bytes_exclusive
    target = tmp_path / "literal.md"
    content = "diện $x=2$\n\n".encode()
    write_bytes_exclusive(target, content)
    assert target.read_bytes() == content
    with pytest.raises(FileExistsError):
        write_bytes_exclusive(target, b"overwrite")
    assert target.read_bytes() == content


def test_renderer_subprocess_is_offline_and_needs_no_image_or_model_files(tmp_path):
    source, target = tmp_path / "corrected.json", tmp_path / "document.md"
    write_json(source, corrected(tmp_path))
    # Source refs intentionally disappear; the normalized JSON is self-contained.
    for path in tmp_path.glob("image-*.json"):
        path.unlink()
    script = '''
import sys
class BlockModels:
    def find_spec(self, fullname, *args):
        if fullname.split('.')[0] in {'torch','paddle','cv2','requests'}:
            raise RuntimeError('unexpected runtime dependency: '+fullname)
sys.meta_path.insert(0,BlockModels())
import socket
socket.socket=lambda *a,**k: (_ for _ in ()).throw(RuntimeError('network forbidden'))
from src.document_export.__main__ import main
raise SystemExit(main(sys.argv[1:]))
'''
    result = subprocess.run([sys.executable, "-c", script, "--input", str(source), "--output", str(target)],
                            env={**os.environ}, capture_output=True, text=True)
    assert result.returncode == 2, result.stderr
    assert "$r=2$" in target.read_text()
    again = subprocess.run([sys.executable, "-m", "src.document_export", "--input", str(source), "--output", str(target)],
                           capture_output=True, text=True)
    assert again.returncode == 1


def test_verified_source_and_empty_line_have_success_exit_zero(tmp_path, monkeypatch, capsys):
    from src.document_construct import construct_document
    from tests.test_document_construct import line, page
    from src.llm_correction.__main__ import main as correction_main
    from src.document_export.__main__ import main as export_main
    import requests
    import json
    doc = construct_document([page([line("$x=2$", status="reviewed", final_text="$x=2$", label="formula"),
                                    line("", order=2, status="reviewed", final_text="")])])
    write_json(tmp_path / "verified.json", doc)
    manifest = tmp_path / "exam.json"
    write_json(manifest, {"document_id": "verified", "pages": [
        {"page_index": 1, "source_json": "verified.json", "source_page_id": "p1"}]})
    def forbidden(*args, **kwargs):
        raise AssertionError("No editable words; network must not be called")
    monkeypatch.setattr(requests.Session, "post", forbidden)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "offline-test")
    output = tmp_path / "corrected.json"
    assert correction_main(["--mode", "spans", "--input", str(manifest), "--output", str(output)]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "ok"
    target = tmp_path / "document.md"
    assert export_main(["--input", str(output), "--output", str(target)]) == 0
    assert target.read_bytes() == b"$x=2$\n"
