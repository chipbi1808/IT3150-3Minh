"""One persistent OCR child with executable deadlines and bounded recovery (Linux)."""
import base64
from copy import deepcopy
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
from threading import Lock
from time import monotonic, sleep
from uuid import uuid4

from src.contracts.ipc import VERSION, receive, send
from src.contracts.io import loads_json
from src.contracts.startup import format_startup
from src.ocr_pipeline.config import load_config
from src.ocr_pipeline.errors import PipelineError

ROOT = Path(__file__).resolve().parents[2]


def _processes():
    records = {}
    for path in Path('/proc').glob('[0-9]*/stat'):
        try:
            fields = path.read_text().rsplit(') ',1)[1].split()
            records[int(path.parent.name)] = (int(fields[1]),fields[19],fields[0])
        except (OSError, ValueError, IndexError): pass
    return records


def _signal_owned(pid, start, sig):
    record = _processes().get(pid)
    if record and record[1] == start and record[2] != 'Z':
        try: os.kill(pid,sig)
        except ProcessLookupError: pass


class PipelineProcess:
    def __init__(self, config=None, *, worker_module='src.ocr_server.pipeline_worker', python_executable=sys.executable):
        self.config = load_config(config)
        self.config['artifacts']['keep'] = False
        self.worker_module = worker_module
        self.python = str(python_executable)
        self.process = None
        self._channel = None
        self._lock = Lock()
        self._identifier = 0
        self._reloaded = False
        self._closed = False
        self._cleanup_confirmed = True
        self._activity = 'recovering'
        self._models = {}
        self._model_health = {'readiness':{'hunyuan':False,'svtr':False},'degraded':False}
        self._owner = uuid4().hex
        self._root = Path(tempfile.mkdtemp(prefix='ocr-supervisor-')).resolve()
        (self._root/'.owner').write_text(self._owner)
        try: self._start()
        except (OSError, EOFError, ValueError):
            self.close()
            raise PipelineError('PIPELINE_UNAVAILABLE','OCR process startup failed or timed out') from None
        except BaseException:
            self.close()
            raise

    def _start(self):
        channel, child = socket.socketpair()
        self._channel = channel
        # Same interpreter/foundation as the Hunyuan smoke: keep the loader path
        # needed by Colab's CUDA driver. SVTR builds its own isolated loader path.
        # Do not inherit Python package injection, preload hooks or API secrets.
        env = {key:os.environ[key] for key in ('HOME','TMPDIR','LANG','LC_ALL','PATH',
               'CUDA_VISIBLE_DEVICES','NVIDIA_VISIBLE_DEVICES','NVIDIA_DRIVER_CAPABILITIES','LD_LIBRARY_PATH') if key in os.environ}
        self._registry=self._root/('children-'+uuid4().hex+'.jsonl')
        self._registry.touch()
        env.update(PYTHONNOUSERSITE='1', OCR_PROCESS_REGISTRY_PATH=str(self._registry), OCR_PROCESS_OWNER=self._owner)
        try:
            self.process = subprocess.Popen([self.python,'-m',self.worker_module,'--fd',str(child.fileno())],
                cwd=ROOT,env=env,pass_fds=(child.fileno(),),start_new_session=True,
                stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            self._start_time = _processes()[self.process.pid][1]
        finally: child.close()
        result = self._rpc('init',self.config['server']['startup_timeout'],config=self.config)
        self._models, self._model_health = result['models'],result['health']
        self._activity = 'idle'

    def _rpc(self, operation, timeout, **arguments):
        self._identifier += 1
        deadline = monotonic()+timeout
        send(self._channel,{'version':VERSION,'id':self._identifier,'op':operation,**arguments},timeout)
        response = receive(self._channel,max(0,deadline-monotonic()))
        if (response.get('version') != VERSION or type(response.get('id')) is not int
                or response['id'] != self._identifier or type(response.get('ok')) is not bool):
            raise ValueError('Invalid OCR response frame')
        if not response['ok']:
            error = response.get('error',{})
            if not isinstance(error,dict) or not isinstance(error.get('code'),str):
                raise ValueError('Invalid OCR error frame')
            if isinstance(response.get('health'),dict): self._model_health=response['health']
            if isinstance(response.get('models'),dict): self._models=response['models']
            diagnostics=error.get('diagnostics')
            message='OCR pipeline stage failed'
            if operation=='init':
                details=diagnostics.get('startup') if isinstance(diagnostics,dict) else None
                message='OCR process initialization failed:\n'+format_startup(details)
            raise PipelineError(error['code'],message,diagnostics=diagnostics)
        result = response.get('result')
        if not isinstance(result,dict) or not isinstance(result.get('models'),dict) or not isinstance(result.get('health'),dict):
            raise ValueError('Invalid OCR result frame')
        if operation=='run' and not isinstance(result.get('document'),dict):
            raise ValueError('Missing OCR document')
        return result

    def _registered_children(self, records):
        known={}
        # Registry belongs to this process generation and lives under our marker.
        if not hasattr(self,'_registry') or not self._registry.exists(): return known
        if self._registry.stat().st_size>64*1024: raise ValueError('Invalid child registry size')
        for line in self._registry.read_text().splitlines():
            entry=loads_json(line)
            if (isinstance(entry,dict) and entry.get('owner')==self._owner
                    and entry.get('parent_pid')==self.process.pid
                    and entry.get('parent_start_time')==self._start_time
                    and type(entry.get('pid')) is int and entry['pid'] not in (os.getpid(),self.process.pid)
                    and entry['pid'] in records and records[entry['pid']][2]!='Z'
                    and entry.get('start_time')==records[entry['pid']][1]):
                known[entry['pid']]=entry['start_time']
        return known

    def _stop(self):
        if self._channel is not None: self._channel.close(); self._channel=None
        process = self.process
        if process is None: return True
        deadline = monotonic()+self.config['server']['cleanup_timeout']
        records = _processes()
        known = self._registered_children(records)
        record = records.get(process.pid)
        if record and record[1] == self._start_time:
            known[process.pid]=record[1]
        if known:
            # Freeze registered owners first so they cannot create helpers during cleanup.
            for pid,start in known.items(): _signal_owned(pid,start,signal.SIGSTOP)
            while True:
                before = len(known)
                records = _processes()
                for pid,(parent,start,state) in records.items():
                    if parent in known and pid not in known:
                        known[pid]=start
                        _signal_owned(pid,start,signal.SIGSTOP)
                if len(known)==before: break
            for pid,start in known.items():
                _signal_owned(pid,start,signal.SIGTERM)
                _signal_owned(pid,start,signal.SIGCONT)
            grace = min(deadline,monotonic()+min(.25,self.config['server']['cleanup_timeout']/2))
            while monotonic()<grace:
                records=_processes()
                if all(pid not in records or records[pid][1]!=start or records[pid][2]=='Z' for pid,start in known.items()): break
                sleep(.01)
            for pid,start in known.items(): _signal_owned(pid,start,signal.SIGKILL)
        try: process.wait(timeout=max(.001,deadline-monotonic()))
        except subprocess.TimeoutExpired: return False
        while monotonic()<deadline:
            records=_processes()
            if all(pid not in records or records[pid][1]!=start or records[pid][2]=='Z' for pid,start in known.items()): return True
            sleep(.01)
        return False

    def _recover(self):
        self._activity='recovering'
        self._cleanup_confirmed=False
        try: stopped=self._stop()
        except (OSError,ValueError):
            self._activity='unavailable'; return
        self._cleanup_confirmed=stopped
        if not stopped or self._closed or self._reloaded:
            self._activity='unavailable'; return
        self._reloaded=True
        try: self._start()
        except (OSError, ValueError, EOFError, PipelineError):
            self._cleanup_confirmed=self._stop(); self._activity='unavailable'

    def _cleanup_workspace(self, path):
        # Only paths created here, never a path returned by the model/worker.
        if (path.parent != self._root or path.is_symlink() or not path.resolve().is_relative_to(self._root)
                or (path/'.owner').read_text() != self._owner
                or (self._root/'.owner').read_text()!=self._owner):
            raise RuntimeError('Refused unowned OCR workspace cleanup')
        shutil.rmtree(path)

    def run(self, data):
        if not self._lock.acquire(blocking=False):
            raise PipelineError('PIPELINE_BUSY','OCR is processing another image')
        workspace=None
        try:
            if self._closed or self._activity!='idle' or self.process.poll() is not None:
                raise PipelineError('PIPELINE_UNAVAILABLE','OCR models are unavailable')
            self._activity='busy'
            workspace=Path(tempfile.mkdtemp(prefix='job-',dir=self._root))
            (workspace/'.owner').write_text(self._owner)
            try:
                result=self._rpc('run',self.config['server']['job_timeout'],
                    data=base64.b64encode(data).decode('ascii'),workspace_parent=str(workspace))
                self._models,self._model_health=result['models'],result['health']
                self._activity='idle'
                return result['document']
            except PipelineError as error:
                fatal = error.code=='PIPELINE_FAILED' or error.diagnostics.get('error_type') in ('OutOfMemoryError','CudaError')
                if fatal: self._recover()
                else: self._activity='idle'
                raise
            except (OSError, EOFError, ValueError) as error:
                code='PIPELINE_TIMEOUT' if isinstance(error,TimeoutError) else 'PIPELINE_FAILED'
                self._recover()
                if not self._cleanup_confirmed: code='PIPELINE_UNAVAILABLE'
                raise PipelineError(code,'OCR execution stopped; image was not retried') from None
        except OSError:
            self._activity='unavailable'
            raise PipelineError('PIPELINE_UNAVAILABLE','OCR workspace could not be created') from None
        finally:
            try:
                if workspace is not None and self._activity!='busy' and self._cleanup_confirmed:
                    self._cleanup_workspace(workspace)
            except (OSError, ValueError, RuntimeError):
                self._activity='unavailable'
                raise PipelineError('PIPELINE_UNAVAILABLE','OCR workspace cleanup failed') from None
            finally:
                self._lock.release()

    def describe(self): return deepcopy(self._models)

    def health(self):
        activity=self._activity
        if self.process is not None and self.process.poll() is not None and activity=='idle':
            activity='unavailable'
        ready=activity in ('idle','busy') and not self._closed
        model_health=deepcopy(self._model_health)
        worker=self._models.get('svtr',{}).get('worker',{})
        pid=worker.get('pid')
        try: registered=self._registered_children(_processes())
        except (OSError,ValueError):
            self._activity=activity='unavailable'; ready=False; registered={}
        if type(pid) is int and pid not in registered:
            model_health['readiness']['svtr']=False
            model_health.update(degraded=True,reason_code='SVTR_UNAVAILABLE')
        return {**model_health, 'status':'ready' if ready else 'not_ready',
                'activity':activity,'readiness':{**model_health['readiness'],'hunyuan':ready}}

    def close(self):
        self._closed=True
        self._activity='unavailable'
        if self._stop() and self._root.exists():
            if (self._root/'.owner').read_text()==self._owner: shutil.rmtree(self._root)
