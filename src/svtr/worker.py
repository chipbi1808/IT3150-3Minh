"""Persistent SVTR process. Private inherited socket, no listening network port."""
import argparse
import base64
import os
import socket
from time import perf_counter

from .worker_protocol import VERSION, receive, send
from src.contracts.startup import startup_diagnostics


def serve(channel, *, factory=None):
    model = None
    audit_libraries = factory is None
    checked_libraries = False
    try:
        while True:
            try:
                request = receive(channel, 24 * 3600)
            except EOFError:
                return
            identifier = request.get('id')
            try:
                if request.get('version') != VERSION or type(identifier) is not int:
                    raise ValueError('Invalid worker protocol')
                operation = request.get('op')
                if operation == 'init' and model is None:
                    if factory is None:
                        from .model import SVTRRecognizer
                        factory = SVTRRecognizer
                    start = perf_counter()
                    model = factory(request['model_path'], device=request['device'])
                    loading = perf_counter() - start
                    result = {**model.describe(), 'worker': {
                        'pid': os.getpid(), 'model_loading_seconds': loading}}
                elif operation == 'recognize' and model is not None:
                    result = model.recognize_bytes(
                        base64.b64decode(request['data'], validate=True),
                        input_path=request.get('input_path'))
                    if audit_libraries and not checked_libraries and model.device != 'cpu':
                        from .worker_runtime import inspect_libraries
                        inspect_libraries()
                        checked_libraries = True
                elif operation == 'diagnostics' and model is not None:
                    from .worker_runtime import runtime_evidence
                    result = runtime_evidence(model.device)
                elif operation == 'verify' and model is not None:
                    from .verify import verify_recognizer
                    result = verify_recognizer(model)
                else:
                    raise ValueError('Invalid worker operation/state')
                response = {'version': VERSION, 'id': identifier, 'ok': True, 'result': result}
            except Exception as error:
                # Do not echo crop bytes, predictions or arbitrary exception messages.
                response = {'version': VERSION, 'id': identifier, 'ok': False,
                            'error': type(error).__name__}
                if request.get('op')=='init':
                    response['startup']=startup_diagnostics(error)
            send(channel, response, 120)
            if not response['ok']:
                return
    finally:
        if model is not None and callable(getattr(model, 'close', None)):
            model.close()
        channel.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fd', type=int, required=True)
    args = parser.parse_args()
    # Linux parent-death signal also covers an abruptly killed API parent.
    import ctypes
    import signal
    if ctypes.CDLL(None).prctl(1, signal.SIGTERM, 0, 0, 0) != 0 or os.getppid() == 1:
        raise RuntimeError('Cannot bind worker lifetime to parent')
    serve(socket.socket(fileno=args.fd))


if __name__ == '__main__':
    main()
