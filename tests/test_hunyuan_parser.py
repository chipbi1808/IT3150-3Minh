"""Observed Hunyuan JSON/LaTeX failures, not a general LaTeX parser."""
import json
import pytest
from src.hunyuan_ocr.parser import parse_model_output
from src.hunyuan_ocr.errors import OCRError


@pytest.mark.parametrize('text', ['Tiếng Việt', r'$\frac{a}{b}$', r'$\beta+\text{đúng}$', '$a$ và $b$', r'$a\\b$'])
def test_strict_preserves_correctly_encoded_content(text):
    raw=json.dumps([{'box':[0,1,999,1000],'text':text}],ensure_ascii=False)
    result=parse_model_output('```json\n'+raw+'\n```')
    assert result['lines'][0]['text']==text
    assert result['raw_output'].startswith('```json')
    assert result['repair_events']==[]


@pytest.mark.parametrize('command', ['frac{a}{b}','beta','text{đúng}','nu','rho','alpha','geqslant'])
def test_single_backslash_math_never_silently_decodes_corrupt(command):
    raw='[{"box":[0,0,10,10],"text":"$'+chr(92)+command+'$"}]'
    with pytest.raises(OCRError):parse_model_output(raw)
    repaired=parse_model_output(raw,mode='guarded')
    assert repaired['lines'][0]['text']=='$'+chr(92)+command+'$'
    assert repaired['raw_output']==raw and repaired['fixed_output']!=raw
    assert repaired['repair_events']


@pytest.mark.parametrize('raw', [
    r'[{"box":[0,0,10,10],"text":"ngoài \geqslant"}]',
    r'[{"box":[0,0,10,10],"text":"$\geqslant"}]',
])
def test_recovery_requires_complete_math_boundaries(raw):
    with pytest.raises(OCRError):
        parse_model_output(raw, mode='guarded')


def test_repair_leaves_other_text_and_valid_math_escapes_untouched():
    raw=r'[{"box":[0,0,10,10],"text":"dòng\nTiếng Việt $\frac{a}{b}$ và $\\alpha$"}]'
    result=parse_model_output(raw,mode='guarded')
    assert result['lines'][0]['text']=='dòng\nTiếng Việt '+r'$\frac{a}{b}$ và $\alpha$'
    assert result['fixed_output'].startswith(r'[{"box":[0,0,10,10],"text":"dòng\nTiếng Việt ')


@pytest.mark.parametrize('raw', [
    r'[{"box":[0,0,10,10],"text":"$\frac{a}{b}"}]',
    r'[{"box":[0,0,10,10],"text":"ngoài \alpha"}]',
    '[{"box":[0,0,10,10],"text":"$a$',
    '[{"box":[true,0,10,10],"text":"x"}]',
    '[{"box":[-11,0,10,10],"text":"x"}]',
    '[{"box":[0,0,0,10],"text":"x"}]',
    '[{"box":[NaN,0,10,10],"text":"x"}]',
    '[{"box":[0,0,10,10],"text":"a","text":"b"}]',
    '{}', '[1]',
])
def test_ambiguous_invalid_or_incomplete_input_is_not_salvaged(raw):
    with pytest.raises(OCRError):parse_model_output(raw,mode='guarded')


def test_clipping_keeps_original_and_order_and_truncation_is_error():
    raw='[{"box":[-1,0,10,10],"text":"b"},{"box":[50,50,60,60],"text":"a"}]'
    result=parse_model_output(raw)
    assert [r['text'] for r in result['lines']]==['b','a']
    assert result['lines'][0]['original_box']==[-1,0,10,10]
    with pytest.raises(OCRError,match='truncated'):parse_model_output(raw,generation={'truncated':True})

@pytest.mark.parametrize('command', ['geqslantExtra', 'unknown'])
def test_new_macro_names_do_not_need_parser_changes(command):
    raw = '[{"box":[0,0,10,10],"text":"$'+chr(92)+command+'$"}]'
    assert parse_model_output(raw,mode='guarded')['lines'][0]['text'] == '$'+chr(92)+command+'$'
