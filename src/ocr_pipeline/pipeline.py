"""Compose existing immutable stage runners, with one model load per instance."""
from copy import deepcopy
from io import BytesIO
import logging
from pathlib import Path
import tempfile
from time import monotonic
from uuid import uuid4

from PIL import Image

from src.contracts.io import read_json, fingerprint, write_json_exclusive
from src.preprocessing.contract import validate_config
from src.preprocessing.discovery import scan_image
from src.preprocessing.metadata import process_bundle
from src.hunyuan_ocr.pipeline import run_preprocessed
from src.line_classification.pipeline import run_classification
from src.document_construct import construct_document
from src.document_construct.inputs import load_inputs
from src.document_construct.assembly import refresh_summary
from src.document_construct.validation import validate_document
from .config import load_config
from .errors import PipelineError

LOGGER = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]


class OCRPipeline:
    def __init__(self, config=None, *, hunyuan_client=None, svtr_recognizer=None,
                 hunyuan_factory=None, svtr_factory=None):
        self.config = load_config(config)
        self.preprocessing = read_json(ROOT / 'examples/preprocessing_config.json')
        for key, value in self.config['preprocessing'].items():
            if isinstance(value, dict) and isinstance(self.preprocessing.get(key), dict):
                self.preprocessing[key].update(value)
            else:
                self.preprocessing[key] = value
        validate_config(self.preprocessing)
        self.last_workspace = None
        self._closed = False
        if hunyuan_client is None:
            if hunyuan_factory is None:
                from src.hunyuan_ocr.runtime import LocalHunyuanOCRClient
                hunyuan_factory = LocalHunyuanOCRClient
            hunyuan_client = hunyuan_factory(self.config)
        self.hunyuan = hunyuan_client
        self.svtr = None
        try:
            if self.config['ocr']['use_svtr']:
                if svtr_recognizer is None:
                    if svtr_factory is None:
                        if self.config['svtr']['python_executable'] is not None:
                            from src.svtr.worker_proxy import WorkerRecognizer
                            from functools import partial
                            svtr_factory = partial(WorkerRecognizer,
                                python_executable=self.config['svtr']['python_executable'])
                        else:
                            from src.svtr.model import SVTRRecognizer
                            svtr_factory = SVTRRecognizer
                    svtr_recognizer = svtr_factory(self.config['svtr']['model_path'], device=self.config['svtr']['device'])
                self.svtr = svtr_recognizer
        except Exception:
            self.close()
            raise

    def describe(self):
        return {'hunyuan': self.hunyuan.describe() if self.hunyuan else None,
                'svtr': self.svtr.describe() if self.svtr else {'enabled': False}}

    def health(self):
        ready = not self._closed and self.hunyuan is not None
        svtr_ready = self.svtr is not None and getattr(self.svtr, 'available', True)
        degraded = ready and self.config['ocr']['use_svtr'] and not svtr_ready
        return {'status':'ready' if ready else 'not_ready', 'activity':'idle' if ready else 'unavailable',
                'readiness':{'hunyuan':ready,'svtr':bool(svtr_ready)}, 'degraded':bool(degraded),
                'reason_code':'SVTR_UNAVAILABLE' if degraded else None}

    def close(self):
        for model in (self.hunyuan, self.svtr):
            if model is not None and callable(getattr(model, 'close', None)):
                model.close()
        self.hunyuan = self.svtr = None
        self._closed = True

    def run(self, image, *, workspace_parent=None):
        if self._closed:
            raise PipelineError('PIPELINE_CLOSED', 'OCR pipeline is closed')
        if self.svtr is not None and not getattr(self.svtr, 'available', True):
            recover = getattr(self.svtr, 'recover', None)
            if recover is not None: recover()
        keep = self.config['artifacts']['keep']
        parent = Path(self.config['artifacts']['directory']) if keep else None
        if parent is not None:
            parent.mkdir(parents=True, exist_ok=True)
        workspace = (Path(tempfile.mkdtemp(prefix='ocr-', dir=parent)).resolve() if keep else None)
        if keep:
            return self._run(image, workspace, keep=True)
        with tempfile.TemporaryDirectory(prefix='ocr-', dir=workspace_parent) as directory:
            return self._run(image, Path(directory), keep=False)

    def _run(self, image, root, *, keep):
        self.last_workspace = root
        timings = {}
        def stage(name, function, *args, **kwargs):
            start = monotonic()
            try:
                return function(*args, **kwargs)
            finally:
                timings[name] = monotonic()-start
                LOGGER.info('ocr_stage=%s seconds=%.4f', name, timings[name])
        run_id = 'ocr-' + uuid4().hex
        try:
            if isinstance(image, Image.Image):
                stream = BytesIO(); image.save(stream, format='PNG'); data = stream.getvalue()
            else:
                data = Path(image).read_bytes() if isinstance(image, (str, Path)) else bytes(image)
            if len(data) > self.config['server']['max_bytes']:
                raise PipelineError('IMAGE_TOO_LARGE', 'Image exceeds byte limit')
            with Image.open(BytesIO(data)) as decoded:
                if decoded.width*decoded.height > self.config['server']['max_pixels']:
                    raise PipelineError('IMAGE_TOO_LARGE', 'Image exceeds pixel limit')
                suffix = {'PNG':'.png','JPEG':'.jpg','TIFF':'.tiff'}.get(decoded.format)
                if suffix is None:
                    raise PipelineError('UNSUPPORTED_IMAGE', 'Unsupported image format')
                decoded.verify()
            inputs = root / 'input'; inputs.mkdir()
            path = inputs / ('page'+suffix); path.write_bytes(data)
            scanned = stage('discovery', scan_image, path, root, self.preprocessing, 'pre-'+run_id)
            pre = stage('preprocessing', process_bundle, scanned.bundle, root, self.preprocessing,
                        'pre-'+run_id, input_inventory=scanned.inventory)
            if pre['status'] == 'failed':
                raise PipelineError('PREPROCESSING_FAILED', 'Preprocessing failed')
            pre_path = root/'outputs/preprocessing'/pre['run_id']/'manifest.json'
            ocr = stage('hunyuan', run_preprocessed, pre_path, root, self.hunyuan, 'hy-'+run_id)
            ocr_path = root/'outputs/hunyuan_ocr'/ocr['run_id']/'manifest.json'
            if ocr['status'] == 'failed':
                diagnostics = []
                for entry in ocr['pages']:
                    page = read_json(root/entry['sidecar_path'])
                    raw = page.get('raw_response')
                    body = None
                    if raw:
                        try: body = read_json(root/raw['path'])
                        except (ValueError, UnicodeError): body = {'parse_error': 'Invalid backend response'}
                    diagnostics.append({'page_id':page['page_id'], 'issues':page['issues'], 'model_output':body})
                raise PipelineError('HUNYUAN_FAILED', 'Hunyuan inference or parsing failed', diagnostics={'pages':diagnostics})
            classified = stage('classification', run_classification, ocr_path, root, 'cls-'+run_id)
            manifest = root/'outputs/line_classification'/classified['run_id']/'manifest.json'
            if self.svtr is not None:
                from src.svtr.pipeline import run_svtr
                recognized = stage('svtr', run_svtr, manifest, root, 'svtr-'+run_id,
                                   recognizer=self.svtr, tolerate_region_errors=True)
                manifest = root/'outputs/svtr'/recognized['run_id']/'manifest.json'
            _, _, _, pages, inventory, provenance, issues = load_inputs(root, manifest)
            if self.svtr is None:
                for page in pages:
                    for line in page['lines']:
                        line['svtr'] = {'text':None, 'confidence':None, 'status':'skipped',
                                        'skip_reason':'SVTR_DISABLED', 'issues':[]}
            doc = stage('construct', construct_document, pages, source_inventory=inventory,
                        selection_policy='preserve_predictions')
            doc['issues'].extend(issues)
            refresh_summary(doc)
            doc.update(run_id=run_id, source_manifests=provenance)
            doc['pipeline'] = {'timings':timings, 'models':deepcopy(self.describe()),
                               'config_sha256':fingerprint(self.config),
                               'artifacts':{'ephemeral':not keep, 'root':str(root) if keep else None}}
            validate_document(doc)
            if doc['status'] == 'failed':
                raise PipelineError('CONSTRUCT_FAILED', 'Document could not be assembled', diagnostics={'issues':doc['issues']})
            if keep:
                write_json_exclusive(root / "document.json", doc)
            return doc
        except PipelineError:
            raise
        except Exception as error:
            raise PipelineError('OCR_STAGE_FAILED', 'OCR input/stage failed',
                                diagnostics={'error_type':type(error).__name__}) from error
