"""Bounded, scrubbed diagnostics for model initialization, never OCR job text."""
import os
from pathlib import Path
import re
import traceback


_SECRET_NAMES = ('OCR_API_KEY','DEEPSEEK_API_KEY','NGROK_AUTHTOKEN','HF_TOKEN','HUGGING_FACE_HUB_TOKEN')


def _redact(text):
    text=text.encode('utf-8',errors='replace').decode('utf-8')
    for name in _SECRET_NAMES:
        value=os.environ.get(name)
        if value:
            if len(value)>=4: text=text.replace(value,'[REDACTED]')
            else: text=re.sub(r'(?<!\w)'+re.escape(value)+r'(?!\w)','[REDACTED]',text)
    text=re.sub(r'(?i)(https?://)[^/\s:@]+:[^/\s@]+@',r'\1[REDACTED]@',text)
    text=re.sub(r'(?i)\bBearer\s+[^\s\"\'<>]+','Bearer [REDACTED]',text)
    text=re.sub(r'(?i)\b((?:api[_-]?key|[A-Za-z0-9_]{0,64}token|secret|password)[\"\']?\s*[:=]\s*[\"\']?)[^\s\"\'&,;<>]+',
                lambda match:match.group(1)+'[REDACTED]',text)
    return re.sub(r'\bsk-[A-Za-z0-9_-]{8,}', '[REDACTED]',text)


def startup_diagnostics(error):
    """Only call during initialization, before any exam has been submitted."""
    trace=''.join(traceback.format_exception(type(error),error,error.__traceback__))
    return {'error_type':type(error).__name__, 'message':_redact(str(error))[:2048],
            'traceback':_redact(trace)[-16384:]}


def format_startup(details):
    if (not isinstance(details,dict) or any(not isinstance(details.get(key),str)
            for key in ('error_type','message','traceback'))):
        return 'Startup failure details unavailable'
    kind=details['error_type'][:96]
    if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',kind): kind='StartupError'
    return kind+': '+_redact(details['message'])[:2048]+'\n'+_redact(details['traceback'])[-16384:]


def read_startup_log(path):
    """Read only the tail; do not dump a whole runtime log into notebook output."""
    try:
        with Path(path).open('rb') as stream:
            stream.seek(0,2)
            stream.seek(max(0,stream.tell()-16384))
            text=stream.read(16384).decode('utf-8',errors='replace')
        return _redact('\n'.join(text.splitlines()[-80:]))[-20000:]
    except OSError:
        return 'Startup log unavailable'
