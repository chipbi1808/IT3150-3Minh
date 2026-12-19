"""Real local processes prove deadlines and cleanup, without model downloads."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

import pytest

from src.ocr_pipeline.config import load_config
from src.ocr_pipeline.errors import PipelineError
from src.ocr_server.pipeline_process import PipelineProcess


def process_running(pid):
    try:
        # A reparented zombie cannot execute or hold the GPU slot.
        return Path(f'/proc/{pid}/stat').read_text().split(') ', 1)[1][0] != 'Z'
    except FileNotFoundError:
        return False


def wait_for(predicate, timeout=3):
    deadline = time.monotonic() + timeout
    while not predicate():
        if time.monotonic() >= deadline:
            raise AssertionError('Process state did not settle within its budget')
        time.sleep(.01)


@pytest.fixture
def config(tmp_path):
    return {'ocr': {'use_svtr': False},
            'server': {'startup_timeout': 3, 'job_timeout': .35, 'cleanup_timeout': 1},
            'artifacts': {'directory': str(tmp_path), 'keep': False}}


@pytest.fixture
def runner(config):
    active = PipelineProcess(config, worker_module='tests.fake_ocr_worker',
                             python_executable=sys.executable)
    yield active
    active.close()


def loads(config):
    return [json.loads(line) for line in
            (Path(config['artifacts']['directory']) / 'loads.jsonl').read_text().splitlines()]


def test_real_process_reuses_loaded_pipeline_and_preserves_bytes_unicode(runner, config):
    data = b'\x00\xfforiginal uploaded bytes'
    first = runner.run(data)
    second = runner.run(data)
    assert first['digest'] == hashlib.sha256(data).hexdigest()
    assert first['text'] == 'Tiếng Việt ∑'
    assert first['pid'] == second['pid'] != os.getpid()
    assert first['calls'] == 1 and second['calls'] == 2
    assert len(loads(config)) == 1


def test_child_environment_excludes_api_and_tunnel_secrets(config, monkeypatch):
    for name in ('OCR_API_KEY', 'DEEPSEEK_API_KEY', 'NGROK_AUTHTOKEN',
                 'PYTHONPATH', 'LD_PRELOAD'):
        monkeypatch.setenv(name, 'private-must-not-reach-child')
    active = PipelineProcess(config, worker_module='tests.fake_ocr_worker',
                             python_executable=sys.executable)
    try:
        assert all(value is None for value in
                   active.describe()['hunyuan']['secrets'].values())
    finally:
        active.close()


def test_close_reaps_process_and_is_idempotent(runner):
    process = runner.process
    runner.close()
    runner.close()
    assert process.poll() is not None
    assert runner.health()['status'] == 'not_ready'
    with pytest.raises(PipelineError) as error:
        runner.run(b'after-close')
    assert error.value.code == 'PIPELINE_UNAVAILABLE'


def test_stage_error_preserves_diagnostics_without_reloading_model(runner, config):
    process = runner.process
    with pytest.raises(PipelineError) as error:
        runner.run(b'stage-error')
    assert error.value.code == 'HUNYUAN_FAILED'
    assert error.value.diagnostics == {'reason': 'invalid_json'}
    assert runner.run(b'next-page')['pid'] == process.pid
    assert len(loads(config)) == 1


def test_corrupted_private_frame_fails_boundedly_and_reaps_worker(runner):
    process = runner.process
    start = time.monotonic()
    with pytest.raises(PipelineError) as error:
        runner.run(b'bad-frame')
    assert error.value.code == 'PIPELINE_FAILED'
    assert time.monotonic() - start < 5
    assert process.poll() is not None
    assert runner.run(b'next-page')['calls'] == 1


@pytest.mark.parametrize('data,code', [(b'hang', 'PIPELINE_TIMEOUT'),
                                      (b'crash', 'PIPELINE_FAILED')])
def test_failed_job_is_not_retried_old_child_reaped_before_single_reload(runner, config, data, code):
    first = runner.process
    start = time.monotonic()
    with pytest.raises(PipelineError) as error:
        runner.run(data)
    assert error.value.code == code
    assert time.monotonic() - start < 5
    assert first.poll() is not None
    result = runner.run(b'next-page')
    assert result['pid'] != first.pid
    # The failed image was not retried in the replacement process.
    assert result['calls'] == 1
    assert len(loads(config)) == 2
    second = runner.process
    with pytest.raises(PipelineError):
        runner.run(data)
    assert second.poll() is not None
    assert runner.health()['status'] == 'not_ready'
    with pytest.raises(PipelineError) as error:
        runner.run(b'third-page')
    assert error.value.code == 'PIPELINE_UNAVAILABLE'
    assert len(loads(config)) == 2


def test_health_is_responsive_while_real_child_hangs(runner, config):
    marker = Path(config['artifacts']['directory']) / 'running'
    with ThreadPoolExecutor() as pool:
        future = pool.submit(runner.run, b'hang')
        wait_for(marker.exists)
        start = time.monotonic()
        health = runner.health()
        assert time.monotonic() - start < .2
        assert health['activity'] == 'busy'
        with pytest.raises(PipelineError):
            future.result(timeout=5)


def test_deadline_cleans_only_owned_workspace(runner, config, tmp_path):
    unrelated = tmp_path / 'unrelated'
    unrelated.mkdir()
    (unrelated / 'keep.txt').write_text('keep')
    with pytest.raises(PipelineError) as error:
        runner.run(b'hang-workspace')
    assert error.value.code == 'PIPELINE_TIMEOUT'
    owned = Path((tmp_path / 'workspace.txt').read_text())
    assert not owned.exists()
    assert (unrelated / 'keep.txt').read_text() == 'keep'


def test_deadline_terminates_owned_descendant_in_separate_session(runner, config, tmp_path):
    with pytest.raises(PipelineError):
        runner.run(b'hang-descendant')
    descendant = int((tmp_path / 'descendant.pid').read_text())
    try:
        wait_for(lambda: not process_running(descendant))
    finally:
        if process_running(descendant):
            os.kill(descendant, 9)


@pytest.mark.parametrize('model', ['test-startup-error', 'test-startup-hang'])
def test_startup_failure_or_timeout_reaps_child(config, model):
    config['hunyuan'] = {'model_id': model}
    config['server']['startup_timeout'] = .8
    started = time.monotonic()
    with pytest.raises((PipelineError, RuntimeError)):
        PipelineProcess(config, worker_module='tests.fake_ocr_worker',
                        python_executable=sys.executable)
    assert time.monotonic() - started < 4
    for record in loads(config):
        wait_for(lambda: not process_running(record['pid']))


@pytest.mark.parametrize('key', ['startup_timeout', 'job_timeout', 'cleanup_timeout'])
@pytest.mark.parametrize('value', [0, -1, True, float('inf'), float('nan'), '1'])
def test_process_deadline_configuration_rejects_invalid_budgets(key, value):
    with pytest.raises(ValueError):
        load_config({'server': {key: value}})


def test_default_deadline_budgets_match_documented_configuration():
    server = load_config()['server']
    assert [server[key] for key in ('startup_timeout', 'job_timeout', 'cleanup_timeout')] == [360, 480, 5]


def test_parent_import_does_not_load_gpu_frameworks():
    script = """
import sys
from src.ocr_server.pipeline_process import PipelineProcess
assert not any(key == 'torch' or key.startswith('torch.') or
               key == 'paddle' or key.startswith('paddle.') for key in sys.modules)
"""
    result = subprocess.run([sys.executable, '-c', script], capture_output=True,
                            text=True, timeout=5)
    assert result.returncode == 0, result.stderr


def test_worker_stops_when_owning_parent_dies(config, tmp_path):
    marker = tmp_path / 'parent-worker.pid'
    script = """
import json, os, pathlib, sys
from src.ocr_server.pipeline_process import PipelineProcess
runner = PipelineProcess(json.loads(sys.argv[1]), worker_module='tests.fake_ocr_worker',
                         python_executable=sys.executable)
pathlib.Path(sys.argv[2]).write_text(str(runner.process.pid))
os._exit(0)
"""
    parent = subprocess.Popen([sys.executable, '-c', script, json.dumps(config), str(marker)])
    try:
        assert parent.wait(timeout=6) == 0
        worker = int(marker.read_text())
        wait_for(lambda: not process_running(worker))
    finally:
        if parent.poll() is None:
            parent.kill()
            parent.wait()
        if marker.exists() and process_running(int(marker.read_text())):
            os.kill(int(marker.read_text()), 9)


def launch_modified_fake(monkeypatch, script):
    """Keep real IPC/worker/processes, change only the injected fake model."""
    original = subprocess.Popen
    def launch(command, **kwargs):
        if 'tests.fake_ocr_worker' in command:
            command = [sys.executable, '-c', script, command[-1]]
        return original(command, **kwargs)
    monkeypatch.setattr('src.ocr_server.pipeline_process.subprocess.Popen', launch)


def test_crashed_owner_cannot_leave_helper_alive_during_reload(config, tmp_path, monkeypatch):
    script = """
import json, os, pathlib, socket, subprocess, sys
from tests.fake_ocr_worker import FakePipeline
from src.ocr_server.pipeline_worker import serve
class Model(FakePipeline):
    def run(self, data, **kwargs):
        if data == b'crash-descendant':
            child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'],
                                     start_new_session=True)
            def start(pid):
                return pathlib.Path(f'/proc/{pid}/stat').read_text().rsplit(') ',1)[1].split()[19]
            record = {'owner': os.environ['OCR_PROCESS_OWNER'], 'pid': child.pid,
                      'start_time': start(child.pid), 'parent_pid': os.getpid(),
                      'parent_start_time': start(os.getpid())}
            with open(os.environ['OCR_PROCESS_REGISTRY_PATH'], 'a') as registry:
                registry.write(json.dumps(record) + '\\n')
                registry.flush()
                os.fsync(registry.fileno())
            (self.root / 'crash-helper.pid').write_text(str(child.pid))
            os._exit(7)
        return super().run(data, **kwargs)
serve(socket.socket(fileno=int(sys.argv[-1])), factory=Model)
"""
    launch_modified_fake(monkeypatch, script)
    active = PipelineProcess(config, worker_module='tests.fake_ocr_worker',
                             python_executable=sys.executable)
    helper = None
    try:
        with pytest.raises(PipelineError):
            active.run(b'crash-descendant')
        helper = int((tmp_path / 'crash-helper.pid').read_text())
        assert not process_running(helper), 'Recovery left the crashed model helper alive'
        assert len(loads(config)) == 2
    finally:
        active.close()
        if helper is not None and process_running(helper):
            os.kill(helper, 9)


def test_oom_stage_error_recycles_pipeline_instead_of_claiming_ready(config, monkeypatch):
    script = """
import socket, sys
from tests.fake_ocr_worker import FakePipeline
from src.ocr_pipeline.errors import PipelineError
from src.ocr_server.pipeline_worker import serve
class Model(FakePipeline):
    def run(self, data, **kwargs):
        if data == b'oom':
            # This is the envelope produced by OCRPipeline._run for CUDA OOM.
            raise PipelineError('OCR_STAGE_FAILED', 'OCR input/stage failed',
                                diagnostics={'error_type': 'OutOfMemoryError'})
        return super().run(data, **kwargs)
serve(socket.socket(fileno=int(sys.argv[-1])), factory=Model)
"""
    launch_modified_fake(monkeypatch, script)
    active = PipelineProcess(config, worker_module='tests.fake_ocr_worker',
                             python_executable=sys.executable)
    try:
        first = active.process
        with pytest.raises(PipelineError):
            active.run(b'oom')
        assert first.poll() is not None, 'OOM process must release its GPU allocations'
        assert active.run(b'next-page')['pid'] != first.pid
        assert len(loads(config)) == 2
    finally:
        active.close()


def test_unconfirmed_cleanup_retains_workspace_and_forbids_reload(runner, config, tmp_path, monkeypatch):
    stop = runner._stop
    monkeypatch.setattr(runner, '_stop', lambda: False)
    try:
        with pytest.raises(PipelineError):
            runner.run(b'hang-workspace')
        workspace = Path((tmp_path / 'workspace.txt').read_text())
        assert workspace.exists()
        assert len(loads(config)) == 1
        assert runner.health()['status'] == 'not_ready'
        with pytest.raises(PipelineError) as error:
            runner.run(b'next-page')
        assert error.value.code == 'PIPELINE_UNAVAILABLE'
        assert len(loads(config)) == 1
    finally:
        monkeypatch.setattr(runner, '_stop', stop)


def test_health_notices_idle_svtr_exit_before_next_image(config, tmp_path, monkeypatch):
    script = """
import json, os, pathlib, socket, subprocess, sys
from tests.fake_ocr_worker import FakePipeline
from src.ocr_server.pipeline_worker import serve
class Model(FakePipeline):
    def __init__(self, config):
        super().__init__(config)
        self.helper = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])
        def start(pid):
            return pathlib.Path(f'/proc/{pid}/stat').read_text().rsplit(') ',1)[1].split()[19]
        self.helper_start = start(self.helper.pid)
        record = {'owner': os.environ['OCR_PROCESS_OWNER'], 'pid': self.helper.pid,
                  'start_time': self.helper_start, 'parent_pid': os.getpid(),
                  'parent_start_time': start(os.getpid())}
        with open(os.environ['OCR_PROCESS_REGISTRY_PATH'], 'a') as registry:
            registry.write(json.dumps(record) + '\\n')
            registry.flush()
            os.fsync(registry.fileno())
        (self.root / 'idle-svtr.pid').write_text(str(self.helper.pid))
    def describe(self):
        result = super().describe()
        result['svtr'] = {'enabled': True, 'worker': {'pid': self.helper.pid,
                          'start_time': self.helper_start},
                          'available': self.helper.poll() is None}
        return result
    def health(self):
        available = self.helper.poll() is None
        return {'status': 'ready', 'activity': 'idle', 'degraded': not available,
                'readiness': {'hunyuan': True, 'svtr': available}}
    def close(self):
        if self.helper.poll() is None:
            self.helper.kill()
        self.helper.wait()
serve(socket.socket(fileno=int(sys.argv[-1])), factory=Model)
"""
    launch_modified_fake(monkeypatch, script)
    active = PipelineProcess(config, worker_module='tests.fake_ocr_worker',
                             python_executable=sys.executable)
    try:
        assert active.health()['readiness']['svtr'] is True
        helper = int((tmp_path / 'idle-svtr.pid').read_text())
        os.kill(helper, 9)
        wait_for(lambda: not process_running(helper))
        state = active.health()
        assert state['status'] == 'ready'
        assert state['readiness']['svtr'] is False
        assert state['degraded'] is True
    finally:
        active.close()


def test_workspace_cleanup_failure_does_not_permanently_hold_inference_lock(runner, monkeypatch):
    cleanup = runner._cleanup_workspace
    def fail(_path):
        raise OSError('simulated output filesystem error')
    monkeypatch.setattr(runner, '_cleanup_workspace', fail)
    try:
        with pytest.raises((OSError, PipelineError)):
            runner.run(b'first-page')
        assert runner.health()['status'] == 'not_ready'
        with pytest.raises(PipelineError) as error:
            runner.run(b'next-page')
        assert error.value.code == 'PIPELINE_UNAVAILABLE'
    finally:
        monkeypatch.setattr(runner, '_cleanup_workspace', cleanup)


def test_workspace_creation_error_marks_service_unavailable(runner,monkeypatch):
    import src.ocr_server.pipeline_process as module
    def fail(*args,**kwargs): raise OSError('disk unavailable')
    monkeypatch.setattr(module.tempfile,'mkdtemp',fail)
    with pytest.raises(PipelineError) as error: runner.run(b'first')
    assert error.value.code=='PIPELINE_UNAVAILABLE'
    assert runner.health()['status']=='not_ready'


def test_cleanup_io_failure_is_unconfirmed_and_never_reloads(runner,config,monkeypatch):
    def fail(): raise OSError('cannot verify owned process')
    with monkeypatch.context() as patch:
        patch.setattr(runner,'_stop',fail)
        with pytest.raises(PipelineError) as error: runner.run(b'hang-workspace')
        assert error.value.code=='PIPELINE_UNAVAILABLE'
        assert len(loads(config))==1
        workspace=Path((Path(config['artifacts']['directory'])/'workspace.txt').read_text())
        assert workspace.exists()
        assert runner.health()['status']=='not_ready'
