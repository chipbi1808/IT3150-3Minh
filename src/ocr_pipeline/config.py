"""Validated, shared configuration; importing it never loads model runtimes."""
from copy import deepcopy
from pathlib import Path
import math

from src.contracts.io import read_json, ensure_json_value

PROMPT = '\n检测并识别图中的文字和数学公式。\n文字和公式必须分别输出坐标。\n行内公式也必须使用独立的边界框。\n不要将公式和文字合并到同一个边界框。\n\n按照阅读顺序输出JSON数组：\n[\n    {"box": [x1, y1, x2, y2], "text": "文字"},\n    {"box": [x1, y1, x2, y2], "text": "$数学公式$"}\n]\n\n坐标归一化到 [0, 1000]。\n'

DEFAULT_CONFIG = {
    "hunyuan": {"model_id": "tencent/HunyuanOCR", "model_path": None, "revision": None,
        "transformers_version": "5.13.0", "backend": "pil", "device": "cuda", "precision": "auto",
        "max_pixels": 1048576, "max_side": 1600, "max_new_tokens": 4096,
        "do_sample": False, "repetition_penalty": 1.08, "use_cache": True, "prompt": PROMPT,
        "latex_escape_repair": "strict"},
    "svtr": {"model_path": "models/inference/svtr_viethtr", "device": "cpu", "python_executable": None},
    "ocr": {"use_svtr": True},
    "preprocessing": {},
    "server": {"max_bytes": 15 * 1024 * 1024, "max_pixels": 20_000_000,
               "startup_timeout":360, "job_timeout":480, "cleanup_timeout":5},
    "artifacts": {"keep": False, "directory": "outputs/ocr_pipeline"},
}


def load_config(value=None):
    if isinstance(value, (str, Path)):
        value = read_json(Path(value))
    value = {} if value is None else value
    ensure_json_value(value)
    if not isinstance(value, dict):
        raise ValueError("Config must be an object")
    config = deepcopy(DEFAULT_CONFIG)
    for section, settings in value.items():
        if section not in config or not isinstance(settings, dict):
            raise ValueError(f"Invalid config section: {section}")
        if section != "preprocessing" and set(settings) - set(config[section]):
            raise ValueError(f"Unknown config field in {section}")
        config[section].update(settings)
    for key in ('startup_timeout','job_timeout','cleanup_timeout'):
        limit = config['server'][key]
        if type(limit) not in (int,float) or not math.isfinite(limit) or limit <= 0:
            raise ValueError('Server deadlines must be positive finite numbers')
    h = config["hunyuan"]
    for section, keys in [(h, ("max_pixels", "max_side", "max_new_tokens")),
                          (config["server"], ("max_bytes", "max_pixels"))]:
        if any(type(section[k]) is not int or section[k] < 1 for k in keys):
            raise ValueError("Limits must be positive integers")
    for section, key in [(h,"use_cache"),(h,"do_sample"),(config["ocr"],"use_svtr"),(config["artifacts"],"keep")]:
        if type(section[key]) is not bool:
            raise ValueError(f"{key} must be boolean")
    if (h["backend"] != "pil" or h["transformers_version"] != "5.13.0"
            or h["precision"] not in ("auto", "fp16", "bf16", "fp32")
            or h["latex_escape_repair"] not in ("strict", "guarded")):
        raise ValueError("Unsupported Hunyuan baseline/configuration")
    if (not isinstance(h["device"], str) or not (h["device"] == "cpu" or h["device"] == "cuda"
            or (h["device"].startswith("cuda:") and h["device"][5:].isdigit()))):
        raise ValueError("Unsupported Hunyuan device")
    for k in ("model_id", "prompt"):
        if not isinstance(h[k], str) or not h[k].strip():
            raise ValueError(f"Invalid {k}")
    for k in ("model_path", "revision"):
        if h[k] is not None and (not isinstance(h[k], str) or not h[k].strip()):
            raise ValueError(f"Invalid {k}")
    if type(h["repetition_penalty"]) not in (int, float) or not math.isfinite(h["repetition_penalty"]) or h["repetition_penalty"] <= 0:
        raise ValueError("Invalid repetition penalty")
    svtr_device = config["svtr"]["device"]
    python = config['svtr']['python_executable']
    if python is not None and (not isinstance(python, str) or not python.strip() or not Path(python).is_absolute()):
        raise ValueError('svtr.python_executable must be an absolute path or null')
    if not isinstance(svtr_device, str) or not (svtr_device in {"cpu", "gpu"}
            or (svtr_device.startswith("gpu:") and svtr_device[4:].isdigit())):
        raise ValueError("SVTR device must be cpu, gpu or gpu:<index>")
    for section, key in [(config["svtr"],"model_path"),(config["artifacts"],"directory")]:
        if not isinstance(section[key], str) or not section[key].strip():
            raise ValueError(f"Invalid {key}")
    return config
