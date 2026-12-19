"""Pinned local Pix2Text MFR ONNX adapter; inference receives image bytes only."""

from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

from PIL import Image

from src.contracts.io import read_json, resolve_path
from src.hunyuan_ocr.artifacts import save_image

from .preprocessing import MAX_PIXELS, PREPROCESSING, prepare_crop

DEFAULT_MODEL = Path(__file__).resolve().parents[2] / "models/mfr"
BUNDLE_MANIFEST = Path(__file__).with_name("bundle_manifest.json")
RUNTIME = {
    "transformers": "4.52.3", "optimum": "1.26.1",
    "onnxruntime": "1.23.2", "onnx": "1.18.0",
}


def file_hash(path):
    digest = sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def inspect_bundle(directory):
    root = Path(directory).resolve(strict=True)
    manifest = read_json(BUNDLE_MANIFEST)
    for name, expected in manifest["files"].items():
        if file_hash(resolve_path(root, name)) != expected:
            raise ValueError(f"MFR bundle checksum mismatch: {name}")
    return manifest


def check_token_budget(value):
    if type(value) is not int or not 1 <= value <= 1024:
        raise ValueError("max_new_tokens must be an integer in [1,1024]")


def decode_formula(text, tokens, *, eos_token_id):
    eos = eos_token_id if isinstance(eos_token_id, (list, tuple)) else [eos_token_id]
    status, issues = "ok", []
    if not text.strip():
        status = "empty_prediction"
        issues = [{"code": "MFR_EMPTY", "message": "Formula decoder returned no visible text"}]
    elif not tokens or tokens[-1] not in eos:
        status = "uncertain"
        issues = [{"code": "MFR_TOKEN_LIMIT", "message": "Generation ended without EOS; output may be truncated"}]
    return {"text": text, "confidence": None, "status": status, "issues": issues}


class MFRRecognizer:
    def __init__(self, model_dir=DEFAULT_MODEL, *, max_new_tokens=1024, max_pixels=MAX_PIXELS):
        check_token_budget(max_new_tokens)
        if type(max_pixels) is not int or max_pixels < 1:
            raise ValueError("max_pixels must be a positive integer")
        self.directory = Path(model_dir).resolve(strict=True)
        self.manifest = inspect_bundle(self.directory)
        for package, expected in RUNTIME.items():
            if version(package) != expected:
                raise ValueError(f"MFR requires {package}=={expected}")
        import onnxruntime as ort
        from optimum.onnxruntime import ORTModelForVision2Seq
        from transformers import TrOCRProcessor

        options = ort.SessionOptions()
        options.intra_op_num_threads = 1
        options.inter_op_num_threads = 1
        try:
            self.processor = TrOCRProcessor.from_pretrained(
                self.directory, local_files_only=True, use_fast=False,
            )
            self.model = ORTModelForVision2Seq.from_pretrained(
                self.directory, local_files_only=True, use_cache=False,
                provider="CPUExecutionProvider", session_options=options,
            )
        except Exception as error:
            raise RuntimeError(f"MFR backend initialization failed: {error}") from error
        self.max_new_tokens, self.max_pixels = max_new_tokens, max_pixels

    def describe(self):
        return {
            "model": self.manifest["model"], "revision": self.manifest["revision"],
            "bundle_manifest_sha256": file_hash(BUNDLE_MANIFEST),
            "files": self.manifest["files"],
            "runtime": {**RUNTIME, "torch": version("torch")},
            "device": "cpu", "batch_size": 1, "threads": 1,
            "generation": {"max_new_tokens": self.max_new_tokens, "num_beams": 1,
                           "do_sample": False, "use_cache": False},
            "preprocessing": {**PREPROCESSING, "max_pixels": self.max_pixels},
        }

    @staticmethod
    def _failure(error, elapsed):
        return {
            "text": None, "confidence": None, "status": "failed",
            "issues": [{"code": "MFR_RECOGNITION_FAILED", "message": str(error)}],
            "elapsed_seconds": elapsed, "preprocessing": None, "model_input": None,
        }

    def recognize(self, crop_path, *, input_path=None):
        try:
            data = Path(crop_path).read_bytes()
        except OSError as error:
            return self._failure(error, 0.0)
        return self.recognize_bytes(data, input_path=input_path)

    def recognize_bytes(self, data, *, input_path=None):
        start = perf_counter()
        try:
            padded, metadata = prepare_crop(data, self.max_pixels)
        except (OSError, ValueError, Image.DecompressionBombError) as error:
            return self._failure(error, perf_counter() - start)
        model_input = None
        # Artifact IO failures abort the stage; they are not model failures.
        if input_path is not None:
            model_input = {"path": str(input_path), "sha256": save_image(Path(input_path), padded)}
        try:
            import torch

            pixels = self.processor(images=padded, return_tensors="pt").pixel_values
            with torch.inference_mode():
                tokens = self.model.generate(
                    pixels, max_new_tokens=self.max_new_tokens, do_sample=False,
                    num_beams=1, use_cache=False,
                )
            text = self.processor.batch_decode(
                tokens, skip_special_tokens=True, clean_up_tokenization_spaces=False,
            )[0]
            result = decode_formula(text, tokens[0].tolist(), eos_token_id=self.model.generation_config.eos_token_id)
        except Exception as error:
            # ORT, Torch and processor errors have unrelated exception types.
            result = self._failure(error, 0.0)
        result.update(preprocessing=metadata, model_input=model_input, elapsed_seconds=perf_counter() - start)
        return result
