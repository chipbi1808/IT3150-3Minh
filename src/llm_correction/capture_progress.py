"""Durable, exclusively owned capture inventory. No image bytes or credentials."""
from contextlib import contextmanager
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import tempfile
from uuid import uuid4

from jsonschema import Draft202012Validator
from src.contracts.io import read_json, write_json_exclusive, output_path

SCHEMA = Path(__file__).resolve().parents[2] / 'schemas/exam_capture.schema.json'


def digest(data):
    return sha256(data).hexdigest()


def atomic_json(path, value):
    content = (json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2)+'\n').encode()
    fd, temporary = tempfile.mkstemp(prefix='.progress-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(content); stream.flush(); os.fsync(stream.fileno())
        os.replace(temporary, path)
        # Commit the directory entry as well as file bytes before another request.
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try: os.fsync(directory)
        finally: os.close(directory)
    finally:
        if os.path.exists(temporary): os.unlink(temporary)


def validate_progress(value):
    if next(Draft202012Validator(read_json(SCHEMA)).iter_errors(value), None) is not None:
        raise ValueError('Invalid capture progress schema')
    for index,row in enumerate(value['images'],1):
        if (row['index'] != index or row['source_json'] != f'ocr/page-{index:04}.json'
                or row['status']=='succeeded' and not row['response_sha256']):
            raise ValueError('Invalid capture response identity/hash')
    return value


@contextmanager
def capture_store(output, images, order, document_id, *, resume=False):
    output = Path(output)
    if output.is_symlink(): raise ValueError('Capture output must not be a symlink')
    if not resume:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.mkdir()
        (output/'ocr').mkdir(); (output/'errors').mkdir()
        run_id = uuid4().hex
        write_json_exclusive(output/'.capture-owner.json', {'schema_version':1, 'run_id':run_id})
    elif not output.is_dir() or not (output/'.capture-owner.json').is_file():
        raise ValueError('Resume requires an existing capture directory')
    lock_path = output_path(output, '.capture.lock')
    with lock_path.open('a+b') as lock:
        try: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError: raise RuntimeError('CAPTURE_BUSY: another capture owns this run') from None
        owner = read_json(output_path(output, '.capture-owner.json'))
        inventory = [{'index':i, 'name':name, 'image_sha256':digest(images[name])}
                     for i,name in enumerate(order,1)]
        if resume:
            progress = validate_progress(read_json(output_path(output, 'exam-progress.json')))
            if (owner != {'schema_version':1, 'run_id':progress['run_id']}
                    or progress['document_id'] != document_id
                    or [{k:row[k] for k in ('index','name','image_sha256')} for row in progress['images']] != inventory):
                raise ValueError('Resume input/ownership mismatch; keep this run and create a new one')
        else:
            progress = {'schema_version':1, 'run_id':owner['run_id'], 'document_id':document_id,
                        'status':'partial', 'images':[{**row,'status':'pending','attempts':0,
                        'source_json':f"ocr/page-{row['index']:04}.json", 'response_sha256':None,
                        'error_code':None} for row in inventory], 'model_fingerprint':None}
            save_progress(output, progress)
        try:
            yield output, progress
        except OSError:
            progress['status']='blocked'
            for row in progress['images']:
                if row['status']=='running': row.update(status='unknown_outcome',error_code='CAPTURE_STORAGE_ERROR')
                elif row['status']=='pending': row.update(status='blocked',error_code='CAPTURE_STORAGE_ERROR')
            try: save_progress(output,progress)
            except OSError: pass  # The previous atomic inventory and responses still exist.
            raise RuntimeError('OCR_CAPTURE_STORAGE_FAILED: keep the output directory and resume after fixing storage') from None


def save_progress(output, progress):
    validate_progress(progress)
    atomic_json(output_path(output, 'exam-progress.json'), progress)
