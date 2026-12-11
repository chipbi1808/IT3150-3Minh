"""Install the Colab overlay without replacing its scientific/CUDA foundation.

See pip install --dry-run/--report and Paddle's official Linux wheel matrix.
This module never imports OCR code or changes the local requirements files.
"""
import argparse
from importlib import metadata
import json
from pathlib import Path
import platform
import subprocess
import sys

from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

FOUNDATION = {'torch', 'torchvision', 'torchaudio', 'numpy', 'requests', 'pillow', 'triton'}
OPENCV = {'opencv-python', 'opencv-python-headless', 'opencv-contrib-python',
          'opencv-contrib-python-headless'}
PADDLE = {'cpu': 'paddlepaddle', 'gpu': 'paddlepaddle-gpu'}
GPU_INDEXES = {f'https://www.paddlepaddle.org.cn/packages/stable/cu{v}/'
               for v in ('118', '126', '129', '130')}


def installed_packages():
    return {canonicalize_name(d.metadata['Name']):
            {'version': d.version, 'requires': d.requires or []}
            for d in metadata.distributions() if d.metadata['Name']}


def protected(packages):
    return {name: data for name, data in packages.items()
            if name in FOUNDATION | OPENCV or name.startswith('nvidia-')}


def validate_plan(packages, plan, svtr):
    """Check protected versions AND consumers pip's partial resolver may overlook."""
    merged = {name: dict(data) for name, data in packages.items()}
    for item in plan:
        info = item['metadata']
        name = canonicalize_name(info['name'])
        if name in protected(packages) and info['version'] != packages[name]['version']:
            raise ValueError(f'Refusing foundation replacement: {name} '
                             f'{packages[name]["version"]} -> {info["version"]}')
        if name in OPENCV and name not in packages:
            raise ValueError(f'Refusing another OpenCV provider: {name}')
        merged[name] = {'version': info['version'], 'requires': info.get('requires_dist', []) or []}
    paddles = set(merged) & set(PADDLE.values())
    if len(paddles) > 1 or (svtr != 'off' and paddles - {PADDLE[svtr]}):
        raise ValueError('Paddle CPU and GPU distributions cannot coexist; use a fresh runtime')
    conflicts = []
    for name, info in merged.items():
        for raw in info['requires']:
            req = Requirement(raw)
            if req.marker and not req.marker.evaluate({'extra': ''}):
                continue
            target = merged.get(canonicalize_name(req.name))
            if target is None or (req.specifier and not req.specifier.contains(target['version'], prereleases=True)):
                conflicts.append(f'{name} requires {raw}; planned: {target["version"] if target else "missing"}')
    if conflicts:
        raise ValueError('Planned environment has dependency conflicts:\n' + '\n'.join(conflicts))


def pip_check(output, label, *, required=True):
    result = subprocess.run([sys.executable, '-m', 'pip', 'check'], capture_output=True, text=True)
    message = result.stdout + result.stderr
    (output / f'pip-check-{label}.txt').write_text(message)
    print(message, end='')
    if result.returncode and required:
        raise RuntimeError(f'pip check failed ({label}); see {output}. '
                           'Start a fresh runtime if an earlier install changed its foundation.')
    return result.returncode


def install_dependencies(requirements, output, *, svtr='off', paddle_version='3.3.0', paddle_index=None):
    if svtr not in {'off', 'cpu', 'gpu'}:
        raise ValueError('SVTR mode must be off, cpu or gpu')
    if svtr == 'gpu' and paddle_index not in GPU_INDEXES:
        raise ValueError('GPU requires an explicit official Paddle CUDA index; check the wheel matrix')
    packages = installed_packages()
    if (set(packages) & set(PADDLE.values())) - ({PADDLE[svtr]} if svtr != 'off' else set(PADDLE.values())):
        raise ValueError('Opposite Paddle distribution already installed; start a fresh runtime')
    if len(set(packages) & set(PADDLE.values())) > 1:
        raise ValueError('Both Paddle CPU/GPU distributions are installed; start a fresh runtime')
    missing = {'torch', 'torchvision', 'numpy', 'requests', 'pillow'} - set(packages)
    if missing or not set(packages) & OPENCV:
        raise ValueError(f'Incomplete Colab foundation ({sorted(missing)}); use a fresh GPU runtime with OpenCV')
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    (output/'before.json').write_text(json.dumps({'python': sys.version, 'platform': platform.platform(),
                                                'packages': packages}, indent=2))
    constraints = output/'foundation-constraints.txt'
    constraints.write_text(''.join(f'{n}=={v["version"]}\n' for n, v in sorted(protected(packages).items())))
    # Stock Colab can have a missing IPython dependency (Jedi). Preserve the
    # evidence and let the dry-run prove the ENTIRE prospective environment is
    # valid; validate_plan still rejects every unresolved conflict before install.
    if pip_check(output, 'before', required=False):
        print('Baseline conflicts recorded. The dry-run must resolve all conflicts '
              'without replacing the protected foundation before installation.')
    command = [sys.executable, '-m', 'pip', 'install', '--only-binary=:all:',
               '-r', str(requirements), '-c', str(constraints)]
    if svtr != 'off':
        # Version is an explicit candidate, not an assertion of runtime compatibility.
        from packaging.version import Version
        if Version(paddle_version).major != 3:
            raise ValueError('Only Paddle 3.x export runtimes are candidates')
        command.append(f'{PADDLE[svtr]}=={paddle_version}')
        if svtr == 'gpu':
            command += ['--extra-index-url', paddle_index]
    report = output/'dry-run.json'
    subprocess.run(command + ['--dry-run', '--report', str(report)], check=True)
    plan = json.loads(report.read_text())['install']
    validate_plan(packages, plan, svtr)
    # Freeze the reviewed resolution so the real install cannot choose newer versions.
    resolution = output/'resolution-constraints.txt'
    resolution.write_text(''.join(f'{i["metadata"]["name"]}=={i["metadata"]["version"]}\n' for i in plan))
    subprocess.run(command + ['-c', str(resolution), '--report', str(output/'installed.json')], check=True)
    after = installed_packages()
    (output/'after.json').write_text(json.dumps(after, indent=2))
    if ({n: v["version"] for n, v in protected(after).items()}
            != {n: v["version"] for n, v in protected(packages).items()}):
        raise RuntimeError("Colab foundation changed unexpectedly; stop and inspect before/after.json")
    pip_check(output, 'after')
    return output


def check_runtime(svtr='off'):
    """Fresh-process imports plus actual CUDA/Paddle kernels; models are tested later."""
    import cv2
    import numpy as np
    import PIL
    import requests
    import torch
    import torchvision
    import transformers
    import accelerate
    import fastapi
    import uvicorn
    from transformers import AutoProcessor, HunYuanVLForConditionalGeneration

    assert callable(AutoProcessor.from_pretrained) and callable(HunYuanVLForConditionalGeneration.from_pretrained)
    if transformers.__version__ != '5.13.0':
        raise RuntimeError('Transformers must remain exactly 5.13.0')
    if not torch.cuda.is_available():
        raise RuntimeError('HunyuanOCR requires a working CUDA GPU runtime')
    assert torch.ones(1, device='cuda').sum().item() == 1
    result = {'python': sys.version, 'torch': torch.__version__, 'torchvision': torchvision.__version__,
              'numpy': np.__version__, 'requests': requests.__version__, 'pillow': PIL.__version__,
              'opencv': cv2.__version__, 'transformers': transformers.__version__,
              'accelerate': accelerate.__version__, 'fastapi': fastapi.__version__, 'uvicorn': uvicorn.__version__,
              'gpu': torch.cuda.get_device_name(0), 'cuda': torch.version.cuda,
              'native_bf16': torch.cuda.is_bf16_supported(including_emulation=False),
              'emulation_only': torch.cuda.is_bf16_supported(including_emulation=True)
                                and not torch.cuda.is_bf16_supported(including_emulation=False)}
    if svtr != 'off':
        import paddle
        if paddle.is_compiled_with_cuda() != (svtr == 'gpu'):
            raise RuntimeError('Paddle build does not match selected CPU/GPU mode')
        paddle.set_device('gpu:0' if svtr == 'gpu' else 'cpu')
        value = paddle.matmul(paddle.ones([2, 2]), paddle.ones([2, 2])).numpy()
        if not np.array_equal(value, np.full((2, 2), 2)):
            raise RuntimeError('Paddle/NumPy kernel smoke failed')
        result['paddle'] = {'version': paddle.__version__, 'device': paddle.get_device(),
                            'cuda': paddle.version.cuda(), 'cudnn': paddle.version.cudnn()}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--requirements', type=Path, default=Path('requirements-colab.txt'))
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--svtr', choices=['off', 'cpu', 'gpu'], default='off')
    parser.add_argument('--paddle-version', default='3.3.0')
    parser.add_argument('--paddle-index')
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    if args.check:
        report = check_runtime(args.svtr)
        args.output.write_text(json.dumps(report, indent=2))
        print(json.dumps(report, indent=2))
    else:
        install_dependencies(args.requirements, args.output, svtr=args.svtr,
                             paddle_version=args.paddle_version, paddle_index=args.paddle_index)


if __name__ == '__main__':
    main()
