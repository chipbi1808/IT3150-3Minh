"""Enforce aligned OCR evidence and retain rejected proposals for review."""

from .alignment import normalized_word
from .protection import protect_page, validate_edits, word_ranges

REJECTION_CODE = 'UNSUPPORTED_OCR_EDIT'


def filter_supported_edits(edits, supported_words, protected, page_index):
    """Called after structural validation; absent evidence keeps legacy behavior."""
    accepted, rejected = [], []
    for edit in edits:
        support = supported_words.get(edit['span_id'])
        if support is None or normalized_word(edit['replacement']) in support:
            accepted.append(edit)
        else:
            span = protected.spans[edit['span_id']]
            rejected.append({'page_index': page_index, 'line_id': span.line_id,
                             'span_id': span.span_id, 'original': span.word,
                             'replacement': edit['replacement'], 'reason': REJECTION_CODE})
    return accepted, rejected


def validate_rejections(document):
    """Check offline review references without trusting or reopening OCR files."""
    pages = {page['page_index']: page for page in document['pages']}
    protected = {}
    seen, rejected_lines = set(), set()
    for item in document.get('rejected_edits', []):
        page_index, span_id = item['page_index'], item['span_id']
        if page_index not in pages or (page_index, span_id) in seen:
            raise ValueError('Invalid rejected edit reference')
        seen.add((page_index, span_id))
        if page_index not in protected:
            protected[page_index] = protect_page(pages[page_index])
        spans = protected[page_index].spans
        span = spans.get(span_id)
        if (span is None or span.line_id != item['line_id'] or span.word != item['original']
                or normalized_word(span.word) == normalized_word(item['replacement'])):
            raise ValueError('Rejected edit does not match an editable source word')
        validate_edits([{'span_id': span_id, 'replacement': item['replacement']}], spans)
        line = next(l for l in pages[page_index]['lines'] if l['line_id'] == span.line_id)
        ordinal = next(i for i, (start, _) in enumerate(word_ranges(line['original'])) if start == span.start)
        start, end = list(word_ranges(line['content']))[ordinal]
        if normalized_word(line['content'][start:end]) == normalized_word(item['replacement']):
            raise ValueError('Rejected edit was applied')
        rejected_lines.add((page_index, span.line_id))
    warning_lines = {(w['page_index'], w.get('line_id')) for w in document['warnings']
                     if w['code'] == REJECTION_CODE}
    if warning_lines != rejected_lines:
        raise ValueError('Rejected edits and warnings disagree')
