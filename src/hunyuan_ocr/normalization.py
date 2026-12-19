"""Normalize JSON escaping only inside bounded math in top-level OCR row.text.

No TeX command dictionary is used. Source offsets always refer to the raw model
string; the strict JSON decoder remains responsible for syntax and Unicode.
"""
from src.contracts.io import loads_json
from .errors import OCRError


def _error():
    raise OCRError('AMBIGUOUS_LATEX_ESCAPE', 'Ambiguous math boundaries or backslash encoding')


def _units(content):
    """A reversible source map, avoiding premature decoding of raw \\frac etc."""
    units = []
    i = 0
    while i < len(content):
        if content[i] != '\\':
            units.append((content[i],i,False,False)); i += 1; continue
        end = i
        while end < len(content) and content[end] == '\\': end += 1
        count = end-i
        if count > 1:
            for offset in range(i,end-1,2): units.append(('\\',offset,False,count%2 == 1 and content[end:end+1] not in ('"','/')))
            if count%2 == 0:
                i = end; continue
            i = end-1
        if i+1 >= len(content):
            units.append(('\\',i,True,True)); i += 1; continue
        next_char = content[i+1]
        if next_char in ('"','/'):
            units.append((next_char,i,False,False)); i += 2; continue
        if next_char == 'u' and len(content[i+2:i+6]) == 4 and all(c in '0123456789abcdefABCDEF' for c in content[i+2:i+6]):
            units.append((chr(int(content[i+2:i+6],16)),i,False,False)); i += 6; continue
        end_word = i+1
        while end_word < len(content) and content[end_word].isascii() and content[end_word].isalpha(): end_word += 1
        word = content[i+1:end_word]
        if word in ('n','r','t'):
            units.append(({'n':'\n','r':'\r','t':'\t'}[word],i,False,False)); i += 2; continue
        units.append(('\\',i,True,word in ('b','f'))); i += 1
    return units


def _math_edits(content, base):
    units = _units(content)
    edits = []
    opening = None
    content_start = 0
    i = 0
    while i < len(units):
        char,offset,raw,ambiguous = units[i]
        delimiter = None
        width = 1
        if char == '\\':
            end = i
            while end < len(units) and units[end][0] == '\\': end += 1
            count = end-i
            next_char = units[end][0] if end < len(units) else ''
            if any(unit[3] for unit in units[i:end]) and (opening or next_char in '()[]' and next_char): _error()
            if count%2 == 1 and next_char in ('(',')','[',']'):
                delimiter = '\\'+next_char; width = count+1
                offset,raw = units[end-1][1:3]
            else:
                if opening:
                    for unit in units[i:end]:
                        if unit[3]: _error()
                        if unit[2]: edits.append((base+unit[1], _command(content,unit[1])))
                # A final backslash escapes the next symbol, including a dollar.
                i = end + (1 if count%2 and next_char else 0)
                continue
        elif char == '$':
            delimiter = '$$' if i+1 < len(units) and units[i+1][0] == '$' else '$'
            width = len(delimiter)
        if delimiter:
            if opening is None:
                if delimiter in ('\\)', '\\]'): _error()
                opening = delimiter
                content_start = i+width
            else:
                expected = {'$':'$', '$$':'$$', '\\(':'\\)', '\\[':'\\]'}[opening]
                if delimiter != expected or not ''.join(u[0] for u in units[content_start:i]).strip(): _error()
                if any(ord(u[0])<32 and u[0] not in '\n\r\t' for u in units[content_start:i]): _error()
                opening = None
            if char == '\\' and raw: edits.append((base+offset,next_char))
            i += width
            continue
        if opening and ord(char)<32 and char not in '\n\r\t': _error()
        i += 1
    if opening: _error()
    return edits


def _command(content, offset):
    end = offset+1
    while end < len(content) and content[end].isascii() and content[end].isalpha(): end += 1
    return content[offset+1:end] or content[offset+1:offset+2]


def normalize(text, *, mode='guarded', base=0):
    """Scan JSON structure, edit only direct row.text values, preserve all else."""
    stack = []
    edits = []
    i = 0
    while i < len(text):
        char = text[i]
        if char.isspace(): i += 1; continue
        if char == '"':
            start = i
            i += 1
            while i < len(text):
                if text[i] == '\\': i += 2; continue
                if text[i] == '"': break
                i += 1
            if i >= len(text):
                raise OCRError('INVALID_MODEL_JSON','Unterminated JSON string; raw output retained')
            if stack and stack[-1]['kind']=='object' and stack[-1]['key_expected']:
                try: stack[-1]['key'] = loads_json(text[start:i+1])
                except ValueError: stack[-1]['key'] = None
                stack[-1]['key_expected'] = False
            elif (len(stack)==2 and stack[0]['kind']=='array' and stack[1]['kind']=='object'
                  and stack[1].get('key')=='text'):
                edits.extend(_math_edits(text[start+1:i],start+1))
            i += 1; continue
        if char in '[{':
            stack.append({'kind':'array' if char=='[' else 'object','key_expected':char=='{','key':None})
        elif char in ']}':
            if stack: stack.pop()
        elif char == ',' and stack and stack[-1]['kind']=='object':
            stack[-1].update(key_expected=True,key=None)
        i += 1
    if edits and mode != 'guarded':
        raise OCRError('UNSAFE_LATEX_ESCAPE','Math contains unescaped LaTeX; guarded normalization required')
    pieces = []; previous = 0; events = []
    for offset,command in edits:
        pieces.extend((text[previous:offset], '\\'))
        previous = offset
        events.append({'offset':base+offset,'code':'LATEX_BACKSLASH_ESCAPED','command':command})
    pieces.append(text[previous:])
    return ''.join(pieces),events
