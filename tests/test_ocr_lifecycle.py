from pathlib import Path
import pytest
from src.ocr_pipeline import OCRPipeline
from src.ocr_pipeline.errors import PipelineError
from tests.test_ocr_pipeline import Hunyuan,image_bytes


def test_models_loaded_once_reused_closed_and_disabled_svtr_not_loaded(tmp_path):
    calls=[]
    h=Hunyuan()
    def factory(config):calls.append('h');return h
    pipeline=OCRPipeline({'ocr':{'use_svtr':False}},hunyuan_factory=factory,
                         svtr_factory=lambda *a,**kw:pytest.fail('disabled SVTR loaded'))
    a=pipeline.run(image_bytes());b=pipeline.run(image_bytes())
    assert calls==['h'] and h.calls==2
    assert [l['line_id'] for l in a['pages'][0]['lines']]==[l['line_id'] for l in b['pages'][0]['lines']]
    assert a['run_id']!=b['run_id']
    assert pipeline.last_workspace is not None and not pipeline.last_workspace.exists()
    pipeline.close()
    with pytest.raises(PipelineError,match='closed'):pipeline.run(image_bytes())


def test_startup_errors_propagate():
    def fail(*a,**kw):raise ValueError('invalid weights')
    with pytest.raises(ValueError,match='weights'):
        OCRPipeline(hunyuan_client=Hunyuan(),svtr_factory=fail)


def test_worker_interpreter_selects_adapter_and_closes(monkeypatch):
    calls=[]
    class Worker:
        def __init__(self, model_dir, **kwargs): calls.append(kwargs)
        def close(self): calls.append('closed')
    monkeypatch.setattr('src.svtr.worker_proxy.WorkerRecognizer', Worker)
    pipeline=OCRPipeline({'svtr':{'python_executable':'/worker/bin/python','device':'gpu:0'}},
                         hunyuan_client=Hunyuan())
    assert calls==[{'python_executable':'/worker/bin/python','device':'gpu:0'}]
    pipeline.close()
    assert calls[-1]=='closed'


@pytest.mark.parametrize('value', ['', 'relative/python', 3])
def test_invalid_worker_interpreter_configuration(value):
    from src.ocr_pipeline.config import load_config
    with pytest.raises(ValueError, match='python_executable'):
        load_config({'svtr':{'python_executable':value}})


def test_failure_cleans_workspace_and_opt_in_keeps_artifacts(tmp_path):
    failing=OCRPipeline({'ocr':{'use_svtr':False}},hunyuan_client=Hunyuan(fail=True))
    with pytest.raises(PipelineError):failing.run(image_bytes())
    assert not failing.last_workspace.exists()
    pipeline=OCRPipeline({'ocr':{'use_svtr':False},'artifacts':{'keep':True,'directory':str(tmp_path)}},hunyuan_client=Hunyuan())
    result=pipeline.run(image_bytes())
    assert Path(result['pipeline']['artifacts']['root']).is_dir()
    assert (pipeline.last_workspace/'document.json').is_file()
    assert not result['pipeline']['artifacts']['ephemeral']
