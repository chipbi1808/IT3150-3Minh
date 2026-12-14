"""Run-all startup orchestration: no interactive upload or real GPU required locally."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest
import requests
from PIL import Image

from tests.test_correction_notebooks import ocr_response


NOTEBOOK = Path('notebooks/ocr_colab_svtr_gpu_run_all.ipynb')
BASELINE = Path('notebooks/deploy_ocr_colab_svtr_gpu.ipynb')


def sources(path=NOTEBOOK):
    return [''.join(cell['source']) for cell in json.loads(path.read_text())['cells']]


def cell_with(marker):
    return next(s for s in sources() if marker in s)


def test_run_all_preserves_dependencies_and_gates_tunnel_without_prompts():
    notebook = json.loads(NOTEBOOK.read_text())
    cells, baseline = sources(), sources(BASELINE)
    for i, cell in enumerate(notebook['cells']):
        if cell['cell_type'] == 'code':
            compile(cells[i], f'run_all_cell_{i}', 'exec')
            assert cell['outputs'] == [] and cell['execution_count'] is None
            assert 'input(' not in cells[i] and 'files.upload(' not in cells[i]
    for marker in ('scripts.colab_dependencies', 'scripts.prepare_ocr_colab_weights'):
        assert next(s for s in cells if marker in s) == next(s for s in baseline if marker in s)
    smoke = next(i for i, s in enumerate(cells) if 'src.svtr.worker_smoke' in s)
    server = next(i for i, s in enumerate(cells) if 'src.ocr_server.app:create_app' in s)
    tunnel = next(i for i, s in enumerate(cells) if 'ngrok.connect(' in s)
    assert smoke < server < tunnel
    assert 'smoke.returncode == 0' in cells[smoke]
    assert 'SMOKES_PASSED' in cells[server]
    assert not any(c['cell_type'] == 'code' for c in notebook['cells'][tunnel + 1:])


@pytest.mark.parametrize('missing', ['OCR_API_KEY', 'NGROK_AUTHTOKEN'])
def test_missing_secret_fails_before_installing_or_loading_models(monkeypatch, missing):
    def secret(name):
        if name == missing:
            raise ValueError('secret missing')
        return 'private-test-value'
    monkeypatch.setitem(sys.modules, 'google.colab', SimpleNamespace(userdata=SimpleNamespace(get=secret)))
    monkeypatch.setenv('OCR_API_KEY', 'original-value')
    with pytest.raises(RuntimeError, match=missing):
        exec(compile(cell_with('def read_secret('), 'preflight', 'exec'), {'os': os})


@pytest.mark.parametrize('failure', [None, 'hunyuan', 'svtr'])
def test_synthetic_smokes_gate_startup_and_remove_input(tmp_path, failure):
    calls = []
    def run(command, **kwargs):
        calls.append(command)
        if 'src.hunyuan_ocr.smoke' in command:
            image = Path(command[command.index('--image') + 1])
            with Image.open(image) as sample:
                assert sample.format == 'PNG' and sample.width >= 800
            Path(command[command.index('--output') + 1]).write_text('{}')
            return SimpleNamespace(returncode=2 if failure == 'hunyuan' else 0)
        if failure == 'svtr':
            raise subprocess.CalledProcessError(1, command)
        Path(command[command.index('--report') + 1]).write_text('{}')
        return SimpleNamespace(returncode=0)
    namespace = {'Path': lambda p: tmp_path / Path(p).name, 'json': json, 'sys': sys,
                 'subprocess': SimpleNamespace(run=run), 'REPO': Path.cwd(),
                 'USE_SVTR': True, 'WORKER_PYTHON': '/isolated/bin/python',
                 'SVTR_DIR': tmp_path / 'svtr', 'SVTR_DEVICE': 'gpu:0',
                 'CONFIG_PATH': tmp_path / 'config.json'}
    source = cell_with('src.svtr.worker_smoke')
    if failure:
        with pytest.raises((AssertionError, subprocess.CalledProcessError)):
            exec(compile(source, 'smokes', 'exec'), namespace)
    else:
        exec(compile(source, 'smokes', 'exec'), namespace)
    assert namespace['SMOKES_PASSED'] is (failure is None)
    assert len(calls) == (1 if failure == 'hunyuan' else 2)
    assert not (tmp_path / 'ocr-demo-input.image').exists()


@pytest.mark.parametrize('failure', [None, 'health', 'inference', 'http'])
def test_tunnel_keeps_server_running_only_after_public_api_passes(monkeypatch, failure, capsys):
    stops, calls, connects = [], [], []
    def connect(*args, **kwargs):
        connects.append((args, kwargs))
        return SimpleNamespace(public_url=('http' if failure == 'http' else 'https') + '://test.ngrok.app')
    monkeypatch.setitem(sys.modules, 'pyngrok', SimpleNamespace(
        ngrok=SimpleNamespace(connect=connect),
        conf=SimpleNamespace(get_default=lambda: SimpleNamespace(auth_token=None))))
    def get(url, **kwargs):
        calls.append(('GET', url, kwargs))
        response = requests.Response()
        response.status_code = 503 if failure == 'health' else 200
        response._content = b'{"status":"ready","activity":"idle"}'
        return response
    def post(url, **kwargs):
        calls.append(('POST', url, kwargs))
        return ocr_response('test', status=502 if failure == 'inference' else 200)
    monkeypatch.setenv('OCR_API_KEY', 'private-ocr-secret')
    monkeypatch.setattr(requests, 'get', get)
    monkeypatch.setattr(requests, 'post', post)
    namespace = {'os': os, 'json': json, 'requests': requests, 'PORT': 8000,
                 'SAMPLE_BYTES': b'png', 'SAMPLE_MIME': 'image/png',
                 'NGROK_AUTHTOKEN': 'private-ngrok-secret', 'SMOKES_PASSED': True,
                 'stop_server': lambda: stops.append(True)}
    source = cell_with('ngrok.connect(')
    if failure:
        with pytest.raises((RuntimeError, AssertionError, requests.HTTPError)):
            exec(compile(source, 'tunnel', 'exec'), namespace)
        assert stops == [True]
    else:
        exec(compile(source, 'tunnel', 'exec'), namespace)
        assert not stops
        assert namespace['PUBLIC_URL'] == 'https://test.ngrok.app'
        post_call = next(row for row in calls if row[0] == 'POST')
        assert post_call[2]['headers']['Authorization'] == 'Bearer private-ocr-secret'
        assert post_call[2]['timeout'] == 600 and post_call[2]['allow_redirects'] is False
    assert connects[0][1]['bind_tls'] is True
    assert connects[0][1]['inspect'] is False
    text = capsys.readouterr().out
    if failure is None:
        assert 'HUNYUAN_OCR_API_URL=https://test.ngrok.app/ocr' in text
    assert 'private-ocr-secret' not in text and 'private-ngrok-secret' not in text


def test_stop_server_terminates_real_process_and_disconnects_own_tunnel():
    disconnected = []
    server = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])
    log = io.StringIO()
    namespace = {'subprocess': subprocess, 'server': server, 'server_log': log,
                 'tunnel': SimpleNamespace(public_url='https://owned.ngrok.app'),
                 'ngrok': SimpleNamespace(disconnect=disconnected.append)}
    try:
        exec(compile(cell_with('def stop_server('), 'cleanup', 'exec'), namespace)
        namespace['stop_server']()  # Idempotent; also runs before a new Run all.
        assert server.poll() is not None and log.closed
        assert disconnected == ['https://owned.ngrok.app']
    finally:
        if server.poll() is None:
            server.kill()
            server.wait(timeout=5)


def test_disconnect_failure_still_terminates_server_and_closes_log():
    def disconnect(url):
        raise RuntimeError('ngrok agent unavailable')
    server = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])
    log = io.StringIO()
    namespace = {'subprocess': subprocess, 'server': server, 'server_log': log,
                 'tunnel': SimpleNamespace(public_url='https://owned.ngrok.app'),
                 'ngrok': SimpleNamespace(disconnect=disconnect)}
    try:
        with pytest.raises(RuntimeError, match='ngrok agent unavailable'):
            exec(compile(cell_with('def stop_server('), 'cleanup', 'exec'), namespace)
        assert server.poll() is not None and log.closed
    finally:
        if server.poll() is None:
            server.kill()
            server.wait(timeout=5)


@pytest.mark.parametrize('startup', ['ready', 'exited', 'timeout'])
def test_server_startup_cleans_up_unless_health_is_ready(tmp_path, monkeypatch, startup):
    stops = []
    process = SimpleNamespace(poll=lambda: 1 if startup == 'exited' else None)
    def get(*args, **kwargs):
        response = requests.Response()
        response.status_code = 200 if startup == 'ready' else 503
        response._content = b'{"status":"ready"}'
        return response
    monkeypatch.setattr(requests, 'get', get)
    log = (tmp_path / 'server.log').open('w')
    def stop():
        stops.append(True)
        log.close()
    namespace = {'SMOKES_PASSED': True, 'sys': sys, 'os': os, 'REPO': Path.cwd(),
                 'subprocess': SimpleNamespace(Popen=lambda *a, **k: process, STDOUT=subprocess.STDOUT),
                 'open': lambda *a: log, 'time': SimpleNamespace(sleep=lambda n: None),
                 'stop_server': stop}
    try:
        if startup == 'ready':
            exec(compile(cell_with('src.ocr_server.app:create_app'), 'startup', 'exec'), namespace)
            assert not stops and not log.closed
        else:
            with pytest.raises((RuntimeError, TimeoutError)):
                exec(compile(cell_with('src.ocr_server.app:create_app'), 'startup', 'exec'), namespace)
            assert stops == [True] and log.closed
    finally:
        log.close()


def test_documented_local_request_preserves_response_bytes(tmp_path, monkeypatch):
    import re
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('HUNYUAN_OCR_API_URL', 'https://test.ngrok.app/ocr')
    monkeypatch.setenv('HUNYUAN_OCR_API_TOKEN', 'test-local-key')
    image = tmp_path / 'data/anh_1.png'
    image.parent.mkdir()
    Image.new('RGB', (10, 10), 'white').save(image)
    response = ocr_response('nguyên bản')
    def post(url, **kwargs):
        assert url == 'https://test.ngrok.app/ocr'
        assert kwargs['headers']['Authorization'] == 'Bearer test-local-key'
        assert kwargs['files']['image'][2] == 'image/png'
        assert kwargs['files']['image'][1].read() == image.read_bytes()
        return response
    monkeypatch.setattr(requests, 'post', post)
    source = ''.join(json.loads((Path(__file__).resolve().parents[1] / NOTEBOOK).read_text())['cells'][-1]['source'])
    example = re.search(r"<<'PYTHON'\n(.*?)\nPYTHON", source, re.S).group(1)
    exec(compile(example, 'local_request_example', 'exec'), {})
    assert (tmp_path / 'outputs/ocr-local-result.json').read_bytes() == response.content
