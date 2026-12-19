"""Read-only OCR evidence, with symmetric character-length source preference."""

import math
import unicodedata

MIN_SVTR_LENGTH_RATIO = 0.8


def _character_length(text):
    return len(''.join(unicodedata.normalize('NFC', text).split()))


def correction_sources(line):
    """Return optional context; never replace the original or grant edit rights."""
    prediction = line.get('svtr')
    if (line.get('label') not in ('text', 'mixed') or not isinstance(prediction, dict)
            or prediction.get('status') != 'ok' or not isinstance(prediction.get('text'), str)
            or not prediction['text'].strip()):
        return None
    hunyuan, svtr = line['hunyuan_content'], prediction['text']
    lengths = _character_length(hunyuan), _character_length(svtr)
    ratio = min(lengths) / max(lengths) if max(lengths) else 0.0
    confidence = prediction.get('confidence')
    if type(confidence) not in (int, float) or not math.isfinite(confidence) or not 0 <= confidence <= 1:
        confidence = None
    return {'hunyuan': hunyuan, 'svtr': svtr,
            'preferred_source': 'svtr' if ratio >= MIN_SVTR_LENGTH_RATIO else 'hunyuan',
            'char_length_ratio': round(ratio, 4), 'svtr_confidence': confidence}
