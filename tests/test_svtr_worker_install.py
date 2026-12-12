import json
from pathlib import Path
import subprocess
import sys
import venv
from types import SimpleNamespace
import pytest
from scripts import prepare_svtr_worker as installer


def harness(monkeypatch, *, failure=False):
    calls=[]
    inventory={'pip':{'version':'24.0','direct_url':None}}
    monkeypatch.setattr(installer,'environment_inventory',lambda *a:json.loads(json.dumps(inventory)))
    def create(root, output):
        root.mkdir(parents=True,exist_ok=True)
        return root/'bin/python'
    monkeypatch.setattr(installer,'create_environment',create)
    monkeypatch.setattr(installer,'foundation_snapshot',lambda:{'torch':'untouched','nvidia-cudnn-cu13':'9.24'})
    def run(command, **kwargs):
        calls.append(command)
        if '--dry-run' in command:
            if failure:raise subprocess.CalledProcessError(1,command)
            Path(command[command.index('--report')+1]).write_text(json.dumps({'install':[
                {'metadata':{'name':'paddlepaddle-gpu','version':'3.3.0'},
                 'download_info':{'url':'https://paddle-whl.cdn.bcebos.com/stable/cu130/paddlepaddle-gpu/model.whl',
                                  'archive_info':{'hashes':{'sha256':'a'*64}}}}]}))
        elif 'install' in command:
            inventory['paddlepaddle-gpu']={'version':'3.3.0','direct_url':{
                'url':'https://paddle-whl.cdn.bcebos.com/stable/cu130/paddlepaddle-gpu/model.whl',
                'archive_info':{'hashes':{'sha256':'a'*64}}}}
        return SimpleNamespace(returncode=0,stdout='ok',stderr='')
    monkeypatch.setattr(installer.subprocess,'run',run)
    return calls


def test_worker_install_targets_only_venv_and_locks_wheel_source(tmp_path,monkeypatch):
    calls=harness(monkeypatch)
    root=tmp_path/'venv'
    installer.prepare(root,tmp_path/'evidence',device='gpu:0')
    assert all(c[0]==str(root/'bin/python') for c in calls)
    assert not any('--no-deps' in c for c in calls)
    assert any('--dry-run' in c for c in calls)
    assert any(c[-2:]==['pip','check'] for c in calls)
    lock=(tmp_path/'evidence/resolution.txt').read_text()
    assert 'paddlepaddle-gpu @ https://paddle-whl' in lock and '#sha256=' in lock
    assert (tmp_path/'evidence/foundation-after.json').read_text()==(tmp_path/'evidence/foundation-before.json').read_text()


def test_worker_dry_run_failure_cannot_reach_install(tmp_path,monkeypatch):
    calls=harness(monkeypatch,failure=True)
    with pytest.raises(subprocess.CalledProcessError): installer.prepare(tmp_path/'venv',tmp_path/'out')
    assert not any('install' in c and '--dry-run' not in c for c in calls)


def test_refuse_foreign_or_symlink_venv(tmp_path):
    root=tmp_path/'existing';root.mkdir();(root/'important').write_text('keep')
    with pytest.raises(ValueError):installer.create_environment(root,tmp_path/'out')
    alias=tmp_path/'alias';alias.symlink_to(root,target_is_directory=True)
    with pytest.raises(ValueError):installer.create_environment(alias,tmp_path/'out')
    assert (root/'important').read_text()=='keep'


def test_existing_environment_cannot_silently_change_cuda_build(tmp_path,monkeypatch):
    calls=harness(monkeypatch)
    root=tmp_path/'venv'
    installer.prepare(root,tmp_path/'out')
    calls.clear()
    with pytest.raises(ValueError,match='selection'):
        installer.prepare(root,tmp_path/'out',paddle_index='https://www.paddlepaddle.org.cn/packages/stable/cu126/')
    assert not calls


def test_reuse_preserves_full_lock_and_rejects_source_drift(tmp_path,monkeypatch):
    harness(monkeypatch)
    root,out=tmp_path/'venv',tmp_path/'out'
    installer.prepare(root,out)
    previous=(out/'resolution.txt').read_text()
    def empty_plan(command,**kwargs):
        if '--dry-run' in command:
            Path(command[command.index('--report')+1]).write_text('{"install":[]}')
        return SimpleNamespace(returncode=0,stdout='ok',stderr='')
    monkeypatch.setattr(installer.subprocess,'run',empty_plan)
    installer.prepare(root,out)
    assert (out/'resolution.txt').read_text()==previous and previous
    original=installer.environment_inventory
    def drift(*args):
        value=original(*args)
        value['paddlepaddle-gpu']['direct_url']['url']='https://paddle-whl.cdn.bcebos.com/stable/cu126/wrong.whl'
        return value
    monkeypatch.setattr(installer,'environment_inventory',drift)
    with pytest.raises(ValueError,match='inventory'):
        installer.prepare(root,out)


def test_inventory_reads_only_worker_metadata_and_direct_url(tmp_path):
    root = tmp_path/'venv'
    venv.EnvBuilder(with_pip=False).create(root)
    site = root/f'lib/python{sys.version_info.major}.{sys.version_info.minor}/site-packages'
    dist = site/'test_worker-1.0.dist-info'
    dist.mkdir()
    (dist/'METADATA').write_text('Metadata-Version: 2.1\nName: Test_Worker\nVersion: 1.0\n')
    source = {'url': 'https://example.org/worker.whl',
              'archive_info': {'hashes': {'sha256': 'b'*64}}}
    (dist/'direct_url.json').write_text(json.dumps(source))
    assert installer.environment_inventory(root/'bin/python') == {
        'test-worker': {'version': '1.0', 'direct_url': source}}


def test_reuse_keeps_lock_when_evidence_directory_changes(tmp_path, monkeypatch):
    harness(monkeypatch)
    root = tmp_path/'venv'
    installer.prepare(root, tmp_path/'first')
    previous = (tmp_path/'first/resolution.txt').read_text()
    def empty_plan(command, **kwargs):
        if '--dry-run' in command:
            Path(command[command.index('--report')+1]).write_text('{"install":[]}')
        return SimpleNamespace(returncode=0, stdout='ok', stderr='')
    monkeypatch.setattr(installer.subprocess, 'run', empty_plan)
    installer.prepare(root, tmp_path/'second')
    assert (tmp_path/'second/resolution.txt').read_text() == previous


def test_installed_wheel_must_match_dry_run_hash(tmp_path, monkeypatch):
    harness(monkeypatch)
    original = installer.environment_inventory
    def wrong_hash(*args):
        inventory = original(*args)
        if 'paddlepaddle-gpu' in inventory:
            inventory['paddlepaddle-gpu']['direct_url']['archive_info']['hashes']['sha256'] = 'b'*64
        return inventory
    monkeypatch.setattr(installer, 'environment_inventory', wrong_hash)
    with pytest.raises(ValueError, match='inventory'):
        installer.prepare(tmp_path/'venv', tmp_path/'out')
    assert not (tmp_path/'out/worker.json').exists()
