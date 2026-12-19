"""Recognizer adapter for a separately installed Python/Paddle process (Linux)."""
import base64
from copy import deepcopy
import os
from pathlib import Path
import signal
import socket
import subprocess
from threading import Lock
from time import monotonic

from .worker_protocol import VERSION, receive, send
from src.contracts.process_ownership import register_child
from src.contracts.startup import format_startup

ROOT = Path(__file__).resolve().parents[2]


def worker_environment(python_executable):
    # Deliberate allowlist: API/tunnel secrets and kernel loader paths stay out.
    env = {k: os.environ[k] for k in (
        'HOME', 'TMPDIR', 'LANG', 'LC_ALL', 'CUDA_VISIBLE_DEVICES',
        'NVIDIA_VISIBLE_DEVICES', 'NVIDIA_DRIVER_CAPABILITIES') if k in os.environ}
    prefix = Path(python_executable).absolute().parent.parent
    libraries = sorted(prefix.glob('lib/python*/site-packages/nvidia/*/lib'))
    libraries += sorted(prefix.glob('lib/python*/site-packages/paddle/libs'))
    # Colab exposes the host driver here, outside the worker's CUDA runtime.
    # https://github.com/pytorch/pytorch/issues/107960
    env.update(PATH=str(prefix/'bin') + ':/usr/bin:/bin', PYTHONNOUSERSITE='1',
               LD_LIBRARY_PATH=':'.join(map(str, libraries + [
                   Path('/usr/lib64-nvidia'), Path('/usr/local/nvidia/lib64'),
                   Path('/usr/lib/x86_64-linux-gnu')])))
    return env


class WorkerRecognizer:
    def __init__(self, model_dir, *, python_executable, device='cpu', timeout=180):
        if device not in {'cpu', 'gpu'} and not (
                isinstance(device, str) and device.startswith('gpu:') and device[4:].isdigit()):
            raise ValueError('SVTR device must be cpu, gpu or gpu:<index>')
        if not Path(python_executable).is_absolute() or not os.access(python_executable, os.X_OK):
            raise ValueError('Worker Python must be an absolute executable path')
        if timeout <= 0:
            raise ValueError('Worker timeout must be positive')
        self._settings = (model_dir, python_executable, device, timeout)
        self._recovery_used = False
        self.timeout = timeout
        self._lock = Lock()
        self._identifier = 0
        self.process = None
        self._channel, child = socket.socketpair()
        try:
            # Dedicated FD prevents Paddle/native stdout from corrupting responses.
            self.process = subprocess.Popen(
                [str(python_executable), '-m', 'src.svtr.worker', '--fd', str(child.fileno())],
                cwd=ROOT, env=worker_environment(python_executable),
                pass_fds=(child.fileno(),), start_new_session=True,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            register_child(self.process.pid)
            child.close()
            self._description = self._rpc('init', model_path=str(Path(model_dir).absolute()), device=device)
        except BaseException:
            child.close()
            self.close()
            raise

    def _rpc(self, operation, **arguments):
        with self._lock:
            if self._channel is None:
                raise RuntimeError('SVTR worker is closed')
            self._identifier += 1
            try:
                start = monotonic()
                send(self._channel, {'version': VERSION, 'id': self._identifier,
                     'op': operation, **arguments}, self.timeout)
                response = receive(self._channel, max(0, self.timeout - (monotonic() - start)))
                if (response.get('version') != VERSION or response.get('id') != self._identifier
                        or type(response.get('id')) is not int):
                    raise ValueError('Invalid or failed worker response')
                if response.get('ok') is not True:
                    if operation=='init' and response.get('ok') is False:
                        raise RuntimeError('SVTR worker initialization failed:\n'+format_startup(response.get('startup')))
                    raise ValueError('Invalid or failed worker response')
                if not isinstance(response.get('result'),dict):
                    raise ValueError('Invalid worker result')
                result = response['result']
                if operation == 'recognize':
                    required = {'text','confidence','status','issues','elapsed_seconds','preprocessing','model_input'}
                    if (not required.issubset(result) or not isinstance(result['status'], str)
                            or result['status'] not in {'ok','empty_prediction','failed'}
                            or not isinstance(result['issues'], list)
                            or (result['text'] is not None and not isinstance(result['text'], str))):
                        raise ValueError('Invalid recognition response')
                return result
            except (OSError, EOFError, ValueError) as error:
                self.close()
                raise RuntimeError(f'SVTR worker failed ({type(error).__name__})') from error

    @property
    def available(self):
        return self._channel is not None and self.process is not None and self.process.poll() is None

    def recover(self):
        """One same-config restart, called only between images by OCRPipeline."""
        if self.available: return True
        if self._recovery_used: return False
        self._recovery_used = True
        self.close()
        model_dir, python, device, timeout = self._settings
        try:
            self.__init__(model_dir, python_executable=python, device=device, timeout=timeout)
            self._recovery_used = True
            return True
        except (RuntimeError, OSError, ValueError):
            self._recovery_used = True
            return False

    def describe(self):
        return {**deepcopy(self._description), 'available':self.available}

    def recognize_bytes(self, data, *, input_path=None):
        return self._rpc('recognize', data=base64.b64encode(data).decode('ascii'),
                         input_path=str(input_path) if input_path is not None else None)

    def diagnostics(self):
        return self._rpc('diagnostics')

    def verify(self):
        return self._rpc('verify')

    def close(self):
        channel = getattr(self, '_channel', None)
        self._channel = None
        if channel is not None:
            channel.close()
        if self.process is not None:
            try:
                self.process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(self.process.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
                try:
                    self.process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    try:
                        os.killpg(self.process.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    self.process.wait(timeout=2)
