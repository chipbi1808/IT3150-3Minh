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


def test_health_reads_lifecycle_instead_of_enabled_configuration(monkeypatch):
    monkeypatch.setenv('OCR_API_KEY','test-key')
    class Degraded(FakePipeline):
        def health(self):
            return {'status':'ready','activity':'idle','readiness':{'hunyuan':True,'svtr':False},
                    'degraded':True,'reason_code':'SVTR_UNAVAILABLE'}
    with TestClient(create_app(pipeline_factory=Degraded)) as client:
        state = client.get('/health').json()
        assert state['degraded'] is True
        assert state['readiness']['svtr'] is False
        assert state['activity'] == 'idle'


def test_default_api_factory_uses_process_supervisor(monkeypatch):
    monkeypatch.setenv('OCR_API_KEY','test-key')
    import src.ocr_server.app as module
    created=[]
    def factory(config):
        created.append(config)
        return FakePipeline(config)
    monkeypatch.setattr(module,'PipelineProcess',factory,raising=False)
    with TestClient(create_app()) as client:
        assert client.get('/health').status_code==200
    assert len(created)==1
