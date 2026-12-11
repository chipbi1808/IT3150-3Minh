import pytest
from fastapi.testclient import TestClient
from src.ocr_server.app import create_app


class FakePipeline:
    def __init__(self,config):self.closed=False;self.config=config
    def describe(self):return {'hunyuan':{'device':'cpu'},'svtr':{'enabled':False}}
    def close(self):self.closed=True


def test_lifespan_loads_once_reports_device_and_closes(monkeypatch):
    monkeypatch.setenv('OCR_API_KEY','test-key')
    instances=[]
    def factory(config):
        p=FakePipeline(config);instances.append(p);return p
    app=create_app(pipeline_factory=factory)
    assert instances==[]
    with TestClient(app) as client:
        for _ in range(2):
            response=client.get('/health')
            assert response.status_code==200
            assert response.json()['models']['hunyuan']['device']=='cpu'
        assert len(instances)==1 and not instances[0].closed
        assert not instances[0].config['artifacts']['keep']
    assert instances[0].closed


def test_missing_key_and_model_load_failures_are_startup_errors(monkeypatch):
    monkeypatch.delenv('OCR_API_KEY',raising=False)
    with pytest.raises(ValueError,match='OCR_API_KEY'):
        with TestClient(create_app(pipeline_factory=FakePipeline)):pass
    monkeypatch.setenv('OCR_API_KEY','test-key')
    def fail(_):raise ValueError('weights invalid')
    with pytest.raises(ValueError,match='weights'):
        with TestClient(create_app(pipeline_factory=fail)):pass


def test_health_before_startup_is_not_ready():
    client=TestClient(create_app(pipeline_factory=FakePipeline))
    assert client.get('/health').status_code==503
