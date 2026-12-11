from PIL import Image
import pytest
from src.hunyuan_ocr.images import resize_for_inference, add_source_geometry
from src.ocr_pipeline.config import load_config
from src.hunyuan_ocr.adapter import adapt_lines


@pytest.mark.parametrize('size', [(8000,100),(4000,3000),(100,8000),(10,20)])
def test_resize_uses_actual_sizes_without_modifying_crop_source(size):
    image=Image.new('RGB',size)
    resized=resize_for_inference(image,load_config()['hunyuan'])
    assert image.size==size
    assert max(resized.size)<=1600 and resized.width*resized.height<=1048576
    line=adapt_lines({'lines':[{'box':[100,100,900,900],'text':'Tiếng Việt'}]},size,'page')[0]
    assert image.crop(line['bbox']).size==(line['bbox'][2]-line['bbox'][0],line['bbox'][3]-line['bbox'][1])


def test_rotation_maps_all_corners_to_original_enclosing_box():
    line={'bbox':[10,20,30,40]}
    add_source_geometry([line],[[0,-1,100],[1,0,0],[0,0,1]])
    assert line['source_polygon']==[[80,10],[80,30],[60,30],[60,10]]
    assert line['source_bbox']==[60,10,80,30]
