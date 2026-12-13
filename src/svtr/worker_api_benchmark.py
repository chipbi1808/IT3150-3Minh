"""Sequential CPU/GPU API benchmark; compares actual returned geometry/crop hashes."""
import argparse
from copy import deepcopy
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import signal
import socket
from statistics import mean
import subprocess
import sys
import tempfile
from time import monotonic, perf_counter, sleep

from PIL import Image
import requests

from src.contracts.io import fingerprint, write_json_exclusive
from src.document_construct.validation import validate_document
from src.ocr_pipeline.config import load_config
from .worker_telemetry import VRAMSampler

ROOT = Path(__file__).resolve().parents[2]


def measure_api(url, data, mime, key, *, warm_runs=3):
    if type(warm_runs) is not int or warm_runs < 1:
        raise ValueError('warm_runs must be positive')
    timings, identities, texts, svtr_times = [], [], [], []
    for _ in range(warm_runs+1):
        start = perf_counter()
        response = requests.post(url+'/ocr', files={'image':('benchmark-image',data,mime)},
                                 headers={'Authorization':'Bearer '+key}, timeout=600)
        response.raise_for_status()
        document = response.json()
        timings.append(perf_counter()-start)
        validate_document(document)
        eligible_lines = [line for page in document['pages'] for line in page['lines']
                          if line['label'] in ('text', 'mixed')]
        if not eligible_lines or any(line['svtr']['status'] not in {'ok','empty_prediction'} for line in eligible_lines):
            raise RuntimeError('SVTR API benchmark requires successful real text/mixed-region inference')
        identity, predictions = [], []
        for page in document['pages']:
            for line in page['lines']:
                identity.append({'page_index':page['page_index'], 'reading_order':line['reading_order'],
                    'bbox':line['bbox'], 'crop_sha256':line['crop_sha256'], 'label':line['label']})
                predictions.append({'status':line['svtr']['status'], 'text':line['svtr']['text']})
        identities.append(identity)
        texts.append(fingerprint(predictions))
        svtr_times.append(document.get('pipeline',{}).get('timings',{}).get('svtr'))
    return {'image_sha256':sha256(data).hexdigest(), 'latencies_seconds':timings,
            'cold_api_seconds':timings[0], 'warm_api_seconds':timings[1:],
            'mean_warm_api_seconds':mean(timings[1:]), 'svtr_stage_seconds':svtr_times,
            'identical_crops':all(row==identities[0] for row in identities),
            'crop_ledger':identities[0], 'decoded_text_sha256':texts,
            'decoded_text_stable':len(set(texts))==1}


def benchmark_api(config, image, python, *, warm_runs=3, gpu_device='gpu:0'):
    if not isinstance(gpu_device, str) or not (gpu_device == 'gpu' or (
            gpu_device.startswith('gpu:') and gpu_device[4:].isdigit())):
        raise ValueError('GPU benchmark requires a GPU device')
    config = load_config(config)
    data = Path(image).read_bytes()
    with Image.open(image) as source:
        mime = {'PNG':'image/png','JPEG':'image/jpeg'}[source.format]
    report = {'status':'measured', 'config_sha256':fingerprint(config),
              'image_sha256':sha256(data).hexdigest(),
              'policy':'One fresh server per mode, sequential; first POST cold, subsequent POSTs warm. '
                       'API time includes Hunyuan and all stages, excludes server startup. '
                       'Crop pairing must pass before interpreting a CPU/GPU comparison.'}
    for label, device in [('cpu','cpu'), ('gpu',gpu_device)]:
        configuration = deepcopy(config)
        configuration['svtr'].update(device=device, python_executable=python)
        configuration['ocr']['use_svtr'] = True
        with tempfile.TemporaryDirectory(prefix='svtr-api-benchmark-') as directory:
            path = Path(directory)/'config.json'
            path.write_text(json.dumps(configuration))
            with socket.socket() as port_socket:
                port_socket.bind(('127.0.0.1',0))
                port = port_socket.getsockname()[1]
            env = os.environ.copy()
            env.update(OCR_CONFIG=str(path), OCR_API_KEY=secrets.token_urlsafe(32))
            url = f'http://127.0.0.1:{port}'
            server = None
            with VRAMSampler() as memory:
                try:
                    start = perf_counter()
                    server = subprocess.Popen([sys.executable,'-m','uvicorn',
                        'src.ocr_server.app:create_app','--factory','--host','127.0.0.1',
                        '--port',str(port),'--workers','1'], cwd=ROOT, env=env,
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
                    deadline = monotonic()+360
                    while True:
                        if server.poll() is not None:
                            raise RuntimeError('Benchmark API startup failed')
                        try:
                            health = requests.get(url+'/health',timeout=2)
                            if health.status_code == 200:
                                ready = health.json()
                                break
                        except requests.RequestException:
                            pass
                        if monotonic() >= deadline:
                            raise TimeoutError('Benchmark API startup timed out')
                        sleep(0.5)
                    startup = perf_counter()-start
                    result = measure_api(url,data,mime,env['OCR_API_KEY'],warm_runs=warm_runs)
                    result.update(server_startup_seconds=startup, hunyuan_pid=server.pid,
                                  svtr_pid=ready['models']['svtr']['worker']['pid'], models=ready['models'])
                finally:
                    if server is not None:
                        if server.poll() is None:
                            os.killpg(server.pid,signal.SIGTERM)
                        try:
                            server.wait(timeout=20)
                        except subprocess.TimeoutExpired:
                            os.killpg(server.pid,signal.SIGKILL)
                            server.wait(timeout=5)
            result['vram'] = memory.report()
            report[label] = result
    report['paired_crops'] = (report['cpu']['identical_crops'] and report['gpu']['identical_crops']
                             and report['cpu']['crop_ledger']==report['gpu']['crop_ledger'])
    report['decoded_text_agreement'] = (report['cpu']['decoded_text_sha256']==report['gpu']['decoded_text_sha256'])
    if not report['paired_crops']:
        report['status'] = 'not_comparable_geometry_or_crops_changed'
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path,required=True)
    parser.add_argument('--image',type=Path,required=True)
    parser.add_argument('--python',required=True)
    parser.add_argument('--warm-runs',type=int,default=3)
    parser.add_argument('--gpu-device',default='gpu:0')
    parser.add_argument('--report',type=Path,required=True)
    args = parser.parse_args()
    report = benchmark_api(args.config,args.image,args.python,warm_runs=args.warm_runs,gpu_device=args.gpu_device)
    write_json_exclusive(args.report,report)
    return 0 if report['paired_crops'] else 2


if __name__=='__main__':
    raise SystemExit(main())
