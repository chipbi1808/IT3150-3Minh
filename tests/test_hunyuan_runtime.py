"""Baseline config and native BF16 selection, without weights or CUDA."""
import ast
import json
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.ocr_pipeline.config import load_config
from src.hunyuan_ocr.runtime import LocalHunyuanOCRClient


def fake_torch(native=False, emulated=True):
    return SimpleNamespace(
        float16='fp16', bfloat16='bf16', float32='fp32',
        cuda=SimpleNamespace(is_available=lambda: True, device=lambda _: nullcontext(),
            is_bf16_supported=lambda including_emulation=True: emulated if including_emulation else native,
            get_device_name=lambda _: 'T4', get_device_capability=lambda _: (7, 5)),
    )


def test_exact_successful_notebook_baseline():
    config = load_config()
    h = config['hunyuan']
    notebook = json.loads(Path('notebooks/Hunyoan.ipynb').read_text())
    tree = ast.parse(''.join(notebook['cells'][21]['source']))
    prompt = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
                  and any(isinstance(t, ast.Name) and t.id == 'INLINE_PROMPT_V2' for t in n.targets))
    assert h['prompt'] == prompt
    assert (h['max_pixels'], h['max_side'], h['max_new_tokens']) == (1048576, 1600, 4096)
    assert h['backend'] == 'pil' and h['use_cache'] is True
    assert h['do_sample'] is False and h['repetition_penalty'] == 1.08
    assert h['transformers_version'] == '5.13.0'
    assert 'attn_implementation' not in h
    assert load_config({'ocr': {'use_svtr': False}})['ocr']['use_svtr'] is False


@pytest.mark.parametrize('native,precision,expected', [(False,'auto','fp16'),(True,'auto','bf16'),(True,'fp16','fp16')])
def test_precision_excludes_emulation_and_allows_explicit_fp16(native, precision, expected):
    calls = []
    def loader(path, **kwargs):
        calls.append(kwargs)
        return SimpleNamespace(eval=lambda: SimpleNamespace(device='cuda:0', dtype=kwargs['dtype']))
    client = LocalHunyuanOCRClient(load_config({'hunyuan': {'precision': precision}}),
        torch_module=fake_torch(native), processor_loader=lambda *a, **kw: calls.append(kw), model_loader=loader)
    assert calls[0]['backend'] == 'pil'
    assert calls[1]['dtype'] == expected and calls[1]['device_map'] == 'auto'
    assert 'attn_implementation' not in calls[1]
    assert client.describe()['bf16_native'] is native
    assert client.describe()['precision'] == expected


def test_explicit_bf16_rejects_emulation_before_loading():
    with pytest.raises(ValueError, match='native'):
        LocalHunyuanOCRClient(load_config({'hunyuan': {'precision': 'bf16'}}), torch_module=fake_torch(),
            processor_loader=lambda *a, **kw: pytest.fail('must not load'), model_loader=None)


@pytest.mark.parametrize('value', [{'ocr':{'use_svtr':1}}, {'hunyuan':{'max_pixels':True}},
    {'hunyuan':{'precision':'magic'}}, {'hunyuan':{'backend':'fast'}}, {'typo':{}},
    {'server':{'max_bytes':0}}])
def test_invalid_config_rejected(value):
    with pytest.raises(ValueError): load_config(value)


def test_inference_resize_matches_notebook_without_touching_crop_image():
    from PIL import Image
    from src.hunyuan_ocr.runtime import resize_for_inference
    original = Image.new('RGB', (4000, 3000))
    resized = resize_for_inference(original, load_config()['hunyuan'])
    assert original.size == (4000, 3000)
    assert resized.size == (1182, 886)
    assert resized.width * resized.height <= 1048576
    assert resize_for_inference(Image.new('RGB',(10,20)), load_config()['hunyuan']).size == (10,20)
