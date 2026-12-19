"""Bound request bodies before multipart spooling; verify decoded image metadata."""
from io import BytesIO
import secrets
import warnings
from uuid import uuid4

from PIL import Image
from fastapi.responses import JSONResponse


def api_error(code, message, status, diagnostics=None):
    body={'error':{'code':code,'message':message,'request_id':uuid4().hex}}
    if diagnostics:body['error']['diagnostics']=diagnostics
    return JSONResponse(body,status_code=status,headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})


class UploadError(ValueError):
    def __init__(self,code,message,status):
        super().__init__(message);self.code=code;self.status=status


def validate_image(data,content_type,limits):
    if len(data)>limits['max_bytes']:
        raise UploadError('IMAGE_TOO_LARGE','Image exceeds byte limit',413)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error',Image.DecompressionBombWarning)
            with Image.open(BytesIO(data)) as image:
                mime={'PNG':'image/png','JPEG':'image/jpeg'}.get(image.format)
                if mime is None or content_type != mime:
                    raise UploadError('UNSUPPORTED_IMAGE','Expected PNG/JPEG with matching media type',415)
                if image.width*image.height>limits['max_pixels']:
                    raise UploadError('IMAGE_TOO_LARGE','Image exceeds pixel limit',413)
                image.verify()
    except UploadError:
        raise
    except (Image.DecompressionBombError,Image.DecompressionBombWarning):
        raise UploadError('IMAGE_TOO_LARGE','Image exceeds decoder safety limit',413) from None
    except (OSError,ValueError,SyntaxError):
        raise UploadError('INVALID_IMAGE','Image cannot be decoded',400) from None


class UploadLimitMiddleware:
    def __init__(self,app,*,state,limit):
        self.app=app;self.state=state;self.limit=limit+65536  # bounded multipart overhead

    async def __call__(self,scope,receive,send):
        if scope['type']!='http' or scope['path']!='/ocr' or scope['method']!='POST':
            return await self.app(scope,receive,send)
        headers=dict(scope['headers'])
        error=None
        if self.state.pipeline is None:
            error=api_error('NOT_READY','OCR models are not ready',503)
        elif not secrets.compare_digest(headers.get(b'authorization',b''),('Bearer '+self.state.api_key).encode()):
            error=api_error('UNAUTHORIZED','Invalid API key',401)
        if error is not None:
            return await error(scope,receive,send)
        chunks=[];length=0
        while True:
            message=await receive()
            if message['type']=='http.disconnect':return
            chunk=message.get('body',b'');length+=len(chunk)
            if length>self.limit:
                return await api_error('IMAGE_TOO_LARGE','Request exceeds byte limit',413)(scope,receive,send)
            chunks.append(chunk)
            if not message.get('more_body',False):break
        body=b''.join(chunks);del chunks
        first=True
        async def replay():
            nonlocal first
            if first:
                first=False
                return {'type':'http.request','body':body,'more_body':False}
            return await receive()
        await self.app(scope,replay,send)
