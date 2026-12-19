"""Colab installs must preserve its foundation and fail before mutation."""
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from scripts import colab_dependencies as deps


def foundation():
    return {name: {'version': version, 'requires': []} for name, version in {
        'torch': '2.12.1', 'torchvision': '0.27.1', 'numpy': '2.1.0',
        'requests': '2.34.2', 'pillow': '11.3.0', 'opencv-python': '4.12.0.88',
    }.items()}


def candidate(name, version, requires=()):
    return {'metadata': {'name': name, 'version': version, 'requires_dist': list(requires)}}


def harness(monkeypatch, plan, *, dry_fails=False, installed=None, before_check=0, after_check=0):
    calls = []
    monkeypatch.setattr(deps, 'installed_packages', lambda: installed or foundation())
    monkeypatch.setattr(deps, 'numpy_runtime', lambda:{
        'version': (installed or foundation())['numpy']['version'], 'path':'/colab/numpy/__init__.py'})
    def run(command, **kwargs):
        calls.append(command)
        if '--dry-run' in command:
            if dry_fails:
                raise subprocess.CalledProcessError(1, command)
            Path(command[command.index('--report')+1]).write_text(json.dumps({'install': plan}))
        if command[-2:] == ['pip', 'check']:
            previous = sum(c[-2:] == ['pip', 'check'] for c in calls)
            code = before_check if previous == 1 else after_check
            return SimpleNamespace(returncode=code, stdout='ipython requires jedi, which is not installed.\n' if code else '', stderr='')
        return SimpleNamespace(returncode=0, stdout='', stderr='')
    monkeypatch.setattr(deps.subprocess, 'run', run)
    return calls


def test_colab_requirements_do_not_pull_local_pins():
    source = Path('requirements-colab.txt').read_text()
    assert 'transformers==5.13.0' in source
    assert not any(line.strip().startswith(('-r', '--requirement')) for line in source.splitlines())
    assert 'numpy==1.26.4' not in source and 'requests==2.32.5' not in source


@pytest.mark.parametrize('package,version', [('numpy','1.26.4'),('torch','2.7.1'),('requests','2.32.5')])
def test_protected_replacement_stops_before_install(tmp_path, monkeypatch, package, version):
    calls = harness(monkeypatch, [candidate(package, version)])
    with pytest.raises(ValueError, match='foundation'):
        deps.install_dependencies(Path('requirements-colab.txt'), tmp_path)
    assert not any('install' in c and '--dry-run' not in c for c in calls)


def test_dry_run_failure_never_falls_through_to_install(tmp_path, monkeypatch):
    calls = harness(monkeypatch, [], dry_fails=True)
    with pytest.raises(subprocess.CalledProcessError):
        deps.install_dependencies(Path('requirements-colab.txt'), tmp_path)
    assert not any('install' in c and '--dry-run' not in c for c in calls)


def test_existing_colab_consumers_are_checked_against_candidate_plan(tmp_path, monkeypatch):
    packages = foundation()
    packages['google-colab'] = {'version': '1', 'requires': ['starlette<1']}
    calls = harness(monkeypatch, [candidate('starlette','1.1')], installed=packages)
    with pytest.raises(ValueError, match='google-colab'):
        deps.install_dependencies(Path('requirements-colab.txt'), tmp_path)
    assert not any('install' in c and '--dry-run' not in c for c in calls)


def test_existing_opencv_provider_is_reused(tmp_path, monkeypatch):
    calls = harness(monkeypatch, [candidate('opencv-python-headless','4.11.0.86')])
    with pytest.raises(ValueError, match='OpenCV'):
        deps.install_dependencies(Path('requirements-colab.txt'), tmp_path)
    assert not any('install' in c and '--dry-run' not in c for c in calls)


@pytest.mark.parametrize('mode,other', [('cpu','paddlepaddle-gpu'),('gpu','paddlepaddle')])
def test_paddle_cpu_gpu_distributions_never_coexist(tmp_path, monkeypatch, mode, other):
    packages = foundation()
    packages[other] = {'version':'3.3.0','requires':[]}
    calls = harness(monkeypatch, [], installed=packages)
    with pytest.raises(ValueError, match='Paddle'):
        deps.install_dependencies(Path('requirements-colab.txt'), tmp_path, svtr=mode,
                                  paddle_index='https://www.paddlepaddle.org.cn/packages/stable/cu126/')
    assert not any('install' in c for c in calls)


def test_success_freezes_foundation_and_installs_only_after_reviewed_plan(tmp_path, monkeypatch):
    calls = harness(monkeypatch, [candidate('transformers','5.13.0')])
    deps.install_dependencies(Path('requirements-colab.txt'), tmp_path)
    constraints = (tmp_path/'foundation-constraints.txt').read_text()
    for name, info in foundation().items():
        assert f'{name}=={info["version"]}' in constraints
    installs = [c for c in calls if 'install' in c]
    assert len(installs)==2 and '--dry-run' in installs[0] and '--dry-run' not in installs[1]
    assert not any('--no-deps' in c for c in calls)
    assert any(c[-2:] == ['pip','check'] for c in calls)


def test_gpu_requires_explicit_official_cuda_index(tmp_path, monkeypatch):
    calls = harness(monkeypatch, [])
    with pytest.raises(ValueError, match='CUDA index'):
        deps.install_dependencies(Path('requirements-colab.txt'), tmp_path, svtr='gpu')
    assert not any('install' in c for c in calls)


def test_missing_jedi_can_be_resolved_by_reviewed_plan_before_install(tmp_path, monkeypatch):
    packages = foundation()
    packages['ipython'] = {'version':'7.34.0', 'requires':['jedi>=0.16']}
    plan = [candidate('jedi','0.19.2',['parso>=0.8.4']), candidate('parso','0.8.4')]
    calls = harness(monkeypatch, plan, installed=packages, before_check=1)
    deps.install_dependencies(Path('requirements-colab.txt'), tmp_path)
    assert 'requires jedi' in (tmp_path/'pip-check-before.txt').read_text()
    installs = [c for c in calls if 'install' in c]
    assert len(installs)==2 and '--dry-run' in installs[0] and '--dry-run' not in installs[1]
    source = Path('requirements-colab.txt').read_text()
    assert any(line.startswith('jedi') for line in source.splitlines())


def test_unresolved_initial_conflict_still_blocks_mutation(tmp_path, monkeypatch):
    packages = foundation()
    packages['ipython'] = {'version':'7.34.0', 'requires':['jedi>=0.16']}
    calls = harness(monkeypatch, [], installed=packages, before_check=1)
    with pytest.raises(ValueError, match='ipython requires jedi'):
        deps.install_dependencies(Path('requirements-colab.txt'), tmp_path)
    assert any('--dry-run' in c for c in calls)
    assert not any('install' in c and '--dry-run' not in c for c in calls)


def test_post_install_pip_check_remains_mandatory(tmp_path, monkeypatch):
    calls = harness(monkeypatch, [], after_check=1)
    with pytest.raises(RuntimeError, match=r'pip check failed \(after\)'):
        deps.install_dependencies(Path('requirements-colab.txt'), tmp_path)
    assert (tmp_path/'pip-check-after.txt').exists()
    assert len([c for c in calls if c[-2:]==['pip','check']])==2


def test_snapshot_uses_active_metadata_when_old_numpy_is_shadowed(tmp_path, monkeypatch):
    active = tmp_path/'active'
    stale = tmp_path/'stale'
    for root, version in ((active,'2.5.5'), (stale,'1.26.4')):
        info = root/f'numpy-{version}.dist-info'
        info.mkdir(parents=True)
        (info/'METADATA').write_text(f'Metadata-Version: 2.1\nName: numpy\nVersion: {version}\n')
    monkeypatch.syspath_prepend(str(stale))
    monkeypatch.syspath_prepend(str(active))
    assert deps.metadata.version('numpy') == '2.5.5'
    assert deps.installed_packages()['numpy']['version'] == deps.metadata.version('numpy')


def test_numpy_metadata_import_mismatch_blocks_before_pip(tmp_path, monkeypatch):
    calls = harness(monkeypatch, [])
    monkeypatch.setattr(deps, 'numpy_runtime', lambda:{'version':'1.26.4','path':'/old/numpy/__init__.py'})
    with pytest.raises(ValueError, match='NumPy metadata/import mismatch'):
        deps.install_dependencies(Path('requirements-colab.txt'), tmp_path)
    assert not calls


def test_numpy_126_on_python_313_stops_with_clear_error_before_constraints(tmp_path, monkeypatch):
    packages = foundation()
    packages['numpy']['version'] = '1.26.4'
    calls = harness(monkeypatch, [], installed=packages)
    monkeypatch.setattr(deps, 'numpy_runtime', lambda:{'version':'1.26.4','path':'/old/numpy/__init__.py'})
    monkeypatch.setattr(deps.sys, 'version_info', (3,13,0))
    with pytest.raises(ValueError, match='Python 3.13.*NumPy'):
        deps.install_dependencies(Path('requirements-colab.txt'), tmp_path)
    assert not calls and not (tmp_path/'foundation-constraints.txt').exists()
