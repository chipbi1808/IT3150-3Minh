import json
from pathlib import Path
from src.ocr_pipeline.__main__ import main
from tests.test_ocr_pipeline import image_bytes


def test_cli_offline_fixture_uses_same_pipeline(tmp_path,capsys):
    image=tmp_path/'source.png';image.write_bytes(image_bytes())
    config=tmp_path/'config.json';config.write_text(json.dumps({'ocr':{'use_svtr':False}}))
    mock=tmp_path/'fixture.json';mock.write_text(json.dumps({'raw_output':'[]','lines':[]}))
    output=tmp_path/'document.json'
    code=main(['--config',str(config),'--input',str(image),'--output',str(output),'--mock-response',str(mock)])
    assert code==2  # orientation/unverified warnings are distinct from a crash
    doc=json.loads(output.read_text())
    assert doc['pages'][0]['content_status']=='no_content'
    assert 'mock' in json.dumps(doc['pipeline']['models'])


def test_cli_error_is_nonzero_without_stack_or_image_content(tmp_path,capsys):
    mock=tmp_path/'fixture.json';mock.write_text('{"raw_output":"[]","lines":[]}')
    config=tmp_path/'config.json';config.write_text('{"ocr":{"use_svtr":false}}')
    assert main(['--config',str(config),'--input',str(tmp_path/'missing.png'),
                 '--output',str(tmp_path/'out.json'),'--mock-response',str(mock)])==1
    assert 'Traceback' not in capsys.readouterr().err
