"""Two OCR ablations; the Hunyuan baseline is identical in both."""
from pathlib import Path
from src.contracts.io import read_json
from .config import load_config


def preset_config(name, config=None):
    presets=read_json(Path(__file__).resolve().parents[2]/'examples/ocr_benchmark_presets.json')
    if name not in presets:
        raise ValueError('Supported OCR presets: base, base_svtr')
    result=load_config(config)
    result['ocr'].update(presets[name]['ocr'])
    return result
