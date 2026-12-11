"""Bundle integrity and decoder termination semantics without runtime models."""

from hashlib import sha256
import json

import pytest

from src.mfr import model


@pytest.mark.parametrize("text,tokens,status", [
    ("x^2", [1, 4, 2], "ok"),
    (" x^2 ", [1, 4], "uncertain"),
    ("", [1, 2], "empty_prediction"),
    (" \n", [1, 4], "empty_prediction"),
])
def test_decoder_retains_literal_output_and_no_fake_confidence(text, tokens, status):
    result = model.decode_formula(text, tokens, eos_token_id=2)
    assert result["text"] == text and result["confidence"] is None
    assert result["status"] == status
    assert bool(result["issues"]) == (status != "ok")


@pytest.mark.parametrize("limit", [True, 0, -1, 1025, 1.5])
def test_token_budget_is_checked_before_loading_model(limit):
    with pytest.raises(ValueError, match="max_new_tokens"):
        model.MFRRecognizer("missing", max_new_tokens=limit)


@pytest.mark.parametrize("failure", [None, "hash", "missing", "symlink"])
def test_bundle_hashes_are_required(tmp_path, monkeypatch, failure):
    directory = tmp_path / "model"
    directory.mkdir()
    path = directory / "weights.onnx"
    path.write_bytes(b"weights")
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"files": {"weights.onnx": sha256(b"weights").hexdigest()}}))
    monkeypatch.setattr(model, "BUNDLE_MANIFEST", manifest)
    if failure == "hash":
        path.write_bytes(b"broken")
    elif failure == "missing":
        path.unlink()
    elif failure == "symlink":
        outside = tmp_path / "outside"
        outside.write_bytes(b"weights")
        path.unlink()
        path.symlink_to(outside)
    if failure:
        with pytest.raises((ValueError, OSError)):
            model.inspect_bundle(directory)
    else:
        assert model.inspect_bundle(directory)["files"]["weights.onnx"] == sha256(b"weights").hexdigest()
