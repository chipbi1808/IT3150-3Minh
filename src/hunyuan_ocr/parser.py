"""Strict JSON plus opt-in recovery of observed Hunyuan dollar-math escapes.

This does not interpret LaTeX. Unknown or ambiguous escapes are refused.
"""
from copy import deepcopy
import re

from src.contracts.io import loads_json
from .adapter import pixel_box
from .errors import OCRError

TEXT_STRING = re.compile(r'"text"\s*:\s*"((?:[^"\\]|\\[\s\S])*)"')
MATH = re.compile(r'\$\$[^$]*?\$\$|(?<!\$)\$(?!\$)[^$\n]*?\$(?!\$)')
# Only commands seen in OCR-style formulas; extend with a failing real-output fixture.
COMMANDS = frozenset('frac dfrac tfrac beta alpha text nu rho theta begin end sqrt left right geq geqslant leq cdot times pm sum int mathrm mathbb overline quad qquad in neq equiv'.split())


def _math_escapes(content, mode, base, events):
    chunks, previous = [], 0
    for math in MATH.finditer(content):
        # A dollar immediately following a backslash may be literal, not a delimiter.
        if math.start() and content[math.start()-1] == '\\':
            continue
        span = math.group()
        fixed, index = [], 0
        while index < len(span):
            if span[index] != '\\':
                fixed.append(span[index]); index += 1; continue
            end = index
            while end < len(span) and span[end] == '\\':
                end += 1
            count = end-index
            if count % 2 == 0:
                fixed.append(span[index:end]); index = end; continue
            if count != 1:
                raise OCRError('AMBIGUOUS_LATEX_ESCAPE', 'Ambiguous math backslash sequence')
            command = re.match(r'[A-Za-z]+', span[end:])
            name = command.group() if command else ''
            if end < len(span) and span[end] in '"/':
                fixed.append(span[index:end+1]); index = end+1; continue
            if name not in COMMANDS or mode != 'guarded':
                raise OCRError('UNSAFE_LATEX_ESCAPE', 'Math contains unescaped or ambiguous LaTeX')
            fixed.append('\\\\')
            events.append({'offset': base+math.start()+index, 'code':'LATEX_BACKSLASH_ESCAPED', 'command':name})
            index = end
        chunks.extend((content[previous:math.start()], ''.join(fixed)))
        previous = math.end()
    chunks.append(content[previous:])
    # A known raw command without complete dollar boundaries cannot be repaired.
    outside = MATH.sub('', content)
    if any(m.group(1) in COMMANDS for m in re.finditer(r'(?<!\\)\\([A-Za-z]+)', outside)):
        raise OCRError('AMBIGUOUS_LATEX_ESCAPE', 'LaTeX escape without complete math boundaries')
    return ''.join(chunks)


def parse_model_output(raw, *, mode='strict', generation=None):
    if not isinstance(raw, str) or mode not in ('strict','guarded'):
        raise OCRError('INVALID_MODEL_OUTPUT', 'Expected text and a supported parser mode')
    if generation and generation.get('truncated'):
        raise OCRError('OUTPUT_TRUNCATED', 'Model output was truncated at the token limit')
    text = raw.strip()
    if text.startswith('```'):
        fence = re.fullmatch(r'```(?:json)?\s*\n?([\s\S]*?)\s*```', text)
        if fence is None:
            raise OCRError('INVALID_JSON', 'Incomplete Markdown fence')
        text = fence.group(1)
    events = []
    def repair(match):
        content = match.group(1)
        fixed = _math_escapes(content, mode, match.start(1), events)
        return match.group()[:match.start(1)-match.start()]+fixed+'"'
    fixed = TEXT_STRING.sub(repair, text)
    try:
        rows = loads_json(fixed)
        if not isinstance(rows,list):
            raise ValueError('Expected array')
        lines = []
        for row in rows:
            if not isinstance(row,dict) or not isinstance(row.get('text'),str) or not isinstance(row.get('box'),list):
                raise ValueError('Invalid region')
            # JSON escapes may legally decode to controls. Never accept corrupt math.
            for span in MATH.finditer(row['text']):
                if any(ord(char)<32 for char in span.group()):
                    raise ValueError('Control character in math')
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
