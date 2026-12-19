"""CPU-only pipeline used by real supervisor/worker integration tests."""
import hashlib
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import sys
import time

from src.ocr_pipeline.errors import PipelineError
from src.ocr_server.pipeline_worker import serve

CHANNEL = None


class FakePipeline:
    def __init__(self, config):
        self.config = config
        self.calls = 0
        self.root = Path(config['artifacts']['directory'])
        self.root.mkdir(parents=True, exist_ok=True)
        with (self.root / 'loads.jsonl').open('a') as stream:
            stream.write(json.dumps({'pid': os.getpid()}) + '\n')
        if config['hunyuan']['model_id'] == 'test-startup-hang':
            time.sleep(30)
        if config['hunyuan']['model_id'] == 'test-startup-error':
            raise ValueError('fake startup error')

        if self.config['hunyuan']['model_id'] in ('test-recovery-document','test-recovery-hang'):
            from src.ocr_pipeline import OCRPipeline
            from src.hunyuan_ocr.runtime import LocalHunyuanOCRClient
            client=LocalHunyuanOCRClient.__new__(LocalHunyuanOCRClient)
            client.config=self.config
            client.describe=lambda:{'mode':'synthetic','device':'cpu'}
            raw=r'[{"box":[0,0,400,100],"text":"Tiếng Việt $\futureMacro{x}$"}]'
            client.generate=lambda image:(raw if self.calls!=2 else 'broken JSON', {'truncated':False})
            self.real=OCRPipeline(self.config,hunyuan_client=client)

    def describe(self):
        if hasattr(self,'real'): return self.real.describe()
        return {'hunyuan': {'pid': os.getpid(), 'loads': 1, 'device': 'cpu',
                'secrets': {key: os.environ.get(key) for key in (
                    'OCR_API_KEY', 'DEEPSEEK_API_KEY', 'NGROK_AUTHTOKEN',
                    'PYTHONPATH', 'LD_PRELOAD')}}, 'svtr': {'enabled': False}}

    def health(self):
        return {'status': 'ready', 'activity': 'idle', 'degraded': False,
                'readiness': {'hunyuan': True, 'svtr': False}}

    def run(self, data, *, workspace_parent=None):
        self.calls += 1
        if hasattr(self,'real'):
            if self.calls==2 and self.config['hunyuan']['model_id']=='test-recovery-hang': time.sleep(30)
            return self.real.run(data,workspace_parent=workspace_parent)
        if data == b'crash':
            os._exit(7)
        if data == b'bad-frame':
            CHANNEL.sendall(struct.pack('!I', 0xffffffff))
            time.sleep(30)
        if data == b'stage-error':
            raise PipelineError('HUNYUAN_FAILED', 'fake model parse failed',
                                diagnostics={'reason': 'invalid_json'})
        if data == b'nan':
            return {'invalid': float('nan')}
        if data == b'hang-descendant':
            # A model helper may start a dedicated session, as SVTR does.
            descendant = subprocess.Popen(
                [sys.executable, '-c', 'import time; time.sleep(30)'],
                start_new_session=True)
            (self.root / 'descendant.pid').write_text(str(descendant.pid))
        if data in (b'hang', b'hang-workspace', b'hang-descendant'):
            if workspace_parent is not None:
                workspace = Path(workspace_parent)
                (workspace / 'fake-scratch').write_text('owned')
                (self.root / 'workspace.txt').write_text(str(workspace))
            (self.root / 'running').write_text(str(os.getpid()))
            time.sleep(30)
        return {'pid': os.getpid(), 'calls': self.calls,
                'digest': hashlib.sha256(data).hexdigest(), 'text': 'Tiếng Việt ∑'}

    def close(self):
        if hasattr(self,'real'): self.real.close()


if __name__ == '__main__':
    CHANNEL = socket.socket(fileno=int(sys.argv[-1]))
    serve(CHANNEL, factory=FakePipeline)
