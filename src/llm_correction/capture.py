"""Ordered notebook capture with durable progress and explicit resume."""
import math
import re
from pathlib import Path
from time import monotonic, sleep
from urllib.parse import urlsplit

import requests

from src.contracts.io import loads_json, read_json, output_path, fingerprint, write_bytes_exclusive, write_json_exclusive
from .inputs import load_exam, validate_source_document
from .capture_progress import capture_store, digest, save_progress
from .capture_transport import response_bytes, wait_idle, not_accepted, health

MIME = {".png":"image/png", ".jpg":"image/jpeg", ".jpeg":"image/jpeg"}


def _validate(images, image_order, document_id, base_url, api_key, read_timeout):
    if (not isinstance(images, dict) or not images or not isinstance(image_order, list)
            or any(not isinstance(n, str) for n in image_order)
            or len(set(image_order)) != len(images) or len(image_order) != len(images)
            or set(image_order) != set(images)):
        raise ValueError("Declare each uploaded image exactly once, in exam page order")
    for name, data in images.items():
        if (not isinstance(name, str) or Path(name).name != name or "\\" in name
                or Path(name).suffix.lower() not in MIME or not isinstance(data, bytes)
                or not 0 < len(data) <= 15 * 1024 * 1024):
            raise ValueError("Expected PNG/JPEG upload basenames and nonempty bytes up to 15 MiB")
    if not isinstance(document_id, str) or not document_id.strip():
        raise ValueError("A document_id is required")
    url = urlsplit(base_url)
    if (not url.hostname or url.username or url.password or url.query or url.fragment
            or url.path not in ("", "/") or url.scheme not in ("http", "https")
            or (url.scheme == "http" and url.hostname not in ("127.0.0.1", "localhost", "::1"))):
        raise ValueError("Use an HTTPS OCR origin or local HTTP origin without URL credentials")
    if (not isinstance(api_key, str) or not api_key
            or any(ord(c) < 33 or ord(c) == 127 for c in api_key)
            or type(read_timeout) not in (int, float) or not math.isfinite(read_timeout) or read_timeout <= 0):
        raise ValueError("Invalid OCR key or read timeout")


def _identity(value):
    if isinstance(value,dict):
        return {key:_identity(item) for key,item in value.items() if key not in
                ('available','worker','pid','model_loading_seconds','loading_seconds')}
    if isinstance(value,list): return [_identity(item) for item in value]
    return value


def _model_fingerprint(document):
    pipeline = document.get('pipeline')
    return fingerprint({'models':_identity(pipeline.get('models')), 'config':pipeline.get('config_sha256')}) if pipeline else None


def _adopt(output, progress, row):
    path = output_path(output, row['source_json'])
    if not path.exists():
        if row['status'] == 'succeeded': raise ValueError('Saved OCR response is missing')
        if row['status'] == 'running': row['status'] = 'unknown_outcome'
        return
    data = path.read_bytes()
    if row['response_sha256'] and row['response_sha256'] != digest(data):
        raise ValueError('Saved OCR response hash mismatch')
    document = loads_json(data.decode()); validate_source_document(document)
    model = _model_fingerprint(document)
    if progress['model_fingerprint'] and model != progress['model_fingerprint']:
        raise ValueError('OCR model/config mismatch; create a new run')
    progress['model_fingerprint'] = model
    row.update(status='succeeded', response_sha256=digest(data), error_code=None)


def _error(output, row, code, raw=None, key=None):
    # Error bodies are bounded and scrubbed; never persist request headers.
    path = output_path(output, f"errors/image-{row['index']:04}")
    path.mkdir(exist_ok=True)
    write_json_exclusive(path/f"attempt-{row['attempts']:04}.json", {'code':code})
    if raw is not None:
        text=raw.decode('utf-8',errors='replace')
        if key: text=text.replace(key,'[REDACTED]')
        text=re.sub(r'(?i)Bearer\s+[^\s\"\']+', 'Bearer [REDACTED]', text)
        text=re.sub(r'(?i)(\"(?:api_key|token|secret|password)\"\s*:\s*)\"[^\"]*\"',r'\1\"[REDACTED]\"',text)
        write_bytes_exclusive(path/f"attempt-{row['attempts']:04}.response.txt",text.encode()[:65536])
    row['error_code'] = code


def capture_exam_run(images, image_order, *, document_id, base_url, api_key, output_dir,
                     session=None, read_timeout=600, wait_timeout=600, resume=False, retry_failed=False):
    """Save every valid image; incomplete runs retain an inventory, never a fake manifest.

    Resume validates original bytes/order and skips committed successes. Retrying
    failed/unknown images requires retry_failed=True and health-confirmed idle.
    """
    _validate(images, image_order, document_id, base_url, api_key, read_timeout)
    if type(wait_timeout) not in (int,float) or not math.isfinite(wait_timeout) or wait_timeout <= 0:
        raise ValueError('Invalid wait timeout')
    owned = session is None
    transport = requests.Session() if owned else session
    if owned: transport.trust_env = False
    try:
        with capture_store(output_dir, images, image_order, document_id, resume=resume) as (output, progress):
            for row in progress['images']: _adopt(output, progress, row)
            save_progress(output,progress)
            # Check model/config before mixing saved output with a newly loaded server.
            if resume and progress['model_fingerprint'] and any(r['status'] != 'succeeded' for r in progress['images']):
                state = health(transport, base_url, api_key)
                current = fingerprint({'models':_identity(state.get('models')), 'config':state.get('config_sha256')}) if state else None
                if current != progress['model_fingerprint']:
                    raise ValueError('Cannot confirm unchanged OCR model/config; create a new run')
            blocked = False
            save_progress(output, progress)
            for row in progress['images']:
                if row['status'] == 'succeeded': continue
                deadline = None
                def idle():
                    nonlocal deadline
                    if deadline is None: deadline=monotonic()+wait_timeout
                    return wait_idle(transport,base_url,api_key,deadline)
                if resume and row['status'] in ('failed','unknown_outcome'):
                    if not retry_failed:
                        if row['status']=='unknown_outcome' and not idle():
                            blocked=True; break
                        continue
                    if not idle():
                        blocked = True; break
                row.update(status='pending', error_code=None)
                while True:
                    row['status'] = 'running'; row['attempts'] += 1
                    save_progress(output, progress)
                    try:
                        name = row['name']
                        with transport.post(base_url.rstrip('/')+'/ocr',
                                files={'image':(name,images[name],MIME[Path(name).suffix.lower()])},
                                headers={'Authorization':'Bearer '+api_key}, timeout=(10,read_timeout),
                                allow_redirects=False, stream=True) as response:
                            status = response.status_code
                            data = response_bytes(response)
                    except requests.RequestException:
                        row['status'] = 'unknown_outcome'
                        _error(output,row,'OCR_UNKNOWN_OUTCOME'); save_progress(output,progress)
                        if not idle(): blocked = True
                        break
                    except (ValueError, UnicodeError):
                        row['status']='failed'; _error(output,row,'OCR_RESPONSE_TOO_LARGE')
                        break
                    if status != 200:
                        code = f'OCR_HTTP_{status}'
                        if status in (401,403):
                            row['status']='blocked'; _error(output,row,code,data,api_key); blocked=True; break
                        if status in (429,503):
                            if not not_accepted(status,data):
                                row['status']='unknown_outcome'; _error(output,row,code,data,api_key)
                                if not idle(): blocked=True
                                break
                            if deadline is None: deadline=monotonic()+wait_timeout
                            if row['attempts']>1: sleep(min(2,max(0,deadline-monotonic())))
                            if monotonic() < deadline and idle():
                                continue
                            row['status']='blocked'; _error(output,row,code,data,api_key); blocked=True; break
                        row['status']='failed'; _error(output,row,code,data,api_key)
                        if status == 504 and not idle(): blocked=True
                        break
                    try:
                        document = loads_json(data.decode('utf-8')); validate_source_document(document)
                        model = _model_fingerprint(document)
                        if progress['model_fingerprint'] and model != progress['model_fingerprint']:
                            row['status']='blocked'; _error(output,row,'OCR_MODEL_CONFIG_CHANGED',data,api_key); blocked=True; break
                    except (ValueError, UnicodeError, TypeError):
                        row['status']='failed'; _error(output,row,'OCR_INVALID_RESPONSE',data,api_key); break
                    path = output_path(output,row['source_json'])
                    row['response_sha256'] = write_bytes_exclusive(path,data)
                    progress['model_fingerprint'] = model
                    row.update(status='succeeded',error_code=None)
                    break
                save_progress(output,progress)
                if blocked: break
            if blocked:
                for row in progress['images']:
                    if row['status'] == 'pending': row['status']='blocked'
            complete = all(r['status']=='succeeded' for r in progress['images'])
            progress['status'] = 'complete' if complete else 'blocked' if blocked else 'partial'
            manifest_path = output/'exam-input.json'
            if complete:
                manifest = {'document_id':document_id,'pages':[]}
                for row in progress['images']:
                    document = read_json(output_path(output,row['source_json']))
                    for page in document['pages']:
                        manifest['pages'].append({'page_index':len(manifest['pages'])+1,
                            'source_json':row['source_json'],'source_page_id':page['page_id']})
                if manifest_path.exists():
                    if read_json(output_path(output,'exam-input.json')) != manifest: raise ValueError('Manifest mismatch')
                else: write_json_exclusive(manifest_path,manifest)
                load_exam(manifest_path)
            elif manifest_path.exists():
                raise ValueError('Incomplete run has an unexpected complete manifest')
            save_progress(output,progress)
            return {'status':progress['status'],'progress_path':output/'exam-progress.json',
                    'manifest_path':manifest_path if complete else None,
                    'images':[{key:row[key] for key in ('index','name','status','attempts','error_code')}
                              for row in progress['images']],
                    'counts':{s:sum(r['status']==s for r in progress['images']) for s in
                              ('pending','running','succeeded','failed','unknown_outcome','blocked')}}
    finally:
        if owned: transport.close()


def capture_exam(*args, **kwargs):
    """Compatibility wrapper: return only a complete manifest, preserve partial files."""
    report = capture_exam_run(*args, **kwargs)
    if report['manifest_path'] is None:
        raise RuntimeError(f"OCR_CAPTURE_INCOMPLETE: progress saved at {report['progress_path']}")
    return report['manifest_path']
