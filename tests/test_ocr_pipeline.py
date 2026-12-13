"""Real stage integration with injected models, no model downloads or GPU."""
import json
from io import BytesIO

from PIL import Image
import pytest
from src.hunyuan_ocr.client import APIResponse
from src.ocr_pipeline import OCRPipeline
from src.ocr_pipeline.errors import PipelineError
from src.document_construct.validation import validate_document


class Hunyuan:
    def __init__(self, texts=None, fail=False):
        self.texts=texts if texts is not None else ['Tiếng Việt','$x^2$','Có $a$']
        self.fail=fail
        self.calls=0
    def describe(self):return {'mode':'mock','device':'cpu'}
    def recognize(self,png):
        self.calls+=1
        rows=[{'box':[10,10+i*200,900,150+i*200],'text':s} for i,s in enumerate(self.texts)]
        body={'raw_output':json.dumps(rows,ensure_ascii=False),'lines':rows}
        if self.fail:body={'raw_output':'broken JSON','parse_error':{'code':'INVALID_JSON'}}
        return APIResponse(json.dumps(body).encode(),502 if self.fail else 200,.01)


class SVTR:
    def __init__(self,fail=False):self.calls=0;self.fail=fail
    def describe(self):return {'device':'cpu','model':'fake_svtr'}
    def recognize_bytes(self,data,**kwargs):
        self.calls+=1
        if self.fail:raise RuntimeError('countercheck broke')
        return {'text':'SVTR Việt','confidence':.9,'status':'ok','issues':[],
                'elapsed_seconds':.01,'preprocessing':None,'model_input':None}


def image_bytes():
    stream=BytesIO();Image.new('RGB',(600,800),'white').save(stream,format='PNG');return stream.getvalue()


@pytest.mark.parametrize('use_svtr',[False,True])
def test_real_stages_keep_predictions_formula_order_and_geometry(use_svtr):
    h,s=Hunyuan(),SVTR()
    pipeline=OCRPipeline({'ocr':{'use_svtr':use_svtr}},hunyuan_client=h,svtr_recognizer=s)
    document=pipeline.run(image_bytes())
    validate_document(document)
    lines=document['pages'][0]['lines']
    assert [l['label'] for l in lines]==['text','formula','mixed']
    assert [l['reading_order'] for l in lines]==[1,2,3]
    assert lines[0]['hunyuan_content']=='Tiếng Việt'
    assert lines[0]['svtr']['text']==('SVTR Việt' if use_svtr else None)
    assert lines[0]['construct']['selected_content']=='Tiếng Việt'
    assert lines[1]['svtr']['text'] is None and lines[1]['hunyuan_content']=='$x^2$'
    assert lines[2]['svtr']['text']==('SVTR Việt' if use_svtr else None)
    assert lines[2]['svtr']['status']==('ok' if use_svtr else 'skipped')
    assert lines[2]['construct']['selected_content']=='Có $a$'
    assert all(l['source_polygon'] for l in lines)
    assert document['pipeline']['artifacts']['ephemeral'] is True
    assert s.calls==2*int(use_svtr)


def test_failed_countercheck_retains_complete_document():
    document=OCRPipeline(hunyuan_client=Hunyuan(),svtr_recognizer=SVTR(True)).run(image_bytes())
    assert document['status']=='review_required' and document['is_complete']
    line=document['pages'][0]['lines'][0]
    assert line['svtr']['text'] is None and line['svtr']['issues']
    assert line['construct']['selected_content']=='Tiếng Việt'
    validate_document(document)


def test_bad_hunyuan_keeps_diagnostic_without_fake_empty_document():
    pipeline=OCRPipeline({'ocr':{'use_svtr':False}},hunyuan_client=Hunyuan(fail=True))
    with pytest.raises(PipelineError) as error:pipeline.run(image_bytes())
    assert error.value.code=='HUNYUAN_FAILED'
    assert 'broken JSON' in json.dumps(error.value.diagnostics)


def test_empty_response_is_explicit_no_content():
    doc=OCRPipeline({'ocr':{'use_svtr':False}},hunyuan_client=Hunyuan([])).run(image_bytes())
    assert doc['pages'][0]['content_status']=='no_content' and doc['is_complete']
