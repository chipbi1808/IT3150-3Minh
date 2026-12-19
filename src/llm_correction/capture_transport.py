"""Finite HTTP waits. Lost responses never trigger an implicit inference retry."""
from time import monotonic, sleep
import requests
from src.contracts.io import loads_json

MAX_RESPONSE = 32 * 1024 * 1024


def response_bytes(response, *, deadline=None):
    data = bytearray()
    for chunk in response.iter_content(chunk_size=1 if deadline is not None else 8192):
        if deadline is not None and monotonic() >= deadline: raise requests.ReadTimeout('Response deadline exceeded')
        data.extend(chunk)
        if len(data) > MAX_RESPONSE: raise ValueError('OCR_RESPONSE_TOO_LARGE')
    return bytes(data)


def health(session, origin, key, timeout=10):
    deadline = monotonic()+timeout
    try:
        with session.get(origin.rstrip('/')+'/health', headers={'Authorization':'Bearer '+key},
                         timeout=(min(10,timeout),timeout), allow_redirects=False, stream=True) as response:
            if response.status_code not in (200,503): return None
            return loads_json(response_bytes(response,deadline=deadline).decode())
    except (requests.RequestException, ValueError, UnicodeError, AttributeError):
        return None


def wait_idle(session, origin, key, deadline):
    first = True
    while first or monotonic() < deadline:
        first = False
        state = health(session, origin, key, min(10, max(.001, deadline-monotonic())))
        if not isinstance(state, dict): return False
        if state.get('status') == 'ready' and state.get('activity') == 'idle': return monotonic() <= deadline
        if state.get('activity') not in ('busy','recovering'): return False
        sleep(min(2, max(0,deadline-monotonic())))
    return False


def not_accepted(status, data):
    try: code = loads_json(data.decode()).get('error',{}).get('code')
    except (ValueError, UnicodeError, AttributeError): return False
    return (status == 429 and code == 'OCR_BUSY') or (status == 503 and code in (
        'OCR_RECOVERING','OCR_UNAVAILABLE','PIPELINE_UNAVAILABLE'))
