"""Create a private SVTR environment without installing Paddle in Colab base."""
import argparse
from importlib import metadata
import json
from pathlib import Path
import subprocess
import sys
import venv
from urllib.parse import urlparse

from scripts.colab_dependencies import GPU_INDEXES, installed_packages, protected
from src.svtr.worker_proxy import worker_environment

ROOT = Path(__file__).resolve().parents[1]


def foundation_snapshot():
    return {k: v['version'] for k, v in protected(installed_packages()).items()}


def environment_inventory(python):
    # Read distribution metadata in the isolated worker, never in the parent.
    # https://docs.python.org/3.12/library/importlib.metadata.html
    script = '''import importlib.metadata as m, json, sys
assert sys.prefix != sys.base_prefix
inventory = {}
for distribution in m.distributions():
    name = distribution.metadata['Name'].lower().replace('_', '-')
    source = distribution.read_text('direct_url.json')
    inventory[name] = {'version': distribution.version,
                       'direct_url': json.loads(source) if source else None}
print(json.dumps(inventory, sort_keys=True))
'''
    result = subprocess.run([str(python), '-I', '-c', script],
                            env=worker_environment(python), capture_output=True,
                            text=True, check=True)
    return json.loads(result.stdout)


def create_environment(root, output):
    root = Path(root).absolute()
    if any(p.is_symlink() for p in [root, *root.parents]):
        raise ValueError('Worker venv path may not contain symlinks')
    marker = root/'.svtr-worker'
    if root.exists() and not marker.is_file():
        raise ValueError('Refusing to reuse a foreign worker directory')
    if not root.exists():
        # No ensurepip assumption: Debian/Colab may omit it for system Python.
        venv.EnvBuilder(with_pip=False, system_site_packages=False).create(root)
        marker.write_text('svtr-worker-v1\n')
    configuration = (root/'pyvenv.cfg').read_text().lower()
    if 'include-system-site-packages = false' not in configuration:
        raise ValueError('Worker must not include system site packages')
    python = root/'bin/python'
    if not (root/'lib').exists() or not python.is_file():
        raise ValueError('Incomplete worker venv; choose a new path')
    env = worker_environment(python)
    check = subprocess.run([str(python), '-I', '-m', 'pip', '--version'], env=env, capture_output=True)
    if check.returncode:
        bootstrap = output/'bootstrap'
        bootstrap.mkdir(parents=True, exist_ok=True)
        # Download only. This never installs anything in the parent interpreter.
        subprocess.run([sys.executable, '-m', 'pip', 'download', '--only-binary=:all:',
                        '--dest', str(bootstrap), f'pip=={metadata.version("pip")}'], check=True)
        wheel = next(bootstrap.glob('pip-*.whl'))
        script = 'import sys,runpy;sys.path.insert(0,sys.argv.pop(1));runpy.run_module("pip",run_name="__main__")'
        subprocess.run([str(python), '-I', '-c', script, str(wheel), 'install', str(wheel)],
                       env=env, check=True)
    return python


def prepare(root, output, *, device='gpu:0', paddle_version='3.3.0',
            paddle_index='https://www.paddlepaddle.org.cn/packages/stable/cu130/'):
    root, output = Path(root).absolute(), Path(output).absolute()
    if device != 'cpu' and device != 'gpu' and not (device.startswith('gpu:') and device[4:].isdigit()):
        raise ValueError('Invalid SVTR worker device')
    gpu = device != 'cpu'
    if gpu and paddle_index not in GPU_INDEXES:
        raise ValueError('Choose an explicit official Paddle CUDA index')
    from packaging.version import Version
    if Version(paddle_version).major != 3:
        raise ValueError('Worker requires a Paddle 3.x candidate')
    selection = {'package': 'paddlepaddle-gpu' if gpu else 'paddlepaddle',
                 'version': paddle_version, 'index': paddle_index if gpu else None}
    selection_path = root/'.svtr-selection.json'
    if selection_path.exists() and json.loads(selection_path.read_text()) != selection:
        raise ValueError('Worker selection changed; choose a new venv path')
    output.mkdir(parents=True, exist_ok=True)
    before = foundation_snapshot()
    (output/'foundation-before.json').write_text(json.dumps(before, sort_keys=True, indent=2))
    python = create_environment(root, output)
    state_path = root/'.svtr-installation.json'
    state = json.loads(state_path.read_text()) if state_path.exists() else None
    inventory = environment_inventory(python)
    if state is not None:
        if inventory != state['inventory']:
            raise ValueError('Worker inventory changed; choose a new venv path')
    elif set(inventory) - {'pip', 'setuptools', 'wheel'}:
        raise ValueError('Worker inventory has no verified lock; choose a new venv path')
    selection_path.write_text(json.dumps(selection, sort_keys=True))
    env = worker_environment(python)
    package = 'paddlepaddle-gpu' if gpu else 'paddlepaddle'
    command = [str(python), '-m', 'pip', 'install', '--only-binary=:all:',
               '-r', str(ROOT/'requirements-svtr-worker.txt'), f'{package}=={paddle_version}']
    if gpu:
        command += ['--extra-index-url', paddle_index]
    dry = output/'dry-run.json'
    subprocess.run(command + ['--dry-run', '--report', str(dry)], env=env, check=True)
    plan = json.loads(dry.read_text())['install']
    if state is not None and plan:
        raise ValueError('Worker locked resolution changed; choose a new venv path')
    locked = []
    for item in plan:
        name = item['metadata']['name'].lower().replace('_', '-')
        if name in {'torch','torchvision','torchaudio'} or (name.startswith('paddlepaddle') and name != package):
            raise ValueError('Unexpected Torch/opposite Paddle dependency in worker')
        info = item['download_info']
        url = info['url']
        if name == package and gpu:
            parsed = urlparse(url)
            cuda = urlparse(paddle_index).path.rstrip('/').split('/')[-1]
            if parsed.scheme != 'https' or parsed.hostname != 'paddle-whl.cdn.bcebos.com' or not parsed.path.startswith(f'/stable/{cuda}/'):
                raise ValueError('Paddle candidate did not come from the selected official CUDA index')
        digest = info['archive_info']['hashes']['sha256']
        locked.append(f'{name} @ {url}#sha256={digest}\n')
    lock = output/'resolution.txt'
    resolution = state['resolution'] if state is not None else ''.join(locked)
    lock.write_text(resolution)
    if locked:
        subprocess.run([str(python), '-m', 'pip', 'install', '--only-binary=:all:',
                        '-r', str(lock), '--report', str(output/'installed.json')], env=env, check=True)
    subprocess.run([str(python), '-m', 'pip', 'check'], env=env, check=True)
    installed = environment_inventory(python)
    if (installed.get(package, {}).get('version') != paddle_version
            or ({'paddlepaddle', 'paddlepaddle-gpu'} & installed.keys()) != {package}
            or {'torch', 'torchvision', 'torchaudio'} & installed.keys()):
        raise ValueError('Unexpected worker package inventory')
    if state is not None and installed != inventory:
        raise ValueError('Worker inventory changed during verification')
    # A pip report describes only the transaction, not all installed packages.
    # https://pip.pypa.io/en/stable/reference/installation-report/
    # https://packaging.python.org/en/latest/specifications/direct-url-data-structure/
    for item in plan:
        name = item['metadata']['name'].lower().replace('_', '-')
        actual = installed.get(name, {})
        source = actual.get('direct_url') or {}
        download = item['download_info']
        if (actual.get('version') != item['metadata']['version']
                or source.get('url') != download['url']
                or source.get('archive_info', {}).get('hashes', {}).get('sha256')
                != download['archive_info']['hashes']['sha256']):
            raise ValueError(f'Worker installed inventory does not match resolution: {name}')
    after = foundation_snapshot()
    (output/'foundation-after.json').write_text(json.dumps(after, sort_keys=True, indent=2))
    if before != after:
        raise RuntimeError('Colab foundation unexpectedly changed')
    (output/'inventory.json').write_text(json.dumps(installed, sort_keys=True, indent=2))
    state_path.write_text(json.dumps({'inventory': installed, 'resolution': resolution},
                                    sort_keys=True, indent=2))
    report = {'python': str(python), 'device': device, 'package': package,
              'paddle_candidate': paddle_version, 'paddle_index': paddle_index if gpu else None,
              'gpu_installation': 'installed_not_smoke_verified' if gpu else 'not_requested'}
    (output/'worker.json').write_text(json.dumps(report, indent=2))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--venv', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--device', default='gpu:0')
    parser.add_argument('--paddle-version', default='3.3.0')
    parser.add_argument('--paddle-index', default='https://www.paddlepaddle.org.cn/packages/stable/cu130/')
    args = parser.parse_args()
    print(json.dumps(prepare(args.venv, args.output, device=args.device,
                           paddle_version=args.paddle_version, paddle_index=args.paddle_index), indent=2))


if __name__ == '__main__':
    main()
