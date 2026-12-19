"""Reject unsupported proposals individually and retain reviewable evidence."""

from copy import deepcopy

import pytest

from src.document_export import render_markdown
from src.llm_correction.inputs import validate_corrected_document
from src.llm_correction.pipeline import correct_exam
from tests.test_llm_correction_alignment import ProposalClient
from tests.test_llm_correction_inputs import make_exam
from tests.test_llm_correction_sources import exam_with_svtr


def test_rejects_word_borrowed_from_another_span_but_keeps_supported_edits(tmp_path):
    path = exam_with_svtr(tmp_path, ('đồng đảo eguần chúng trong mặt trên Việt',),
                          ('đông đảo quần chúng trong mặt trận Việt',))
    doc = correct_exam(path, client=ProposalClient({'eguần': 'quần', 'mặt': 'trận', 'trên': 'trận'}))
    line = doc['pages'][0]['lines'][0]
    assert line['content'] == 'đồng đảo quần chúng trong mặt trận Việt'
    assert line['status'] == 'corrected'
    assert doc['rejected_edits'] == [{'page_index': 1, 'line_id': line['line_id'],
        'span_id': 'p1-l1-w6', 'original': 'mặt', 'replacement': 'trận',
        'reason': 'UNSUPPORTED_OCR_EDIT'}]
    assert doc['status'] == 'review_required'
    assert {'code': 'UNSUPPORTED_OCR_EDIT', 'page_index': 1, 'line_id': line['line_id']} in doc['warnings']
    assert render_markdown(doc).decode() == line['content']


def test_two_unsupported_proposals_keep_original_and_one_line_warning(tmp_path):
    path = exam_with_svtr(tmp_path, ('tháng về quan hệ',), ('tháng về quan hệ',))
    doc = correct_exam(path, client=ProposalClient({'tháng': 'thắng', 'quan': 'quân'}))
    assert doc['pages'][0]['lines'][0]['content'] == 'tháng về quan hệ'
    assert doc['pages'][0]['lines'][0]['status'] == 'unchanged'
    assert len(doc['rejected_edits']) == 2
    assert len([w for w in doc['warnings'] if w['code'] == 'UNSUPPORTED_OCR_EDIT']) == 1


def test_partial_crop_does_not_authorize_guessed_paragraph_corrections(tmp_path):
    original = 'Đảng cộng sản Đông Dương giữ vai trò lãnh đạo nhân tố quyết định hàng đầu.'
    path = exam_with_svtr(tmp_path, (original,), ('nhân tố quyết định',))
    doc = correct_exam(path, client=ProposalClient({'cộng': 'công'}))
    assert doc['pages'][0]['lines'][0]['content'] == original
    assert doc['rejected_edits'][0]['replacement'] == 'công'


def test_client_cannot_mutate_candidates_to_authorize_a_proposal(tmp_path):
    class MutatingClient:
        def correct(self, records):
            span = next(s for s in records[0]['spans'] if s['text'] == 'tháng')
            span['ocr_candidates'].append({'source': 'svtr', 'text': 'thắng'})
            records[0]['line_id'] = 'fake'
            return [{'span_id': span['span_id'], 'replacement': 'thắng'}]
    path = exam_with_svtr(tmp_path, ('tháng về quan hệ',), ('tháng về quan hệ',))
    doc = correct_exam(path, client=MutatingClient())
    assert doc['pages'][0]['lines'][0]['content'] == 'tháng về quan hệ'
    assert doc['rejected_edits'][0]['original'] == 'tháng'


def test_supported_case_and_nfc_variants_are_allowed(tmp_path):
    path = exam_with_svtr(tmp_path, ('Tính diên tích.',), ('Tính diện tích.',))
    doc = correct_exam(path, client=ProposalClient({'diên': 'ĐIỆN'}))
    # This is a different word, despite similar combining marks: reject it.
    assert doc['pages'][0]['lines'][0]['content'] == 'Tính diên tích.'
    doc = correct_exam(path, client=ProposalClient({'diên': 'DiỆn'}))
    assert doc['pages'][0]['lines'][0]['content'] == 'Tính DiỆn tích.'
    assert 'rejected_edits' not in doc


def test_single_source_retains_existing_spelling_correction_behavior(tmp_path):
    path = make_exam(tmp_path, ('Tính diên tích.',))
    doc = correct_exam(path, client=ProposalClient({'diên': 'diện'}))
    assert doc['pages'][0]['lines'][0]['content'] == 'Tính diện tích.'
    assert 'rejected_edits' not in doc


def test_structurally_invalid_proposal_still_falls_back_whole_batch(tmp_path):
    path = exam_with_svtr(tmp_path)
    doc = correct_exam(path, client=ProposalClient({'cám': 'cơm', 'ức': '123'}))
    assert doc['pages'][0]['lines'][0]['content'] == 'cám ức, hoà bình.'
    assert doc['pages'][0]['lines'][0]['status'] == 'fallback'
    assert 'rejected_edits' not in doc
    assert any(w['code'] == 'INVALID_EDITS' for w in doc['warnings'])


@pytest.mark.parametrize('mutation', ['page', 'line', 'span', 'original', 'replacement', 'warning', 'duplicate', 'applied'])
def test_review_metadata_cannot_claim_missing_or_applied_spans(tmp_path, mutation):
    path = exam_with_svtr(tmp_path, ('tháng về quan hệ',), ('tháng về quan hệ',))
    doc = correct_exam(path, client=ProposalClient({'tháng': 'thắng'}))
    assert doc.get('rejected_edits'), 'A rejected proposal must remain available for review'
    bad = deepcopy(doc)
    audit = bad['rejected_edits'][0]
    if mutation == 'page': audit['page_index'] = 20
    elif mutation == 'line': audit['line_id'] = 'missing'
    elif mutation == 'span': audit['span_id'] = 'p1-l1-w2'
    elif mutation == 'original': audit['original'] = 'thang'
    elif mutation == 'replacement': audit['replacement'] = '12'
    elif mutation == 'warning': bad['warnings'] = []; bad['status'] = 'ok'
    elif mutation == 'duplicate': bad['rejected_edits'].append(deepcopy(audit))
    elif mutation == 'applied':
        bad['pages'][0]['lines'][0]['content'] = 'thắng về quan hệ'
        bad['pages'][0]['lines'][0]['status'] = 'corrected'
    with pytest.raises(ValueError):
        validate_corrected_document(bad)
