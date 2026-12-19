"""Per-word OCR evidence must not migrate between spans or override math guards."""

from copy import deepcopy

import pytest

from src.llm_correction.pipeline import correct_exam
from src.llm_correction.protection import protect_page
from tests.test_llm_correction_sources import exam_with_svtr


def word_evidence(original, svtr, *, preferred='svtr'):
    from src.llm_correction.alignment import align_candidates
    page = {'page_index': 1, 'lines': [{'line_id': 'l1', 'reading_order': 1,
             'label': 'text', 'original': original}]}
    protected = protect_page(page)
    spans = [{'span_id': s.span_id, 'text': s.word} for s in protected.spans.values()]
    record = {'line_id': 'l1', 'text': original, 'spans': spans, 'ocr_sources': {
        'hunyuan': original, 'svtr': svtr, 'preferred_source': preferred}}
    policy = align_candidates(record, protected)
    return record, policy


def candidates_for(record, text):
    return next(s['ocr_candidates'] for s in record['spans'] if s['text'] == text)


def test_candidates_are_attached_to_exact_source_word_positions():
    record, policy = word_evidence('đồng đảo eguần chúng trong mặt trên Việt',
                                  'đông đảo quần chúng trong mặt trận Việt')
    assert {'source': 'svtr', 'text': 'quần'} in candidates_for(record, 'eguần')
    assert {'source': 'svtr', 'text': 'trận'} in candidates_for(record, 'trên')
    assert all(c['text'] != 'trận' for c in candidates_for(record, 'mặt'))
    assert policy and record['word_alignment'] == 'aligned'


def test_alignment_handles_adjacent_substitutions_and_nfc_case_variants():
    record, _ = word_evidence('cám ức, hoà bình.', 'cơm áo, hòa bình.')
    assert {'source': 'svtr', 'text': 'cơm'} in candidates_for(record, 'cám')
    assert {'source': 'svtr', 'text': 'áo'} in candidates_for(record, 'ức')
    record, _ = word_evidence('Tính diên tích.', 'Tính diện tích.')
    assert {'source': 'svtr', 'text': 'diện'} in candidates_for(record, 'diên')


def test_short_crop_does_not_supply_candidates_for_a_paragraph():
    original = 'Đảng cộng sản Đông Dương giữ vai trò lãnh đạo nhân tố quyết định hàng đầu.'
    record, _ = word_evidence(original, 'nhân tố quyết định', preferred='hunyuan')
    assert record['word_alignment'] == 'length_mismatch'
    assert all(c['source'] != 'svtr' for s in record['spans'] for c in s['ocr_candidates'])


def test_ambiguous_repeated_word_alignment_does_not_guess():
    record, _ = word_evidence('mặt mặt trận', 'mặt trận')
    assert record['word_alignment'] == 'ambiguous'
    assert all(c['source'] != 'svtr' for s in record['spans'] if s['text'] == 'mặt'
               for c in s['ocr_candidates'])
    assert {'source': 'svtr', 'text': 'trận'} in candidates_for(record, 'trận')


def test_competing_substitution_candidates_do_not_choose_an_arbitrary_word():
    record, _ = word_evidence('xấu tiếng', 'cầu câu tiếng')
    assert record['word_alignment'] == 'ambiguous'
    assert all(c['source'] != 'svtr' for c in candidates_for(record, 'xấu'))
    assert {'source': 'svtr', 'text': 'tiếng'} in candidates_for(record, 'tiếng')


def test_alignment_has_bounded_token_budget():
    record, _ = word_evidence('Nội dung ' * 200, 'Nội đúng ' * 200)
    assert record['word_alignment'] == 'token_limit'


def test_word_candidates_do_not_open_protected_formula_spans():
    record, _ = word_evidence('Tính diên tích $x=2$.', 'Tính diện tích x=3.')
    assert {'source': 'svtr', 'text': 'diện'} in candidates_for(record, 'diên')
    assert all(s['text'] != 'x' for s in record['spans'])


class ProposalClient:
    def __init__(self, replacements):
        self.replacements, self.records = replacements, []
    def correct(self, records):
        self.records.extend(deepcopy(records))
        return [{'span_id': span['span_id'], 'replacement': self.replacements[span['text']]}
                for record in records for span in record['spans'] if span['text'] in self.replacements]


def test_pipeline_sends_aligned_word_candidates_to_deepseek(tmp_path):
    path = exam_with_svtr(tmp_path)
    client = ProposalClient({'cám': 'cơm', 'ức': 'áo'})
    doc = correct_exam(path, client=client)
    assert candidates_for(client.records[0], 'cám')[-1] == {'source': 'svtr', 'text': 'cơm'}
    assert doc['pages'][0]['lines'][0]['content'] == 'cơm áo, hoà bình.'
