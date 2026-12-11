"""One worker, one reusable OCR pipeline. No inference logic lives here."""
from contextlib import asynccontextmanager
import os

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from src.ocr_pipeline import OCRPipeline
from src.ocr_pipeline.config import load_config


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

    @app.get('/health')
    def health():
        pipeline=app.state.pipeline
        if pipeline is None:
            return JSONResponse({'status':'not_ready','models':{}},status_code=503)
        return {'status':'ready','models':pipeline.describe(),
                'readiness':{'hunyuan':True,'svtr':configuration['ocr']['use_svtr']}}

    return app
