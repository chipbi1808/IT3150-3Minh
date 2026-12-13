"""Real subprocess IPC; fake recognizer proves plumbing, never GPU compatibility."""
import hashlib
import os
import socket
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from src.svtr.worker_proxy import WorkerRecognizer, worker_environment
from src.svtr.worker_protocol import receive, send


STUB = r'''
import os, sys, socket, time, hashlib
from src.svtr.worker import serve
class Model:
    def __init__(self, path, *, device): self.device=device; self.calls=0
    def describe(self): return {'device':self.device, 'pid':os.getpid(), 'loads':1,
        'secret':os.environ.get('OCR_API_KEY'), 'pythonpath':os.environ.get('PYTHONPATH')}
    def recognize_bytes(self, data, *, input_path=None):
        if data==b'crash': os._exit(7)
        if data==b'hang': time.sleep(30)
        if data==b'malformed': return {'text':'missing required fields'}
        self.calls+=1
        return {'text':'Tiếng Việt ∑', 'status':[] if data==b'badtypes' else 'ok', 'confidence':0.9,
            'issues':[], 'elapsed_seconds':0.01, 'preprocessing':None,
            'model_input':None, 'digest':hashlib.sha256(data).hexdigest(),
            'calls':self.calls, 'path':input_path}
serve(socket.socket(fileno=int(sys.argv[-1])), factory=Model)
'''


@pytest.fixture
def worker(monkeypatch):
    original = subprocess.Popen
    def launch(command, **kwargs):
        return original([sys.executable, '-c', STUB, command[-1]], **kwargs)
    monkeypatch.setattr('src.svtr.worker_proxy.subprocess.Popen', launch)
    monkeypatch.setenv('OCR_API_KEY', 'must-not-reach-worker')
    monkeypatch.setenv('PYTHONPATH', '/bad/kernel/packages')
    active = WorkerRecognizer('model', python_executable=sys.executable, device='gpu:0', timeout=2)
    yield active
    active.close()


def test_bytes_unicode_load_once_and_idempotent_cleanup(worker, tmp_path):
    description = worker.describe()
    assert description['device']=='gpu:0' and description['loads']==1
    assert description['secret'] is None and description['pythonpath'] is None
    assert description['pid'] != os.getpid()
    data=b'\x00\xffexact crop bytes'
    a=worker.recognize_bytes(data, input_path=tmp_path/'pad.png')
    b=worker.recognize_bytes(data)
    assert a['text']=='Tiếng Việt ∑' and a['digest']==hashlib.sha256(data).hexdigest()
    assert a['path']==str(tmp_path/'pad.png') and b['calls']==2
    process=worker.process
    worker.close(); worker.close()
    assert process.poll() is not None
    with pytest.raises(RuntimeError, match='closed'):
        worker.recognize_bytes(data)


@pytest.mark.parametrize('data', [b'crash', b'hang', b'malformed', b'badtypes'])
def test_crash_timeout_kill_and_no_retry(worker, data):
    worker.timeout=0.15
    with pytest.raises(RuntimeError): worker.recognize_bytes(data)
    assert worker.process.poll() is not None
    with pytest.raises(RuntimeError, match='closed'): worker.recognize_bytes(b'other')


def test_invalid_worker_startup_is_reaped(tmp_path):
    with pytest.raises(RuntimeError):
        WorkerRecognizer('missing', python_executable=sys.executable, timeout=2)


def test_protocol_rejects_oversized_and_truncated_frames():
    a,b=socket.socketpair()
    try:
        b.sendall(struct.pack('!I', 0xffffffff))
        with pytest.raises(ValueError, match='size'): receive(a, 1)
    finally: a.close();b.close()
    a,b=socket.socketpair()
    try:
        b.sendall(struct.pack('!I', 20)+b'{}');b.close()
        with pytest.raises(EOFError):receive(a,1)
    finally:a.close();b.close()


def test_protocol_roundtrip_and_nonfinite_rejection():
    a,b=socket.socketpair()
    try:
        send(a, {'version':1,'text':'Việt'}, 1)
        assert receive(b,1)['text']=='Việt'
        with pytest.raises(ValueError): send(a, {'value':float('nan')},1)
    finally:a.close();b.close()


def test_environment_drops_secrets_and_foreign_loader_paths(monkeypatch):
    monkeypatch.setenv('LD_LIBRARY_PATH','/foreign/cudnn')
    monkeypatch.setenv('LD_PRELOAD','/foreign/lib.so')
    monkeypatch.setenv('NGROK_AUTHTOKEN','private')
    env=worker_environment(sys.executable)
    assert 'NGROK_AUTHTOKEN' not in env and 'LD_PRELOAD' not in env
    assert '/foreign' not in env.get('LD_LIBRARY_PATH','')
    assert env['PYTHONNOUSERSITE']=='1'


def test_colab_driver_remains_visible_after_sanitizing_loader_paths(tmp_path, monkeypatch):
    prefix = tmp_path/'svtr-gpu'
    runtime = prefix/'lib/python3.13/site-packages/nvidia/cuda_runtime/lib'
    paddle = prefix/'lib/python3.13/site-packages/paddle/libs'
    runtime.mkdir(parents=True)
    paddle.mkdir(parents=True)
    monkeypatch.setenv('LD_LIBRARY_PATH',
                       '/usr/lib64-nvidia:/kernel/cudnn:/usr/local/cuda/lib64/stubs')
    env = worker_environment(prefix/'bin/python')
    paths = env['LD_LIBRARY_PATH'].split(':')
    assert '/usr/lib64-nvidia' in paths
    assert paths.index(str(runtime)) < paths.index('/usr/lib64-nvidia')
    assert paths.index(str(paddle)) < paths.index('/usr/lib64-nvidia')
    assert '/kernel/cudnn' not in paths
    assert '/usr/local/cuda/lib64/stubs' not in paths


def test_dead_worker_health_and_single_explicit_recovery(worker):
    first = worker.process
    with pytest.raises(RuntimeError): worker.recognize_bytes(b'crash')
    assert not worker.available
    assert worker.recover() is True
    assert worker.available and worker.process.pid != first.pid
    assert worker.recognize_bytes(b'ok')['status'] == 'ok'
    with pytest.raises(RuntimeError): worker.recognize_bytes(b'crash')
    assert worker.recover() is False
    assert not worker.available
