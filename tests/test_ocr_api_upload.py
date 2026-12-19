from io import BytesIO
from PIL import Image
import pytest
from fastapi.testclient import TestClient
from src.ocr_server.app import create_app
from src.ocr_pipeline import OCRPipeline
from src.document_construct.validation import validate_document
from tests.test_ocr_pipeline import Hunyuan,image_bytes


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv('OCR_API_KEY','unit-test-key')
    instances=[]
    def factory(config):
        p=OCRPipeline(config,hunyuan_client=Hunyuan());instances.append(p);return p
    app=create_app({'ocr':{'use_svtr':False},'server':{'max_bytes':4096,'max_pixels':1_000_000}},pipeline_factory=factory)
    with TestClient(app) as client:yield client,instances


def post(client,data=None,**kwargs):
    return client.post('/ocr',files={'image':('ignored.png',image_bytes() if data is None else data,'image/png')},
                       headers={'Authorization':'Bearer unit-test-key'},**kwargs)


def test_upload_returns_construct_json_and_cleans_images(api,caplog):
    client,instances=api
    response=post(client)
    assert response.status_code==200,response.text
    document=response.json();validate_document(document)
    assert document['pages'][0]['lines'][0]['hunyuan_content']=='Tiếng Việt'
    assert not instances[0].last_workspace.exists()
    assert 'Tiếng Việt' not in caplog.text and 'unit-test-key' not in caplog.text
    assert response.headers['cache-control']=='no-store'


@pytest.mark.parametrize('data,expected',[(b'',400),(b'not image',400),(b'x'*4097,413),(image_bytes()[:30],400)],ids=['empty','invalid','bytes','truncated'])
def test_invalid_uploads(api,data,expected):
    response=post(api[0],data)
    assert response.status_code==expected,response.text
    assert 'error' in response.json()


def test_auth_missing_file_pixels_and_format(api):
    client,_=api
    assert client.post('/ocr',files={'image':('x.png',image_bytes(),'image/png')}).status_code==401
    assert client.post('/ocr',headers={'Authorization':'Bearer wrong'}).status_code==401
    assert client.post('/ocr',headers={'Authorization':'Bearer unit-test-key'}).status_code==400
    stream=BytesIO();Image.new('RGB',(1100,1000)).save(stream,format='PNG')
    assert post(client,stream.getvalue()).status_code==413
    stream=BytesIO();Image.new('RGB',(10,10)).save(stream,format='GIF')
    assert post(client,stream.getvalue()).status_code==415
    assert client.post('/ocr',files={'image':('fake.jpg',image_bytes(),'image/jpeg')},
        headers={'Authorization':'Bearer unit-test-key'}).status_code==415


def test_request_body_is_bounded_before_multipart_spooling(api):
    client,_=api
    data=b'x'*80000
    response=client.post('/ocr',content=data,headers={'Content-Type':'multipart/form-data; boundary=xx',
                         'Authorization':'Bearer unit-test-key'})
    assert response.status_code==413


def test_malformed_multipart_has_the_same_structured_error_envelope(api):
    response=api[0].post('/ocr',content=b'broken multipart',headers={
        'Content-Type':'multipart/form-data; boundary=xxx','Authorization':'Bearer unit-test-key'})
    assert response.status_code==400
    assert response.json()['error']['code']=='INVALID_REQUEST'
