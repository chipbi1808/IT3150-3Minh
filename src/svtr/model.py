"""Checksum-verified Paddle Inference model and greedy CTC decoding."""

from hashlib import sha256
from pathlib import Path
from time import perf_counter

import numpy as np
from PIL import UnidentifiedImageError
from PIL.Image import DecompressionBombError as ImageDecompressionError

from src.contracts.io import read_json, resolve_path
from src.hunyuan_ocr.artifacts import save_image

from .preprocessing import MAX_PIXELS, PREPROCESSING, prepare_crop

DEFAULT_MODEL = Path(__file__).resolve().parents[2] / "models/inference/svtr_viethtr"


def file_hash(path):
    digest = sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def inspect_bundle(directory):
    """Validate the retained export contract, preserving its historical policy."""
    root = Path(directory).resolve(strict=True)
    manifest = read_json(root / "export_manifest.json")
    try:
        if (
            type(manifest["artifact_format_version"]) is not int
            or manifest["artifact_format_version"] != 1
            or manifest["model"] != "svtr"
            or manifest["ir"] != "pir"
            or manifest["dtype"] != "float32"
            or manifest["runtime"]["paddle"] != "3.0.0"
            or manifest["input"]["shape"] != [-1, 3, 48, 800]
            or manifest["output"]["shape"] != [-1, 200, 403]
            or manifest["output"]["semantics"] != "ctc_probabilities"
            or manifest["ctc"] != {
                "blank_id": 0, "use_space_char": True, "dictionary_entries": 401,
                "num_classes": 403, "space_ids": [402],
            }
            or manifest["preprocessing"] != {
                "color": "BGR", "shape": [3, 48, 800],
                "resize": "letterbox, squeeze if too wide",
                "normalization": "(x/255 - 0.5)/0.5",
            }
        ):
            raise ValueError("Unsupported SVTR export contract")
        required = {
            "inference.json", "inference.pdiparams", "dictionary.txt",
            "architecture.yml", "validation_inputs.npz", "dynamic_outputs.npz",
        }
        if not required.issubset(manifest["files"]):
            raise ValueError("Incomplete SVTR bundle")
        for name, digest in manifest["files"].items():
            if file_hash(resolve_path(root, name)) != digest:
                raise ValueError(f"SVTR bundle checksum mismatch: {name}")
        characters = (root / "dictionary.txt").read_text(encoding="utf-8").splitlines()
        if len(characters) != 401 or any(len(char) != 1 for char in characters):
            raise ValueError("Invalid SVTR dictionary")
    except (KeyError, TypeError, AttributeError) as error:
        raise ValueError("Incomplete SVTR export manifest") from error
    return manifest, [""] + characters + [" "]


def decode_probabilities(probabilities, vocabulary):
    values = np.asarray(probabilities)
    if (
        values.ndim != 3 or values.shape[0] < 1 or values.shape[1] < 1
        or values.shape[2] != len(vocabulary)
        or not np.isfinite(values).all() or (values < 0).any() or (values > 1).any()
        or not np.allclose(values.sum(axis=-1), 1, atol=1e-4, rtol=1e-4)
    ):
        raise ValueError("Expected finite normalized CTC probabilities [N,T,C]")
    results = []
    for row in values:
        path = row.argmax(axis=-1)
        keep = np.ones(len(path), dtype=bool)
        keep[1:] = path[1:] != path[:-1]
        keep &= path != 0
        text = "".join(vocabulary[int(index)] for index in path[keep])
        score = float(row[np.arange(len(path)), path][keep].mean()) if keep.any() else None
        results.append((text, score))
    return results


class SVTRRecognizer:
    def __init__(self, model_dir=DEFAULT_MODEL, *, max_pixels=MAX_PIXELS, device="cpu"):
        if not isinstance(device, str) or not (device in {"cpu", "gpu"}
                or (device.startswith("gpu:") and device[4:].isdigit())):
            raise ValueError("SVTR device must be cpu, gpu or gpu:<index>")
        device = "gpu:0" if device == "gpu" else device
        if type(max_pixels) is not int or max_pixels < 1:
            raise ValueError("max_pixels must be a positive integer")
        self.directory = Path(model_dir).resolve(strict=True)
        self.manifest, self.vocabulary = inspect_bundle(self.directory)
        import paddle

        # The export provenance stays 3.0.0. New 3.x runtimes must pass tensor
        # parity on the selected device before the Colab server is started.
        if paddle.__version__.split(".")[0] != "3":
            raise ValueError("SVTR requires a Paddle 3.x export runtime")
        self.runtime_version = paddle.__version__
        self.device = device
        if device != "cpu" and (not paddle.is_compiled_with_cuda()
                or int(device[4:]) >= paddle.device.cuda.device_count()):
            raise ValueError("SVTR GPU requires a CUDA Paddle build and an available GPU index")
        config = paddle.inference.Config(
            str(self.directory / "inference.json"),
            str(self.directory / "inference.pdiparams"),
        )
        if device == "cpu":
            config.disable_gpu()
            config.set_cpu_math_library_num_threads(1)
            config.disable_mkldnn()
        else:
            config.enable_use_gpu(256, int(device[4:]))
        config.switch_ir_optim(False)
        config.disable_glog_info()
        self.predictor = paddle.inference.create_predictor(config)
        self.input_name = self.manifest["input"]["name"]
        self.output_name = self.manifest["output"]["name"]
        if (self.predictor.get_input_names() != [self.input_name]
                or self.predictor.get_output_names() != [self.output_name]):
            raise ValueError("Predictor signature differs from export manifest")
        self.max_pixels = max_pixels

    def describe(self):
        return {
            "model": "svtr_viethtr_2stage_v1",
            "export_manifest_sha256": file_hash(self.directory / "export_manifest.json"),
            "files": self.manifest["files"],
            "paddle": self.runtime_version, "device": self.device, "batch_size": 1,
            "threads": 1 if self.device == "cpu" else None,
            "mkldnn": False, "ir_optim": False,
            "preprocessing": {**PREPROCESSING, "max_pixels": self.max_pixels},
        }

    def forward(self, tensor):
        if (tensor.dtype != np.float32 or tensor.ndim != 4 or tensor.shape[0] < 1
                or tensor.shape[1:] != (3, 48, 800) or not np.isfinite(tensor).all()):
            raise ValueError("Expected finite float32 [N,3,48,800]")
        handle = self.predictor.get_input_handle(self.input_name)
        handle.reshape(list(tensor.shape))
        handle.copy_from_cpu(np.ascontiguousarray(tensor))
        self.predictor.run()
        output = self.predictor.get_output_handle(self.output_name).copy_to_cpu()
        if output.shape != (len(tensor), 200, 403) or output.dtype != np.float32:
            raise ValueError("Unexpected SVTR output shape/dtype")
        decode_probabilities(output, self.vocabulary)
        return output

    def recognize(self, crop_path, *, input_path=None):
        try:
            data = Path(crop_path).read_bytes()
        except OSError as error:
            return self._failure(error, 0.0)
        return self.recognize_bytes(data, input_path=input_path)

    @staticmethod
    def _failure(error, elapsed):
        return {
            "text": None, "confidence": None, "status": "failed",
            "issues": [{"code": "SVTR_RECOGNITION_FAILED", "message": str(error)}],
            "elapsed_seconds": elapsed, "preprocessing": None, "model_input": None,
        }

    def recognize_bytes(self, data, *, input_path=None):
        start = perf_counter()
        try:
            tensor, padded, metadata = prepare_crop(data, self.max_pixels)
        except (OSError, ValueError, UnidentifiedImageError, ImageDecompressionError) as error:
            return self._failure(error, perf_counter() - start)
        model_input = None
        # Persisting artifacts is IO, not an inference error: let the stage abort
        # without a completion manifest if this write fails.
        if any(metadata["vertical_padding_top_bottom"]) and input_path is not None:
            model_input = {"path": str(input_path), "sha256": save_image(Path(input_path), padded)}
        try:
            text, confidence = decode_probabilities(self.forward(tensor), self.vocabulary)[0]
            visible = bool(text.strip())
            result = {
                "text": text, "confidence": confidence if visible else None,
                "status": "ok" if visible else "empty_prediction",
                "issues": [] if visible else [{"code": "EMPTY_CTC_OUTPUT", "message": "No visible text decoded"}],
            }
        except (ValueError, RuntimeError) as error:
            result = self._failure(error, 0.0)
        result.update(preprocessing=metadata, model_input=model_input,
                      elapsed_seconds=perf_counter() - start)
        return result
