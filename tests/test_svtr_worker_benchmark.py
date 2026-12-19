from hashlib import sha256
import pytest
from src.svtr.worker_benchmark import paired_benchmark, load_crops
from src.svtr.worker_telemetry import VRAMSampler
from tests.test_svtr_pipeline import classified, page


class Sampler:
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def report(self):return {'status':'unavailable','process_peak_mib':{},'gpu_peak_mib':{}}


def test_cpu_gpu_benchmark_uses_identical_bytes_and_keeps_agreement_metrics():
    calls=[]
    class Model:
        def __init__(self,path,**kwargs):self.device=kwargs['device']
        def describe(self):return {'worker':{'pid':123,'model_loading_seconds':0.2},'device':self.device}
        def recognize_bytes(self,data,**kw):
            calls.append((self.device,data))
            return {'text':'Việt','status':'ok'}
        def close(self):pass
        def diagnostics(self):return {'gpu_kernel':'passed'}
    data=b'identical verified bytes'
    crops=[{'data':data,'crop_sha256':sha256(data).hexdigest(),'bbox':[1,2,3,4],'line_id':'a'}]
    report=paired_benchmark(crops,'python','model',warm_runs=2,factory=Model,sampler=Sampler)
    assert calls==[('cpu',data)]*3+[('gpu:0',data)]*3
    assert report['decoded_text_agreement']['all_equal']
    assert report['inputs'][0]['bbox']==[1,2,3,4] and 'data' not in report['inputs'][0]
    for mode in ['cpu','gpu']:
        assert report[mode]['model_loading_seconds']==0.2
        assert report[mode]['cold_inference_seconds']>=0
        assert len(report[mode]['warm_inference_seconds'])==2
        assert report[mode]['mean_latency_per_line_seconds']>=0
        assert report[mode]['vram']['status']=='unavailable'


def test_crop_ledger_validates_source_hash_and_geometry(tmp_path):
    manifest,report=classified(tmp_path,['text'])
    crops=load_crops(tmp_path,manifest)
    assert len(crops)==1 and sha256(crops[0]['data']).hexdigest()==crops[0]['crop_sha256']
    crop=tmp_path/page(tmp_path,report)['lines'][0]['crop_path']
    crop.write_bytes(b'tampered')
    with pytest.raises(ValueError,match='hash'):load_crops(tmp_path,manifest)


def test_crop_ledger_includes_mixed_and_skips_formula_only(tmp_path):
    manifest, report = classified(tmp_path, ['text', 'Ta có $$x$$', '1. $$x$$.'])
    lines = page(tmp_path, report)['lines']
    (tmp_path / lines[2]['crop_path']).unlink()
    crops = load_crops(tmp_path, manifest)
    assert [crop['line_id'] for crop in crops] == [line['line_id'] for line in lines[:2]]
    assert [crop['data'] for crop in crops] == [
        (tmp_path / line['crop_path']).read_bytes() for line in lines[:2]
    ]


def test_unavailable_gpu_telemetry_is_not_reported_as_zero(monkeypatch):
    monkeypatch.setattr('src.svtr.worker_telemetry.subprocess.run',lambda *a,**kw: (_ for _ in ()).throw(FileNotFoundError()))
    with VRAMSampler() as sample:pass
    assert sample.report()['status']=='unavailable'
    assert sample.report()['gpu_peak_mib']=={}


@pytest.mark.parametrize('texts', [None, ['Ta có $$x=1$$']])
def test_api_measurement_checks_crop_identity_on_every_request(monkeypatch, texts):
    from copy import deepcopy
    from src.svtr.worker_api_benchmark import measure_api
    from src.ocr_pipeline import OCRPipeline
    from tests.test_ocr_pipeline import Hunyuan, SVTR, image_bytes
    document=OCRPipeline(hunyuan_client=Hunyuan(texts),svtr_recognizer=SVTR()).run(image_bytes())
    calls=[]
    class Response:
        def raise_for_status(self):pass
        def json(self):return deepcopy(document)
    def post(*a,**kw):calls.append(kw['files']['image'][1]);return Response()
    monkeypatch.setattr('src.svtr.worker_api_benchmark.requests.post',post)
    report=measure_api('http://127.0.0.1:8000',b'image','image/png','secret',warm_runs=2)
    assert calls==[b'image']*3 and len(report['latencies_seconds'])==3
    assert report['identical_crops'] and report['decoded_text_stable']


def test_a_cpu_device_cannot_be_labelled_as_gpu_in_benchmarks():
    from src.svtr.worker_api_benchmark import benchmark_api
    with pytest.raises(ValueError,match='GPU'):
        paired_benchmark([{'data':b'a','crop_sha256':sha256(b'a').hexdigest()}],
                         'python','model',gpu_device='cpu')
    with pytest.raises(ValueError,match='GPU'):
        benchmark_api({},'nonexistent','python',gpu_device='cpu')


def test_measure_api_real_http_and_detects_changed_crop():
    from copy import deepcopy
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    import json
    from threading import Thread
    from src.ocr_pipeline import OCRPipeline
    from tests.test_ocr_pipeline import Hunyuan, SVTR, image_bytes
    from src.svtr.worker_api_benchmark import measure_api
    document=OCRPipeline(hunyuan_client=Hunyuan(),svtr_recognizer=SVTR()).run(image_bytes())
    calls=[]
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_POST(self):
            assert self.headers['Authorization']=='Bearer local-test-key'
            calls.append(self.rfile.read(int(self.headers['Content-Length'])))
            result=deepcopy(document)
            if len(calls)>1:result['pages'][0]['lines'][0]['crop_sha256']='0'*64
            payload=json.dumps(result).encode()
            self.send_response(200);self.send_header('Content-Type','application/json')
            self.send_header('Content-Length',str(len(payload)));self.end_headers();self.wfile.write(payload)
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    thread=Thread(target=server.serve_forever,daemon=True);thread.start()
    try:
        report=measure_api(f'http://127.0.0.1:{server.server_port}',b'unique-image','image/png','local-test-key',warm_runs=1)
        assert all(b'unique-image' in body for body in calls)
        assert not report['identical_crops'] and all(t>0 for t in report['latencies_seconds'])
    finally:
        server.shutdown();server.server_close();thread.join(timeout=2)


@pytest.mark.parametrize('texts,status',[
    (['text'],'failed'), (['Ta có $$x$$'],'failed'), (['$x$'],'skipped'),
])
def test_api_benchmark_rejects_failed_or_absent_svtr_inference(monkeypatch,texts,status):
    from src.ocr_pipeline import OCRPipeline
    from tests.test_ocr_pipeline import Hunyuan, SVTR, image_bytes
    from src.svtr.worker_api_benchmark import measure_api
    document=OCRPipeline(hunyuan_client=Hunyuan(texts),svtr_recognizer=SVTR(status=='failed')).run(image_bytes())
    class Response:
        def raise_for_status(self):pass
        def json(self):return document
    monkeypatch.setattr('src.svtr.worker_api_benchmark.requests.post',lambda *a,**kw:Response())
    with pytest.raises(RuntimeError,match='SVTR'):
        measure_api('http://localhost',b'image','image/png','secret',warm_runs=1)
