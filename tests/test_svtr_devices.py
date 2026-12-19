"""Device/runtime selection does not change the retained SVTR export or CTC."""
import sys
from types import SimpleNamespace

import pytest
from src.ocr_pipeline.config import load_config
from src.svtr.model import SVTRRecognizer
from tests import test_svtr_bundle

bundles = test_svtr_bundle.bundles


def fake_paddle(monkeypatch, *, version='3.3.0', cuda=True):
    events = []
    class Config:
        def __init__(self, *paths):
            events.append(('paths', paths))
        def __getattr__(self, name):
            return lambda *args: events.append((name, args))
    predictor = SimpleNamespace(get_input_names=lambda:['images'], get_output_names=lambda:['output'])
    paddle = SimpleNamespace(__version__=version, is_compiled_with_cuda=lambda:cuda,
        device=SimpleNamespace(cuda=SimpleNamespace(device_count=lambda:1)),
        inference=SimpleNamespace(Config=Config, create_predictor=lambda config:predictor))
    monkeypatch.setitem(sys.modules, 'paddle', paddle)
    return events


def test_cpu_baseline_and_new_runtime_report_actual_versions(bundles, monkeypatch):
    source, _ = bundles
    events = fake_paddle(monkeypatch, version='3.0.0', cuda=False)
    recognizer = SVTRRecognizer(source)
    assert ('disable_gpu', ()) in events
    assert ('disable_mkldnn', ()) in events and ('switch_ir_optim', (False,)) in events
    assert recognizer.describe()['paddle']=='3.0.0' and recognizer.describe()['device']=='cpu'
    fake_paddle(monkeypatch, version='3.3.0', cuda=False)
    assert SVTRRecognizer(source).describe()['paddle']=='3.3.0'


def test_gpu_selection_is_independent_of_hunyuan_device(bundles, monkeypatch):
    source, _ = bundles
    events = fake_paddle(monkeypatch)
    recognizer = SVTRRecognizer(source, device='gpu:0')
    assert ('enable_use_gpu', (256,0)) in events
    assert ('disable_gpu', ()) not in events
    assert recognizer.describe()['device']=='gpu:0'
    config = load_config({'svtr':{'device':'gpu:0'},'hunyuan':{'device':'cpu'}})
    assert config['svtr']['device']=='gpu:0' and config['hunyuan']['device']=='cpu'


def test_cpu_paddle_build_cannot_silently_run_requested_gpu(bundles, monkeypatch):
    source, _ = bundles
    events = fake_paddle(monkeypatch, cuda=False)
    with pytest.raises(ValueError, match='CUDA'):
        SVTRRecognizer(source, device='gpu:0')
    assert not any(name=='enable_use_gpu' for name, _ in events)


@pytest.mark.parametrize('device',['gpu:-1','gpu:no','cuda','gpu:1:2'])
def test_invalid_svtr_device_is_rejected_before_loading(device):
    with pytest.raises(ValueError):
        SVTRRecognizer('missing',device=device)
    with pytest.raises(ValueError):
        load_config({'svtr':{'device':device}})
