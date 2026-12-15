import json

import pytest

from src import cli


@pytest.fixture(autouse=True)
def patch_kb(monkeypatch, kb):
    monkeypatch.setattr(cli, "_kb", lambda: kb)


def run(capsys, *argv):
    code = cli.main(list(argv))
    out, err = capsys.readouterr()
    return code, out, err


def test_full_flow(capsys, md_file, pptx_file):
    assert run(capsys, "kb", "create", "ml101")[0] == 0

    code, out, _ = run(capsys, "kb", "add", "ml101", str(md_file), str(pptx_file))
    assert code == 0
    assert out.count("added") == 2

    code, out, _ = run(capsys, "kb", "add", "ml101", str(md_file))
    assert code == 0 and "skipped" in out

    code, out, _ = run(capsys, "kb", "list", "ml101", "--json")
    docs = json.loads(out)
    assert {d["file_name"] for d in docs} == {"notes.md", "slides.pptx"}

    code, out, _ = run(capsys, "retrieve", "ml101", "overfitting regularization", "--top-k", "1")
    assert code == 0 and "notes.md" in out and "Overfitting" in out

    md_id = next(d["doc_id"] for d in docs if d["file_name"] == "notes.md")
    code, out, _ = run(capsys, "kb", "delete", "ml101", md_id)
    assert code == 0 and "deleted" in out

    code, out, _ = run(capsys, "kb", "collections")
    assert "ml101" in out

    assert run(capsys, "kb", "drop", "ml101")[0] == 2
    assert run(capsys, "kb", "drop", "ml101", "--yes")[0] == 0


def test_errors_exit_nonzero(capsys, tmp_path):
    code, _, err = run(capsys, "kb", "add", "missing", str(tmp_path))
    assert code == 1 and "does not exist" in err

    run(capsys, "kb", "create", "ml101")
    bad = tmp_path / "x.png"
    bad.write_bytes(b"\x89PNG")
    code, _, err = run(capsys, "kb", "add", "ml101", str(bad))
    assert code == 1 and "Unsupported" in err


def test_parse_command(capsys, pptx_file, tmp_path):
    out_file = tmp_path / "slides.md"
    code, out, _ = run(capsys, "parse", str(pptx_file), "--out", str(out_file))
    assert code == 0
    text = out_file.read_text(encoding="utf-8")
    assert "<!-- page 2 -->" in text and "PCA" in text


def test_grade_cli_rejects_traversal_exam_id_without_touching_sentinel(capsys, tmp_path):
    sentinel = tmp_path / "sentinel.txt"
    sentinel.write_bytes(b"preserve")
    exam = tmp_path / "unsafe.md"
    exam.write_text(
        "# Bài làm\n- exam_id: ../sentinel.txt\n- collection: ml101\n\n"
        "## Câu 1\n**Đề bài:** Q\n**Điểm tối đa:** 1\n**Bài làm:** A\n",
        encoding="utf-8",
    )

    code, _, err = run(capsys, "grade", "--exam", str(exam), "--out", str(tmp_path / "out"))
    assert code == 2 and "unsafe exam_id" in err
    assert sentinel.read_bytes() == b"preserve"
    assert not list((tmp_path / "out").glob("run-*"))
