"""Private Linux child registrations, bound to the supervisor's owned run."""
import json
import os
from pathlib import Path


def start_time(pid):
    try: return Path(f'/proc/{pid}/stat').read_text().rsplit(') ',1)[1].split()[19]
    except (OSError, IndexError): return None


def register_child(pid):
    path=os.environ.get('OCR_PROCESS_REGISTRY_PATH')
    owner=os.environ.get('OCR_PROCESS_OWNER')
    if not path or not owner: return
    parent=os.getpid()
    record={'owner':owner,'pid':pid,'start_time':start_time(pid),
            'parent_pid':parent,'parent_start_time':start_time(parent)}
    if record['start_time'] is None: return
    with open(path,'a') as stream:
        stream.write(json.dumps(record)+'\n');stream.flush();os.fsync(stream.fileno())
