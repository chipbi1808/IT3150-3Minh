import pytest
from src.ocr_pipeline.presets import preset_config
from src.ocr_pipeline import OCRPipeline
from tests.test_ocr_pipeline import Hunyuan,SVTR,image_bytes


def test_two_presets_only_change_svtr_and_retain_originals():
    a=preset_config('base');b=preset_config('base_svtr')
    assert a['hunyuan']==b['hunyuan']
    assert not a['ocr']['use_svtr'] and b['ocr']['use_svtr']
    docs=[]
    for config in [a,b]:
        h,s=Hunyuan(),SVTR()
        doc=OCRPipeline(config,hunyuan_client=h,svtr_recognizer=s).run(image_bytes())
        assert s.calls==2*int(config['ocr']['use_svtr']) and h.calls==1
        mixed=doc['pages'][0]['lines'][2]
        assert mixed['svtr']['status']==('ok' if config['ocr']['use_svtr'] else 'skipped')
        assert mixed['construct']['selected_content']=='Có $a$'
        assert doc['pipeline']['config_sha256'] and doc['pipeline']['timings']['hunyuan']>=0
        docs.append(doc)
    assert [l['hunyuan_content'] for l in docs[0]['pages'][0]['lines']]==[l['hunyuan_content'] for l in docs[1]['pages'][0]['lines']]
    with pytest.raises(ValueError):preset_config('base_llm')
