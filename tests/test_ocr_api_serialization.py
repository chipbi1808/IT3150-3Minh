from concurrent.futures import ThreadPoolExecutor, TimeoutError
from threading import Event
from fastapi.testclient import TestClient
from src.ocr_server.app import create_app
from tests.test_ocr_pipeline import image_bytes


def test_busy_slot_survives_caller_timeout_and_recovers_after_actual_completion(monkeypatch):
    monkeypatch.setenv('OCR_API_KEY','key')
    started,release=Event(),Event()
    class Blocking:
        calls=0
        def describe(self):return {'hunyuan':{'device':'cpu'}}
        def close(self):pass
        def run(self,data):
            self.calls+=1;started.set()
            assert release.wait(5)
            return {'completed':True}
    model=Blocking()
    app=create_app({'ocr':{'use_svtr':False}},pipeline_factory=lambda _:model)
    def post(client):return client.post('/ocr',files={'image':('x.png',image_bytes(),'image/png')},headers={'Authorization':'Bearer key'})
    with TestClient(app) as client,ThreadPoolExecutor(2) as pool:
        first=pool.submit(post,client)
        try:
            assert started.wait(3)
            try:first.result(timeout=.01)
            except TimeoutError:pass
            second=post(client)
            assert second.status_code==429 and model.calls==1
        finally:release.set()
        assert first.result(timeout=3).status_code==200
        assert post(client).status_code==200


def test_failed_job_releases_slot_for_next_request(monkeypatch):
    monkeypatch.setenv('OCR_API_KEY','key')
    class OneFailure:
        calls=0
        def describe(self):return {}
        def close(self):pass
        def run(self,data):
            self.calls+=1
            if self.calls==1:raise RuntimeError('private detail')
            return {'done':True}
    model=OneFailure()
    with TestClient(create_app(pipeline_factory=lambda _:model)) as client:
        kwargs={'files':{'image':('x.png',image_bytes(),'image/png')},'headers':{'Authorization':'Bearer key'}}
        response=client.post('/ocr',**kwargs)
        assert response.status_code==500 and 'private detail' not in response.text
        assert client.post('/ocr',**kwargs).status_code==200
