"""Compare batch-1 CPU/GPU recognition on one immutable classification crop ledger."""
import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from statistics import mean
from time import perf_counter

from PIL import Image
from src.contracts.io import resolve_path, write_json_exclusive
from .artifacts import load_manifest, load_page
from .worker_proxy import WorkerRecognizer
from .worker_telemetry import VRAMSampler


def load_crops(root, manifest_path):
    root = Path(root).resolve(strict=True)
    manifest, _, _ = load_manifest(root, manifest_path)
    crops, seen = [], set()
    for entry in manifest['pages']:
        page = load_page(root, entry, manifest['run_id'], seen)
        for line in page['lines']:
            if line['label'] not in ('text', 'mixed'):
                continue
            data = resolve_path(root, line['crop_path']).read_bytes()
            if sha256(data).hexdigest() != line['crop_sha256']:
                raise ValueError('Benchmark crop hash mismatch')
            x0, y0, x1, y1 = line['bbox']
            with Image.open(BytesIO(data)) as image:
                if image.size != (x1-x0, y1-y0):
                    raise ValueError('Benchmark crop geometry mismatch')
            crops.append({k: line[k] for k in ('page_id','line_id','reading_order','bbox','crop_sha256')})
            crops[-1]['data'] = data
    if not crops:
        raise ValueError('Benchmark requires at least one text or mixed crop')
    return crops


def paired_benchmark(crops, python, model_dir, *, warm_runs=3, gpu_device='gpu:0',
                     factory=WorkerRecognizer, sampler=VRAMSampler):
    if not isinstance(gpu_device, str) or not (gpu_device == 'gpu' or (
            gpu_device.startswith('gpu:') and gpu_device[4:].isdigit())):
        raise ValueError('GPU benchmark requires a GPU device')
    if type(warm_runs) is not int or warm_runs < 1:
        raise ValueError('warm_runs must be positive')
    if not crops or any(sha256(c['data']).hexdigest() != c['crop_sha256'] for c in crops):
        raise ValueError('Invalid benchmark crop ledger')
    report = {'inputs': [{k:v for k,v in c.items() if k != 'data'} for c in crops],
              'batch_size': 1, 'warm_runs': warm_runs,
              'timing_policy': 'Wall seconds include IPC/preprocessing/copy-to-CPU completion. Cold is '
                               'first recognize_bytes call; warm runs follow one full cold pass. '
                               'Total SVTR excludes loading; no fixtures/kernel warmup before cold timing.'}
    predictions = {}
    for label, device in [('cpu','cpu'), ('gpu',gpu_device)]:
        model = None
        with sampler() as memory:
            try:
                start = perf_counter()
                model = factory(model_dir, python_executable=python, device=device)
                startup = perf_counter()-start
                description = model.describe()
                cold, warm, texts, pass_wall = [], [], [], []
                for iteration in range(warm_runs+1):
                    pass_start = perf_counter()
                    times, decoded = [], []
                    for crop in crops:
                        start = perf_counter()
                        prediction = model.recognize_bytes(crop['data'])
                        times.append(perf_counter()-start)
                        if prediction['status'] not in {'ok','empty_prediction'}:
                            raise RuntimeError('Benchmark recognition failed; timings are not comparable')
                        decoded.append(prediction['text'])
                    pass_wall.append(perf_counter()-pass_start)
                    if iteration == 0:
                        cold = times
                    else:
                        warm.append(times)
                    texts.append(decoded)
                runtime = model.diagnostics()  # After timing: do not warm cold inference.
                report[label] = {
                    'model': description, 'runtime': runtime,
                    'worker_startup_seconds': startup,
                    'model_loading_seconds': description['worker']['model_loading_seconds'],
                    'cold_inference_seconds': cold[0], 'cold_per_line_seconds': cold,
                    'cold_pass_total_seconds': pass_wall[0],
                    'warm_inference_seconds': [mean(row) for row in warm],
                    'warm_per_line_seconds': warm,
                    'mean_latency_per_line_seconds': mean(v for row in warm for v in row),
                    'total_svtr_seconds': pass_wall}
                predictions[label] = texts
            finally:
                if model is not None:
                    model.close()
        report[label]['vram'] = memory.report()
    agreements = [[a == b for a,b in zip(cpu,gpu)]
                  for cpu,gpu in zip(predictions['cpu'],predictions['gpu'])]
    report['decoded_text_agreement'] = {
        'all_equal': all(all(row) for row in agreements), 'per_pass_per_line': agreements,
        'ratio': mean(int(v) for row in agreements for v in row),
        'cpu_stable': all(row == predictions['cpu'][0] for row in predictions['cpu']),
        'gpu_stable': all(row == predictions['gpu'][0] for row in predictions['gpu']),
        'limitation': 'Exact decoded string equality, not OCR accuracy or calibrated confidence.'}
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--artifact-root', type=Path, required=True)
    parser.add_argument('--classification-manifest', type=Path, required=True)
    parser.add_argument('--python', required=True)
    parser.add_argument('--model-dir', required=True)
    parser.add_argument('--warm-runs', type=int, default=3)
    parser.add_argument('--gpu-device', default='gpu:0')
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    report = paired_benchmark(load_crops(args.artifact_root, args.classification_manifest),
                              args.python, args.model_dir, warm_runs=args.warm_runs,
                              gpu_device=args.gpu_device)
    write_json_exclusive(args.report, report)


if __name__ == '__main__':
    main()
