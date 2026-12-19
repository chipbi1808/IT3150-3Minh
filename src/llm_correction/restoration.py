"""Offline validation for freeform restoration, distinct from word-span guards."""

import re

from src.contracts.io import ensure_json_value
from src.line_classification.rules import _tokens, classify_content


def validate_response(value, page_indices=None):
    ensure_json_value(value)
    if (not isinstance(value, dict) or set(value) != {'markdown', 'review'}
            or not isinstance(value['markdown'], str) or not value['markdown'].strip()
            or not isinstance(value['review'], list)):
        raise ValueError('Invalid restoration response')
    for item in value['review']:
        if (not isinstance(item, dict) or set(item) != {'page', 'text', 'reason'}
                or type(item['page']) is not int or item['page'] < 1
                or (page_indices is not None and item['page'] not in page_indices)
                or any(not isinstance(item[key], str) or not item[key].strip() for key in ('text', 'reason'))):
            raise ValueError('Invalid restoration review')


def _formulas(text):
    delimiters = list(_tokens(text))
    return [text[start:end + len(closer)]
            for (start, _), (end, closer) in zip(delimiters[::2], delimiters[1::2])]


def restoration_checks(original, markdown):
    checks = {'number_sequence_preserved': re.findall(r'\d+', original) == re.findall(r'\d+', markdown),
              'formula_spans_preserved': _formulas(original) == _formulas(markdown)}
    return checks, restoration_warnings(checks, markdown)


def restoration_warnings(checks, markdown):
    warnings = [code for field, code in [('number_sequence_preserved', 'NUMBERS_CHANGED'),
                                         ('formula_spans_preserved', 'FORMULAS_CHANGED')] if not checks[field]]
    if classify_content(markdown)['classification']['delimiter_status'] == 'invalid':
        warnings.append('MALFORMED_MATH_OUTPUT')
    return warnings


def validate_restoration(document):
    """Validate self-contained artifacts, including older ones without inventory."""
    ensure_json_value(document)
    fields = {'schema_version', 'mode', 'document_id', 'model', 'request_sha256',
              'status', 'checks', 'warnings', 'markdown', 'review'}
    if (not isinstance(document, dict) or not fields <= set(document)
            or set(document) - fields - {'page_indices'}
            or type(document['schema_version']) is not int or document['schema_version'] != 1
            or document['mode'] != 'full_document' or document['status'] != 'review_required'
            or any(not isinstance(document[k], str) or not document[k].strip() for k in ('document_id', 'model'))
            or not isinstance(document['request_sha256'], str)
            or not re.fullmatch(r'[0-9a-f]{64}', document['request_sha256'])
            or not isinstance(document['checks'], dict)
            or set(document['checks']) != {'number_sequence_preserved', 'formula_spans_preserved'}
            or any(type(v) is not bool for v in document['checks'].values())):
        raise ValueError('Invalid full-document artifact')
    indices = document.get('page_indices')
    if 'page_indices' in document and (not isinstance(indices, list) or not indices
            or any(type(i) is not int for i in indices) or indices != list(range(1, len(indices)+1))):
        raise ValueError('Invalid full-document page inventory')
    validate_response({k: document[k] for k in ('markdown', 'review')}, indices)
    if document['warnings'] != restoration_warnings(document['checks'], document['markdown']):
        raise ValueError('Restoration checks/warnings disagree')
