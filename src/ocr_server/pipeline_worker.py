"""Persistent private OCR process. Only this child imports model runtimes."""
import argparse
import base64
import ctypes
import os
import signal
import socket

from src.contracts.ipc import VERSION, receive, send
from src.contracts.startup import startup_diagnostics
from src.ocr_pipeline.errors import PipelineError


def serve(channel, *, factory=None):
    # Bind even injected workers to the owning parent before initializing models.
    parent = os.getppid()
    if ctypes.CDLL(None).prctl(1, signal.SIGKILL, 0, 0, 0) != 0 or os.getppid() != parent or parent == 1:
        raise RuntimeError('Cannot bind OCR process lifetime to parent')
    pipeline = None
    try:
        while True:
            try: request = receive(channel,24*3600)
            except EOFError: return
            identifier = request.get('id')
            try:
                if request.get('version') != VERSION or type(identifier) is not int:
                    raise ValueError('Invalid OCR protocol')
                if request.get('op') == 'init' and pipeline is None:
                    if factory is None:
                        from src.ocr_pipeline import OCRPipeline
                        factory = OCRPipeline
                    pipeline = factory(request['config'])
                    result = {}
                elif request.get('op') == 'run' and pipeline is not None:
                    document = pipeline.run(base64.b64decode(request['data'],validate=True),
                                            workspace_parent=request['workspace_parent'])
                    result = {'document':document}
                else: raise ValueError('Invalid OCR worker state')
                result.update(models=pipeline.describe(),health=pipeline.health())
                response = {'version':VERSION,'id':identifier,'ok':True,'result':result}
            except PipelineError as error:
                response = {'version':VERSION,'id':identifier,'ok':False,
                            'error':{'code':error.code,'diagnostics':dict(error.diagnostics)}}
                if pipeline is not None:
                    response.update(models=pipeline.describe(),health=pipeline.health())
                if request.get('op')=='init':
                    response['error']['diagnostics']['startup']=startup_diagnostics(error)
            except Exception as error:
                response = {'version':VERSION,'id':identifier,'ok':False,
                            'error':{'code':'PIPELINE_FAILED','diagnostics':{}}}
                if request.get('op')=='init':
                    response['error']['diagnostics']['startup']=startup_diagnostics(error)
            send(channel,response,120)
            if not response['ok'] and response['error']['code']=='PIPELINE_FAILED': return
    finally:
        if pipeline is not None: pipeline.close()
        channel.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fd',type=int,required=True)
    args = parser.parse_args()
    serve(socket.socket(fileno=args.fd))


if __name__ == '__main__': main()
