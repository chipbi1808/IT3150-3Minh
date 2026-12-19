"""Keep model resize separate from source crops and map all bbox corners."""
import math
from PIL import Image
from src.preprocessing.geometry import map_bbox


def resize_for_inference(image, config):
    w, h = image.size
    scale = min(1.0, math.sqrt(config['max_pixels'] / (w * h)), config['max_side'] / max(w, h))
    size = (max(1, int(w * scale)), max(1, int(h * scale)))
    return image.resize(size, Image.Resampling.LANCZOS) if scale < 1 else image.copy()



def add_source_geometry(lines, normalized_to_source):
    if normalized_to_source is not None:
        for line in lines:
            polygon, box = map_bbox(normalized_to_source, line['bbox'])
            line.update(source_polygon=polygon, source_bbox=box)
