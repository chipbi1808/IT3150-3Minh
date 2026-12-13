"""Startup-only diagnostics are useful, bounded, and scrub credentials."""
import pytest
from src.contracts.startup import startup_diagnostics, format_startup, read_startup_log


def test_startup_exception_keeps_chain_without_secret_values(monkeypatch):
    monkeypatch.setenv('OCR_API_KEY','private-ocr-key')
    try:
        try: raise OSError('libcuda.so.1 missing; private-ocr-key; Bearer other-private-token')
        except OSError as cause: raise RuntimeError('model initialization failed') from cause
    except RuntimeError as error:
        details=startup_diagnostics(error)
    text=format_startup(details)
    assert 'libcuda.so.1' in text and 'OSError' in text and 'RuntimeError' in text
    assert 'private-ocr-key' not in text and 'other-private-token' not in text
    assert details['error_type']=='RuntimeError'


def test_startup_diagnostics_are_bounded_and_scrub_url_and_named_credentials():
    details=startup_diagnostics(ValueError('https://user:password@host/path?token=private-token api_key="private-api" ' + 'x'*100000))
    text=format_startup(details)
    assert len(text)<=20000
    assert 'private-token' not in text and 'private-api' not in text and 'user:password' not in text
    assert len(details['message'])<=2048 and len(details['traceback'])<=16384


@pytest.mark.parametrize('details',[None,[],{'error_type':False},{'message':{}},{'traceback':['private']}])
def test_malformed_startup_metadata_has_safe_fallback(details):
    assert format_startup(details)=='Startup failure details unavailable'


def test_log_reader_tails_and_scrubs_without_loading_entire_log(tmp_path,monkeypatch):
    monkeypatch.setenv('OCR_API_KEY','private-ocr-key')
    path=tmp_path/'server.log'
    path.write_text('old-line\n'*10000+'ValueError: libcuda.so.1 private-ocr-key\n')
    text=read_startup_log(path)
    assert 'libcuda.so.1' in text and 'private-ocr-key' not in text
    assert len(text)<=20000 and len(text.splitlines())<=80
    assert 'unavailable' in read_startup_log(tmp_path/'missing')
