"""Real HTTP + persistent child + actual OCR stages, using synthetic generation."""
from contextlib import contextmanager
from pathlib import Path
import json
import socket
from threading import Thread
from time import monotonic, sleep

import requests
import uvicorn

from src.ocr_server.app import create_app
from src.ocr_server.pipeline_process import PipelineProcess
from src.llm_correction.capture import capture_exam_run
from src.llm_correction.inputs import load_exam
from tests.test_ocr_pipeline import image_bytes


@contextmanager
def api(tmp_path, monkeypatch, model_id):
    monkeypatch.setenv('OCR_API_KEY','integration-key')
    config={'hunyuan':{'model_id':model_id,'latex_escape_repair':'guarded'},
            'ocr':{'use_svtr':False}, 'artifacts':{'directory':str(tmp_path)},
            # The real synthetic stage pipeline can exceed one second on a cold
            # CPU run; leave room for normal pages while hang cases still exceed
            # this deadline by a wide margin.
            'server':{'startup_timeout':5,'job_timeout':5,'cleanup_timeout':1}}
    app=create_app(config,pipeline_factory=lambda config:PipelineProcess(config,worker_module='tests.fake_ocr_worker'))
    listener=socket.socket();listener.bind(('127.0.0.1',0));listener.listen()
    origin=f'http://127.0.0.1:{listener.getsockname()[1]}'
    server=uvicorn.Server(uvicorn.Config(app,log_level='error',lifespan='on'))
    thread=Thread(target=server.run,kwargs={'sockets':[listener]},daemon=True);thread.start()
    try:
        deadline=monotonic()+10
        while not server.started and thread.is_alive() and monotonic()<deadline:sleep(.01)
        assert server.started
        yield origin,app
    finally:
        server.should_exit=True;thread.join(timeout=10);listener.close()
        assert not thread.is_alive()


def test_partial_capture_then_resume_over_real_http_and_real_stage_pipeline(tmp_path,monkeypatch):
    with api(tmp_path/'worker',monkeypatch,'test-recovery-document') as (origin,app):
        images={name:image_bytes() for name in ('one.png','two.png','three.png')}
        kwargs=dict(document_id='exam',base_url=origin,api_key='integration-key',output_dir=tmp_path/'exam')
        first=capture_exam_run(images,list(images),**kwargs)
        assert first['status']=='partial' and first['counts']['succeeded']==2
        first_bytes=(tmp_path/'exam/ocr/page-0001.json').read_bytes()
        process=app.state.pipeline.process
        resumed=capture_exam_run(images,list(images),resume=True,retry_failed=True,**kwargs)
        assert resumed['status']=='complete'
        assert len(load_exam(resumed['manifest_path'])['pages'])==3
        assert (tmp_path/'exam/ocr/page-0001.json').read_bytes()==first_bytes
        assert app.state.pipeline.process.pid==process.pid
        page=json.loads(first_bytes)['pages'][0]
        assert page['repair_events'][0]['command']=='futureMacro'
        assert page['raw_output'] != page['fixed_output']
        assert page['parser_mode']=='guarded'
        assert 'futureMacro' in first_bytes.decode()


def test_deadline_returns_504_then_next_image_uses_one_reloaded_child(tmp_path,monkeypatch):
    with api(tmp_path/'worker',monkeypatch,'test-recovery-hang') as (origin,app):
        images={name:image_bytes() for name in ('one.png','two.png','three.png')}
        report=capture_exam_run(images,list(images),document_id='exam',base_url=origin,
                               api_key='integration-key',output_dir=tmp_path/'exam')
        assert report['status']=='partial'
        assert report['counts']['succeeded']==2 and report['counts']['failed']==1
        error=(tmp_path/'exam/errors/image-0002/attempt-0001.json').read_text()
        assert '504' in error
        assert len((tmp_path/'worker/loads.jsonl').read_text().splitlines())==2
        assert requests.get(origin+'/health',timeout=2).json()['activity']=='idle'
