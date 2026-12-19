"""Whole-exam batching, rollback and a reviewable CLI result without network."""

import json
from pathlib import Path
import subprocess
import sys

import pytest
import requests

from src.contracts.io import read_json
from src.llm_correction.client import CorrectionError
from src.llm_correction.pipeline import correct_exam, run_correction
from src.llm_correction.__main__ import main
from tests.test_llm_correction_inputs import make_exam


class SpellingClient:
    def __init__(self, fail_at=None, *, fatal=False, invalid=False):
        self.calls = []
        self.fail_at, self.fatal, self.invalid = fail_at, fatal, invalid
    def correct(self, records):
        self.calls.append(records)
        if len(self.calls) == self.fail_at:
            raise CorrectionError("AUTH_ERROR" if self.fatal else "HTTP_429", fatal=self.fatal)
        edits = [{"span_id": s["span_id"], "replacement": "diện"}
                 for r in records for s in r["spans"] if s["text"] == "diên"]
        return edits + ([{"span_id": "foreign", "replacement": "wrong"}] if self.invalid else [])


def test_multi_image_exam_corrects_text_without_changing_source_or_math(tmp_path):
    path = make_exam(tmp_path, ("Câu 1. Tính diên tích $x=2$.", "Tính diên tích $y=3$."))
    before = {p: p.read_bytes() for p in tmp_path.iterdir()}
    client = SpellingClient()
    doc = run_correction(path, tmp_path / "out/corrected.json", client=client)
    assert read_json(tmp_path / "out/corrected.json") == doc
    assert len(client.calls) == 2
    for page in doc["pages"]:
        line = page["lines"][0]
        assert line["content"] == line["original"].replace("diên", "diện")
        assert line["status"] == "corrected"
    assert all(p.read_bytes() == data for p, data in before.items())


@pytest.mark.parametrize("fatal", [False, True])
def test_failed_batch_rolls_back_and_auth_failure_stops_later_requests(tmp_path, fatal):
    path = make_exam(tmp_path, ("Tính diên tích.\nTính diên tích.\nTính diên tích.",))
    client = SpellingClient(fail_at=2, fatal=fatal)
    doc = correct_exam(path, client=client, max_batch_lines=1)
    lines = doc["pages"][0]["lines"]
    assert lines[0]["status"] == "corrected"
    assert lines[1]["status"] == "fallback" and lines[1]["content"] == lines[1]["original"]
    assert lines[2]["status"] == ("fallback" if fatal else "corrected")
    assert len(client.calls) == (2 if fatal else 3)


def test_bad_edits_roll_back_entire_batch(tmp_path):
    path = make_exam(tmp_path, ("Tính diên tích.\nTính diên tích.",))
    doc = correct_exam(path, client=SpellingClient(invalid=True))
    assert all(l["status"] == "fallback" and l["content"] == l["original"]
               for l in doc["pages"][0]["lines"])
    assert any(w["code"] == "INVALID_EDITS" for w in doc["warnings"])


def test_formula_only_and_empty_content_make_no_requests(tmp_path):
    path = make_exam(tmp_path, ("$x=2$\n", ""))
    client = SpellingClient()
    doc = correct_exam(path, client=client)
    assert not client.calls
    assert all(l["status"] == "skipped" for p in doc["pages"] for l in p["lines"])


def test_batch_limit_is_measured_on_serialized_payload_and_never_splits_a_word(tmp_path):
    path = make_exam(tmp_path, ("Tính diên tích.\nTính diên tích.\n" + "a" * 1000,))
    client = SpellingClient()
    doc = correct_exam(path, client=client, max_batch_chars=400)
    assert all(len(json.dumps({"lines": records}, ensure_ascii=False)) <= 400 for records in client.calls)
    last = doc["pages"][0]["lines"][-1]
    assert last["status"] == "skipped" and last["content"] == last["original"]
    assert any(w["code"] == "BATCH_LIMIT_EXCEEDED" for w in doc["warnings"])


@pytest.mark.parametrize("config", [{"max_batch_lines": 0}, {"max_batch_chars": True}])
def test_invalid_batch_config_fails_without_requests(tmp_path, config):
    client = SpellingClient()
    with pytest.raises(ValueError):
        correct_exam(make_exam(tmp_path), client=client, **config)
    assert not client.calls


def test_existing_output_and_io_failure_never_publish_or_call_again(tmp_path, monkeypatch):
    import src.contracts.io as io
    path = make_exam(tmp_path)
    output = tmp_path / "corrected.json"
    output.write_text("keep")
    client = SpellingClient()
    with pytest.raises(FileExistsError):
        run_correction(path, output, client=client)
    assert not client.calls and output.read_text() == "keep"
    output.unlink()
    def fail_link(*args, **kwargs):
        raise OSError("disk error")
    monkeypatch.setattr(io.os, "link", fail_link)
    with pytest.raises(OSError):
        run_correction(path, output, client=client)
    assert not output.exists() and not list(tmp_path.glob(".*.tmp"))


def test_cli_failure_does_not_leak_key_or_exam_text(tmp_path, monkeypatch, capsys):
    path = make_exam(tmp_path)
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    output = tmp_path / "corrected.json"
    assert main(["--input", str(path), "--output", str(output)]) == 1
    report = json.loads(capsys.readouterr().err)
    assert report["error"]["code"] == "CORRECTION_FAILED"
    assert not output.exists()


@pytest.mark.parametrize("env_key,env_model,cli_model", [
    (None, None, None),
    ("shell-test-key", "shell-test-model", None),
    ("shell-test-key", "shell-test-model", "cli-test-model"),
])
def test_cli_loads_local_dotenv_with_environment_and_model_precedence(
        tmp_path, monkeypatch, capsys, env_key, env_model, cli_model):
    path = make_exam(tmp_path)
    output = tmp_path / "corrected.json"
    (tmp_path / ".env").write_text(
        "DEEPSEEK_API_KEY=dotenv-test-${LITERAL}\nDEEPSEEK_MODEL=dotenv-test-model\n")
    monkeypatch.chdir(tmp_path)
    for key, value in (("DEEPSEEK_API_KEY", env_key), ("DEEPSEEK_MODEL", env_model)):
        if value is None:
            monkeypatch.setenv(key, "")
            monkeypatch.delenv(key)
        else:
            monkeypatch.setenv(key, value)
    # Register unset keys with monkeypatch before load_dotenv mutates the environment.
    calls = []
    def post(self, url, **kwargs):
        calls.append(kwargs)
        response = requests.Response()
        response.status_code = 200
        response._content_consumed = True
        response._content = json.dumps({"choices": [{"finish_reason": "stop", "message": {
            "role": "assistant", "content": json.dumps({"edits": []})}}]}).encode()
        return response
    monkeypatch.setattr(requests.Session, "post", post)
    args = ["--mode", "spans", "--input", str(path), "--output", str(output)]
    if cli_model:
        args += ["--model", cli_model]
    assert main(args) == 2
    assert output.is_file() and calls
    assert calls[0]["headers"]["Authorization"] == "Bearer " + (env_key or "dotenv-test-${LITERAL}")
    assert calls[0]["json"]["model"] == (cli_model or env_model or "dotenv-test-model")
    captured = capsys.readouterr()
    assert "dotenv-test-${LITERAL}" not in captured.out + captured.err
    assert "shell-test-key" not in captured.out + captured.err


def test_cli_does_not_search_parent_directories_for_dotenv(tmp_path, monkeypatch, capsys):
    path = make_exam(tmp_path)
    (tmp_path / ".env").write_text("DEEPSEEK_API_KEY=parent-test-key\n")
    working = tmp_path / "working"
    working.mkdir()
    monkeypatch.chdir(working)
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    output = tmp_path / "corrected.json"
    assert main(["--input", str(path), "--output", str(output)]) == 1
    assert not output.exists()
    captured = capsys.readouterr()
    assert "parent-test-key" not in captured.out + captured.err


def test_cli_subprocess_runs_real_pipeline_with_fake_http(tmp_path):
    path = make_exam(tmp_path)
    output = tmp_path / "corrected.json"
    # Patch only the HTTP boundary in a fresh interpreter. No public fake mode.
    script = '''
import json, sys, requests
from src.llm_correction.__main__ import main
def post(self, url, **kwargs):
    records=json.loads(kwargs['json']['messages'][1]['content'])['lines']
    edits=[{'span_id':s['span_id'],'replacement':'diện'} for r in records for s in r['spans'] if s['text']=='diên']
    r=requests.Response(); r.status_code=200; r._content_consumed=True
    r._content=json.dumps({'choices':[{'finish_reason':'stop','message':{'role':'assistant','content':json.dumps({'edits':edits})}}]}).encode()
    return r
requests.Session.post=post
raise SystemExit(main(sys.argv[1:]))
'''
    import os
    script = f"import sys; sys.path.insert(0, {str(Path(__file__).resolve().parents[1])!r})\n" + script
    result = subprocess.run([sys.executable, "-c", script, "--mode", "spans", "--input", str(path), "--output", str(output)],
                            env={**os.environ, "DEEPSEEK_API_KEY": "offline-test"},
                            cwd=tmp_path, capture_output=True, text=True)
    assert result.returncode == 2, result.stderr
    assert json.loads(result.stdout)["status"] == "review_required"
    assert "diện" in read_json(output)["pages"][0]["lines"][0]["content"]
