"""Startup failures cross real process boundaries without hiding their cause."""
import subprocess
import sys

import pytest

from src.ocr_pipeline.errors import PipelineError
from src.ocr_server.pipeline_process import PipelineProcess
from src.svtr.worker_proxy import WorkerRecognizer
from tests.test_ocr_server_process import (
    launch_modified_fake, loads, process_running, wait_for,
)


@pytest.fixture
def config(tmp_path):
    return {'ocr': {'use_svtr': False},
            'server': {'startup_timeout': 3, 'job_timeout': 1,
                       'cleanup_timeout': 1},
            'artifacts': {'directory': str(tmp_path), 'keep': False}}


def test_model_startup_error_preserves_reason_traceback_and_reaps_child(config):
    config['hunyuan'] = {'model_id': 'test-startup-error'}
    with pytest.raises(PipelineError) as error:
        PipelineProcess(config, worker_module='tests.fake_ocr_worker',
                        python_executable=sys.executable)

    # Diagnostic transport must not weaken the existing cleanup guarantee.
    for record in loads(config):
        wait_for(lambda: not process_running(record['pid']))
    assert 'ValueError' in str(error.value)
    assert 'fake startup error' in str(error.value)
    details = error.value.diagnostics['startup']
    assert details['error_type'] == 'ValueError'
    assert details['message'] == 'fake startup error'
    assert 'FakePipeline' in details['traceback'] or 'fake_ocr_worker.py' in details['traceback']


def test_pipeline_error_during_factory_startup_keeps_reason_without_dereferencing_none(config, monkeypatch):
    script = '''
import socket, sys
from tests.fake_ocr_worker import FakePipeline
from src.ocr_pipeline.errors import PipelineError
from src.ocr_server.pipeline_worker import serve
class Model(FakePipeline):
    def __init__(self, config):
        super().__init__(config)
        raise PipelineError('MODEL_CONFIG_INVALID', 'startup weights are missing',
                            diagnostics={'reason': 'missing_weights'})
serve(socket.socket(fileno=int(sys.argv[-1])), factory=Model)
'''
    launch_modified_fake(monkeypatch, script)
    with pytest.raises(PipelineError) as error:
        PipelineProcess(config, worker_module='tests.fake_ocr_worker',
                        python_executable=sys.executable)

    for record in loads(config):
        wait_for(lambda: not process_running(record['pid']))
    assert 'startup weights are missing' in str(error.value)
    assert error.value.diagnostics['startup']['error_type'] == 'PipelineError'
    assert error.value.diagnostics['reason'] == 'missing_weights'


FAILED_SVTR = '''
import socket, sys
from src.svtr.worker import serve
class Model:
    def __init__(self, *args, **kwargs):
        raise RuntimeError('libcuda.so.1: cannot open shared object file')
serve(socket.socket(fileno=int(sys.argv[-1])), factory=Model)
'''


def test_svtr_startup_keeps_native_loader_reason_and_reaps_child(monkeypatch):
    original = subprocess.Popen
    children = []

    def launch(command, **kwargs):
        process = original([sys.executable, '-c', FAILED_SVTR, command[-1]], **kwargs)
        children.append(process)
        return process

    monkeypatch.setattr('src.svtr.worker_proxy.subprocess.Popen', launch)
    with pytest.raises(RuntimeError) as error:
        WorkerRecognizer('model', python_executable=sys.executable, timeout=3)

    assert children and all(child.poll() is not None for child in children)
    assert 'RuntimeError' in str(error.value)
    assert 'libcuda.so.1' in str(error.value)
    assert 'cannot open shared object file' in str(error.value)


def test_nested_svtr_startup_reason_reaches_ocr_supervisor(config, monkeypatch):
    script = '''
import socket, subprocess, sys
from tests.fake_ocr_worker import FakePipeline
from src.ocr_server.pipeline_worker import serve
from src.svtr.worker_proxy import WorkerRecognizer
original = subprocess.Popen
def launch(command, **kwargs):
    return original([sys.executable, '-c', SVTR_SCRIPT, command[-1]], **kwargs)
subprocess.Popen = launch
class Model(FakePipeline):
    def __init__(self, config):
        super().__init__(config)
        WorkerRecognizer('model', python_executable=sys.executable, timeout=2)
serve(socket.socket(fileno=int(sys.argv[-1])), factory=Model)
'''
    launch_modified_fake(monkeypatch, 'SVTR_SCRIPT = ' + repr(FAILED_SVTR) + '\n' + script)
    with pytest.raises(PipelineError) as error:
        PipelineProcess(config, worker_module='tests.fake_ocr_worker',
                        python_executable=sys.executable)

    for record in loads(config):
        wait_for(lambda: not process_running(record['pid']))
    assert 'libcuda.so.1' in str(error.value)
    assert 'cannot open shared object file' in str(error.value)
    assert 'libcuda.so.1' in error.value.diagnostics['startup']['message']


def test_runtime_stage_error_does_not_echo_arbitrary_model_message(config):
    active = PipelineProcess(config, worker_module='tests.fake_ocr_worker',
                             python_executable=sys.executable)
    try:
        with pytest.raises(PipelineError) as error:
            active.run(b'stage-error')
        assert error.value.code == 'HUNYUAN_FAILED'
        assert error.value.diagnostics == {'reason': 'invalid_json'}
        assert 'fake model parse failed' not in str(error.value)
        assert 'startup' not in error.value.diagnostics
    finally:
        active.close()


def test_same_interpreter_ocr_child_preserves_foundation_library_search_path(config,tmp_path,monkeypatch):
    """A loader path used by the smoke must also work after supervision is enabled."""
    from pathlib import Path
    import os
    libc=next(Path(line.split()[-1]) for line in Path('/proc/self/maps').read_text().splitlines()
              if line.split()[-1].endswith('/libc.so.6'))
    directory=tmp_path/'foundation-libraries'
    directory.mkdir()
    (directory/'libocr_test_driver.so').symlink_to(libc)
    monkeypatch.setenv('LD_LIBRARY_PATH',str(directory))
    # Equivalent to the notebook smoke subprocess in the foundation environment.
    smoke=subprocess.run([sys.executable,'-c',"import ctypes; ctypes.CDLL('libocr_test_driver.so')"],
                         env=os.environ.copy(),capture_output=True,text=True,timeout=3)
    assert smoke.returncode==0,smoke.stderr
    script='''
import ctypes, socket, sys
from tests.fake_ocr_worker import FakePipeline
from src.ocr_server.pipeline_worker import serve
class Model(FakePipeline):
    def __init__(self, config):
        ctypes.CDLL('libocr_test_driver.so')
        super().__init__(config)
serve(socket.socket(fileno=int(sys.argv[-1])),factory=Model)
'''
    launch_modified_fake(monkeypatch,script)
    active=PipelineProcess(config,worker_module='tests.fake_ocr_worker',python_executable=sys.executable)
    try:
        assert active.run(b'next-page')['calls']==1
    finally:active.close()
