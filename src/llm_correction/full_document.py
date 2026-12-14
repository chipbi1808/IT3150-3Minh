"""Restore an entire exam from two raw OCR Markdown sources, with review."""

import argparse
import json
from pathlib import Path
import re
import sys

from dotenv import load_dotenv

from src.contracts.io import ensure_json_value, fingerprint, write_bytes_exclusive, write_json_exclusive
from src.line_classification.rules import _tokens, classify_content
from .client import CorrectionError, DeepSeekClient

from .inputs import load_exam_with_raw_pages
from .prompts import full_document_messages


def build_sources(manifest_path):
    """Return provider context and the unmarked Hunyuan text used for checks."""
    document, pages = load_exam_with_raw_pages(manifest_path)
    hunyuan, svtr, original = [], [], []
    for page_index, page in pages:
        hunyuan.append(f'## Trang {page_index}')
        svtr.append(f'## Trang {page_index}')
        for line in sorted(page['lines'], key=lambda l: l['reading_order']):
            marker = f"<!-- vùng: {line['reading_order']} -->"
            text = line['hunyuan_content']
            hunyuan.extend([marker, text])
            original.append(text)
            prediction = line.get('svtr')
            available = (isinstance(prediction, dict) and prediction.get('status') == 'ok'
                         and isinstance(prediction.get('text'), str) and prediction['text'].strip())
            svtr.extend([marker, prediction['text'] if available else '[KHÔNG CÓ SVTR]'])
    return {'document_id': document['document_id'], 'page_indices': [p[0] for p in pages],
            'hunyuan_markdown': '\n'.join(hunyuan), 'svtr_markdown': '\n'.join(svtr)}, '\n'.join(original)


def _validate_result(value, page_indices):
    ensure_json_value(value)
    if (not isinstance(value, dict) or set(value) != {'markdown', 'review'}
            or not isinstance(value['markdown'], str) or not value['markdown'].strip()
            or not isinstance(value['review'], list)):
        raise ValueError('Invalid restoration response')
    for item in value['review']:
        if (not isinstance(item, dict) or set(item) != {'page', 'text', 'reason'}
                or type(item['page']) is not int or item['page'] not in page_indices
                or any(not isinstance(item[key], str) or not item[key].strip() for key in ('text', 'reason'))):
            raise ValueError('Invalid restoration review')


def _formulas(text):
    delimiters = list(_tokens(text))
    return [text[start:end + len(closer)]
            for (start, _), (end, closer) in zip(delimiters[::2], delimiters[1::2])]


def run_full_document(manifest_path, output_dir, *, client=None, max_input_chars=120000):
    """Claim a new directory before one API call; preserve request and review."""
    output = Path(output_dir)
    if output.exists() or output.is_symlink():
        raise FileExistsError('Full-document output directory already exists')
    if type(max_input_chars) is not int or not 1 <= max_input_chars <= 2000000:
        raise ValueError('Invalid input character limit')
    context, original = build_sources(manifest_path)
    request = {'messages': full_document_messages(context)}
    if len(json.dumps(request, ensure_ascii=False)) > max_input_chars:
        raise ValueError('Whole document exceeds input character limit; no text was truncated')
    owned = client is None
    client = DeepSeekClient(timeout=(10, 180), max_tokens=8192) if owned else client
    try:
        output.mkdir(parents=True, exist_ok=False)
        write_bytes_exclusive(output/'hunyuan.md', context['hunyuan_markdown'].encode())
        write_bytes_exclusive(output/'svtr.md', context['svtr_markdown'].encode())
        write_json_exclusive(output/'request.json', request)
        value = client.complete_json(request['messages'])
        try:
            _validate_result(value, context['page_indices'])
        except ValueError:
            raise CorrectionError('INVALID_RESPONSE') from None
        markdown = value['markdown']
        checks = {'number_sequence_preserved': re.findall(r'\d+', original) == re.findall(r'\d+', markdown),
                  'formula_spans_preserved': _formulas(original) == _formulas(markdown)}
        warnings = [code for field, code in [('number_sequence_preserved', 'NUMBERS_CHANGED'),
                                             ('formula_spans_preserved', 'FORMULAS_CHANGED')] if not checks[field]]
        if classify_content(markdown)['classification']['delimiter_status'] == 'invalid':
            warnings.append('MALFORMED_MATH_OUTPUT')
        result = {'schema_version': 1, 'mode': 'full_document', 'document_id': context['document_id'],
                  'model': client.model, 'request_sha256': fingerprint(request),
                  'status': 'review_required', 'checks': checks, 'warnings': warnings, **value}
        write_json_exclusive(output/'restoration.json', result)
        write_bytes_exclusive(output/'document.md', markdown.encode())
        return result
    finally:
        if owned:
            client.close()


def main(argv=None):
    parser = argparse.ArgumentParser(description='Restore an entire exam from raw Hunyuan and SVTR Markdown')
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--output-dir', type=Path, required=True, help='New directory; never overwritten')
    parser.add_argument('--model')
    parser.add_argument('--read-timeout', type=float, default=180)
    parser.add_argument('--max-tokens', type=int, default=8192)
    parser.add_argument('--max-input-chars', type=int, default=120000)
    args = parser.parse_args(argv)
    client = None
    try:
        load_dotenv(Path.cwd()/'.env', override=False, interpolate=False)
        client = DeepSeekClient(model=args.model, timeout=(10, args.read_timeout), max_tokens=args.max_tokens)
        result = run_full_document(args.input, args.output_dir, client=client, max_input_chars=args.max_input_chars)
        print(json.dumps({'document_id': result['document_id'], 'status': result['status'],
                          'output': str(args.output_dir/'document.md'), 'warnings': result['warnings']}, ensure_ascii=False))
        return 2
    except CorrectionError as error:
        print(json.dumps({'error': {'code': error.code, 'message': 'Provider failed; request kept, no automatic retry'}}), file=sys.stderr)
        return 1
    except (ValueError, OSError):
        print(json.dumps({'error': {'code': 'RESTORATION_FAILED', 'message': 'Check input, configuration and new output directory'}}), file=sys.stderr)
        return 1
    finally:
        if client is not None:
            client.close()


if __name__ == '__main__':
    raise SystemExit(main())
