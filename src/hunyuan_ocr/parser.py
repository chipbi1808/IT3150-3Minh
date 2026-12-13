"""Strict JSON plus opt-in context-based LaTeX escape normalization.

This does not interpret LaTeX. Arbitrary control words are supported in bounded math; ambiguous encoding is refused.
"""
from copy import deepcopy
import re

from src.contracts.io import loads_json
from .adapter import pixel_box
from .errors import OCRError

from .normalization import normalize


def parse_model_output(raw, *, mode='strict', generation=None):
    if not isinstance(raw, str) or mode not in ('strict','guarded'):
        raise OCRError('INVALID_MODEL_OUTPUT', 'Expected text and a supported parser mode')
    if generation and generation.get('truncated'):
        raise OCRError('OUTPUT_TRUNCATED', 'Model output was truncated at the token limit')
    text = raw.strip()
    base = len(raw)-len(raw.lstrip())
    if text.startswith('```'):
        fence = re.fullmatch(r'```(?:json)?\s*\n?([\s\S]*?)\s*```', text)
        if fence is None:
            raise OCRError('INVALID_JSON', 'Incomplete Markdown fence')
        base += fence.start(1)
        text = fence.group(1)
    fixed, events = normalize(text, mode=mode, base=base)
    try:
        rows = loads_json(fixed)
        if not isinstance(rows,list):
            raise ValueError('Expected array')
        lines = []
        for row in rows:
            if not isinstance(row,dict) or not isinstance(row.get('text'),str) or not isinstance(row.get('box'),list):
                raise ValueError('Invalid region')
            box = row['box']
            if any(type(v) not in (int,float) or not -10 <= v <= 1010 for v in box):
                raise ValueError('Box outside supported tolerance')
            clipped, _, warnings = pixel_box(box,(1000,1000))
            result = {'box':clipped,'text':row['text']}
            if warnings:
                result.update(original_box=deepcopy(box),warnings=warnings)
            lines.append(result)
    except (ValueError, TypeError, OverflowError) as error:
        raise OCRError('INVALID_MODEL_JSON', 'Invalid Hunyuan JSON/geometry/LaTeX; raw output retained') from error
    return {'raw_output':raw, 'fixed_output':fixed, 'lines':lines,
            'repair_events':events, 'generation':generation or {}, 'parser_mode':mode}
