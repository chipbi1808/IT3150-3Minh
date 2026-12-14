"""Full-document mode uses two raw sources, including cross-page context."""

from copy import deepcopy

import pytest

from src.contracts.io import read_json, write_json
from tests.test_llm_correction_sources import exam_with_svtr
from tests.test_llm_correction_inputs import make_exam


def test_sources_include_all_pages_and_guard_skipped_lines_in_global_order(tmp_path):
    from src.llm_correction.full_document import build_sources
    path = exam_with_svtr(tmp_path, ('các nhiệm vụ dân tộc và nhiệm', '+ vụ clán chủ. $x=2$'),
                         ('các nhiệm vụ dân tộc và nhiệm', 'vụ dân chủ. x=2'))
    manifest = read_json(path); manifest['pages'].reverse(); write_json(path, manifest)
    before = {p: p.read_bytes() for p in tmp_path.glob('*.json')}
    payload, original = build_sources(path)
    assert payload['page_indices'] == [1, 2]
    assert payload['hunyuan_markdown'].index('nhiệm') < payload['hunyuan_markdown'].index('+ vụ clán')
    assert '+ vụ clán chủ. $x=2$' in payload['hunyuan_markdown']
    assert 'vụ dân chủ. x=2' in payload['svtr_markdown']
    assert original == 'các nhiệm vụ dân tộc và nhiệm\n+ vụ clán chủ. $x=2$'
    assert all(p.read_bytes() == data for p, data in before.items())


def test_missing_svtr_is_explicit_and_never_silently_replaced_with_hunyuan(tmp_path):
    from src.llm_correction.full_document import build_sources
    path = make_exam(tmp_path, ('Nội dung độc nhất.',))
    payload, _ = build_sources(path)
    assert 'Nội dung độc nhất.' in payload['hunyuan_markdown']
    assert 'Nội dung độc nhất.' not in payload['svtr_markdown']
    assert 'KHÔNG CÓ SVTR' in payload['svtr_markdown']


def test_source_read_is_shared_with_existing_loader(tmp_path, monkeypatch):
    from src.llm_correction.full_document import build_sources
    from src.llm_correction import inputs
    path = exam_with_svtr(tmp_path)
    paths = []
    original_read = inputs.read_json
    def tracked_read(p):
        paths.append(str(p)); return original_read(p)
    monkeypatch.setattr(inputs, 'read_json', tracked_read)
    build_sources(path)
    assert len([p for p in paths if p.endswith('image-1.json')]) == 1
