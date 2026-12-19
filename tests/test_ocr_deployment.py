import json
from pathlib import Path
import zipfile
from PIL import Image
import pytest
from scripts.prepare_ocr_colab_weights import prepare_weights
from src.hunyuan_ocr.smoke import smoke_report
from tests import test_svtr_bundle

bundles = test_svtr_bundle.bundles  # Reuse the tiny checksum-valid export fixture.


def test_weights_cache_is_verified_and_never_overwrites_other_content(tmp_path):
    archive=tmp_path/'weights.zip'
    with zipfile.ZipFile(archive,'w') as z:
        z.writestr('config.json','{}');z.writestr('model.safetensors',b'placeholder')
    dest=tmp_path/'runtime-model'
    report=prepare_weights(archive,dest,'hunyuan')
    assert report['archive_sha256'] and (dest/'config.json').is_file()
    assert prepare_weights(archive,dest,'hunyuan')==report
    (dest/'model.safetensors').unlink()
    with pytest.raises(ValueError):prepare_weights(archive,dest,'hunyuan')


def test_archive_path_traversal_is_refused(tmp_path):
    archive=tmp_path/'evil.zip'
    with zipfile.ZipFile(archive,'w') as z:z.writestr('../escape',b'data')
    with pytest.raises(ValueError):prepare_weights(archive,tmp_path/'model','hunyuan')
    assert not (tmp_path/'escape').exists() and not (tmp_path/'model').exists()


def test_gpu_smoke_report_keeps_raw_precision_and_vram_but_needs_human_review():
    class Fake:
        def describe(self):return {'device':'cuda:0','precision':'fp16','bf16_native':False,'bf16_emulation_only':True}
        def generate(self,image):
            return '[{"box":[0,0,500,500],"text":"$a$"}]',{'truncated':False,'peak_vram_bytes':123}
    report=smoke_report({},Image.new('RGB',(10,10)),client=Fake())
    assert report['models']['precision']=='fp16' and report['generation']['peak_vram_bytes']==123
    assert report['raw_output'] and report['formula_separation']=='requires_human_review'
    assert report['regions'][0]['text']=='$a$'


def test_svtr_cache_reuses_existing_export_checksum_contract(tmp_path,bundles):
    source,_=bundles
    archive=tmp_path/'svtr.zip'
    with zipfile.ZipFile(archive,'w') as z:
        for path in source.iterdir():z.write(path,path.name)
    result=prepare_weights(archive,tmp_path/'svtr','svtr')
    assert result['kind']=='svtr' and 'export_manifest.json' in result['files']


def test_deployment_notebook_only_orchestrates_repository_code():
    notebook=json.loads(Path('notebooks/ocr_colab_svtr_gpu_run_all.ipynb').read_text())
    for index,cell in enumerate(notebook['cells']):
        if cell['cell_type']=='code':
            source=''.join(cell['source']);compile(source,f'cell{index}','exec')
            assert not cell['outputs']
            for forbidden in ['def infer(', 'def parse(', 'model.generate(', 'FastAPI(', 'repair_latex_json(']:
                assert forbidden not in source


def test_notebook_installer_preserves_foundation_and_gates_server_on_smokes():
    cells=json.loads(Path('notebooks/ocr_colab_svtr_gpu_run_all.ipynb').read_text())['cells']
    sources=[''.join(c['source']) for c in cells]
    installer=next(s for s in sources if 'scripts.colab_dependencies' in s)
    assert 'PADDLE_VERSION' in installer and 'SVTR_DEVICE' in installer
    assert "'--check'" in installer and 'runtime.json' in installer
    assert 'requirements-ocr-server.txt' not in installer
    assert not any('pip\', \'install' in s for s in sources)
    verify_index=next(i for i,s in enumerate(sources) if 'src.svtr.worker_smoke' in s)
    server_index=next(i for i,s in enumerate(sources) if 'src.ocr_server.app:create_app' in s)
    assert verify_index < server_index
    assert "'--device'" in sources[verify_index]
    assert 'smoke.returncode == 0' in sources[verify_index]
    assert 'SMOKES_PASSED' in sources[server_index]


def test_notebook_install_failure_includes_underlying_error_and_saves_log(tmp_path):
    from types import SimpleNamespace
    import subprocess
    import sys
    cells=json.loads(Path('notebooks/ocr_colab_svtr_gpu_run_all.ipynb').read_text())['cells']
    installer=next(''.join(c['source']) for c in cells if 'scripts.colab_dependencies' in ''.join(c['source']))
    class FailedProcess:
        stdout = ['ERROR: NumPy constraint is incompatible with this interpreter\n']
        returncode = 1
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def wait(self):return self.returncode
    def old_run(command,**kwargs):
        raise subprocess.CalledProcessError(1,command)
    fake=SimpleNamespace(Popen=lambda *a,**kw:FailedProcess(),run=old_run,
                         PIPE=subprocess.PIPE,STDOUT=subprocess.STDOUT)
    namespace={'subprocess':fake,'sys':sys,'REPO':tmp_path,'json':json,
               'Path':lambda p:tmp_path/Path(p).name}
    with pytest.raises(RuntimeError,match='NumPy constraint is incompatible'):
        exec(compile(installer,'dependency_cell','exec'),namespace)
    assert 'NumPy constraint is incompatible' in (tmp_path/'ocr-install.log').read_text()


def test_isolated_gpu_notebook_keeps_base_off_and_gates_worker_smoke():
    notebook=json.loads(Path('notebooks/ocr_colab_svtr_gpu_run_all.ipynb').read_text())
    sources=[''.join(c['source']) for c in notebook['cells']]
    for index,cell in enumerate(notebook['cells']):
        if cell['cell_type']=='code':
            compile(sources[index],f'worker_cell{index}','exec')
            assert not cell['outputs']
    installer=next(s for s in sources if 'scripts.colab_dependencies' in s)
    assert "'--svtr', 'off'" in installer and 'scripts.prepare_svtr_worker' in installer
    assert 'python_executable' in ''.join(sources)
    smoke=next(i for i,s in enumerate(sources) if 'src.svtr.worker_smoke' in s)
    server=next(i for i,s in enumerate(sources) if 'src.ocr_server.app:create_app' in s)
    assert smoke < server and 'SMOKES_PASSED' in sources[server]
    assert 'src.svtr.worker_benchmark' not in ''.join(sources)
    assert 'src.svtr.worker_api_benchmark' not in ''.join(sources)


@pytest.mark.parametrize('command',['geqslant','futureMacroGeneratedForSmoke'])
def test_gpu_notebook_config_smoke_preserves_arbitrary_math_commands(tmp_path, monkeypatch, command):
    import os
    import sys
    from types import SimpleNamespace
    notebook = json.loads(Path('notebooks/ocr_colab_svtr_gpu_run_all.ipynb').read_text())
    source = next(''.join(c['source']) for c in notebook['cells']
                  if "config['hunyuan']['latex_escape_repair']" in ''.join(c['source']))
    monkeypatch.setitem(sys.modules, 'google.colab', SimpleNamespace(
        userdata=SimpleNamespace(get=lambda name: 'offline-smoke-test')))
    monkeypatch.setenv('OCR_API_KEY', 'offline-smoke-test')
    monkeypatch.setenv('OCR_CONFIG', 'offline-config-test')
    namespace = {'Path': lambda p: tmp_path / Path(p).name, 'REPO': Path.cwd(),
                 'json': json, 'os': os, 'HUNYUAN_DIR': tmp_path / 'hunyuan',
                 'SVTR_DIR': tmp_path / 'svtr', 'NATIVE_BF16': False, 'USE_SVTR': True,
                 'SVTR_DEVICE': 'gpu:0', 'WORKER_PYTHON': str(tmp_path / 'bin/python')}
    exec(compile(source, 'notebook_config', 'exec'), namespace)
    raw = r'[{"box":[0,0,500,500],"text":"Tiếng Việt $\frac{x}{2} \geqslant 0$"}]'.replace('geqslant',command)
    class Fake:
        def describe(self): return {'device': 'cuda:0', 'precision': 'fp16'}
        def generate(self, image): return raw, {'truncated': False}
    report = smoke_report(namespace['config'], Image.new('RGB', (10, 10)), client=Fake())
    assert 'parse_error' not in report
    assert report['raw_output'] == raw
    assert report['regions'][0]['text'] == r'Tiếng Việt $\frac{x}{2} \geqslant 0$'.replace('geqslant',command)
    assert [event['command'] for event in report['repair_events']] == ['frac', command]
