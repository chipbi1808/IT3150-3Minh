"""One worker, one reusable OCR pipeline. No inference logic lives here."""
from contextlib import asynccontextmanager
import os
from threading import Lock

from fastapi import FastAPI, File, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from src.ocr_pipeline import OCRPipeline
from src.ocr_pipeline.config import load_config
from src.ocr_pipeline.errors import PipelineError
from .uploads import UploadLimitMiddleware, UploadError, validate_image, api_error


class OCRBusy(RuntimeError):
    pass


def create_app(config=None, *, pipeline_factory=OCRPipeline):
    configuration = load_config(config if config is not None else os.environ.get('OCR_CONFIG'))
    configuration['artifacts']['keep'] = False  # Server never retains exam images.

    # FastAPI lifespan recommended for shared models:
    # https://fastapi.tiangolo.com/advanced/events/#lifespan
    @asynccontextmanager
    async def lifespan(app):
        key=os.environ.get('OCR_API_KEY','')
        if not key.strip() or not key.isascii():
            raise ValueError('OCR_API_KEY must be a nonempty ASCII environment value')
        app.state.api_key=key
        app.state.pipeline=pipeline_factory(configuration)
        try:
            yield
        finally:
            app.state.pipeline.close()
            app.state.pipeline=None

    app=FastAPI(title='OCR demo',lifespan=lifespan)
    app.state.pipeline=None
    app.state.config=configuration
    app.state.inference_lock=Lock()

    def execute(data):
        # Acquire/release in the worker, so caller cancellation cannot release a
        # GPU slot while the underlying synchronous model is still running.
        if not app.state.inference_lock.acquire(blocking=False):
            raise OCRBusy()
        try:
            return app.state.pipeline.run(data)
        finally:
            app.state.inference_lock.release()

    app.add_middleware(UploadLimitMiddleware,state=app.state,limit=configuration['server']['max_bytes'])

    @app.middleware('http')
    async def response_headers(request,call_next):
        response=await call_next(request)
        response.headers['Cache-Control']='no-store'
        response.headers['X-Content-Type-Options']='nosniff'
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request,error):
        return api_error('INVALID_REQUEST','Expected multipart image upload',400)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request,error):
        code='INVALID_REQUEST' if error.status_code==400 else 'HTTP_ERROR'
        return api_error(code,'Request could not be processed',error.status_code)

    @app.post('/ocr')
    async def ocr(image: UploadFile=File(...)):
        try:
            data=await image.read(configuration['server']['max_bytes']+1)
            validate_image(data,image.content_type,configuration['server'])
            return await run_in_threadpool(execute,data)
        except UploadError as error:
            return api_error(error.code,str(error),error.status)
        except OCRBusy:
            return api_error("OCR_BUSY","OCR is processing another image",429)
        except PipelineError as error:
            return api_error(error.code,str(error),502,error.diagnostics)
        except Exception:
            return api_error('OCR_INTERNAL_ERROR','OCR execution failed',500)
        finally:
            await image.close()

    @app.get('/health')
    def health():
        pipeline=app.state.pipeline
        if pipeline is None:
            return JSONResponse({'status':'not_ready','models':{}},status_code=503)
        return {'status':'ready','models':pipeline.describe(),
                'readiness':{'hunyuan':True,'svtr':configuration['ocr']['use_svtr']}}

    return app
