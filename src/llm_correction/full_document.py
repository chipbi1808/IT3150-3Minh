"""Restore an entire exam from two raw OCR Markdown sources, with review."""

import argparse
import json
from pathlib import Path
import sys

from dotenv import load_dotenv

from src.contracts.io import fingerprint, write_bytes_exclusive, write_json_exclusive
from .client import CorrectionError, DeepSeekClient

from .inputs import load_exam_with_raw_pages
from .prompts import full_document_messages
from .restoration import validate_response, restoration_checks, validate_restoration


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


def run_full_correction(manifest_path, output_path, *, client=None, max_input_chars=120000, context_dir=None):
    """Publish one JSON after claiming a new context directory before the API."""
    target = Path(output_path)
    output = Path(context_dir) if context_dir is not None else target.with_name(target.stem + '-context')
    if target.exists() or target.is_symlink() or output.exists() or output.is_symlink():
        raise FileExistsError('Correction output or context directory already exists')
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
            validate_response(value, context['page_indices'])
        except ValueError:
            raise CorrectionError('INVALID_RESPONSE') from None
        markdown = value['markdown']
        checks, warnings = restoration_checks(original, markdown)
        result = {'schema_version': 1, 'mode': 'full_document', 'document_id': context['document_id'],
                  'model': client.model, 'request_sha256': fingerprint(request),
                  'status': 'review_required', 'page_indices': context['page_indices'],
                  'checks': checks, 'warnings': warnings, **value}
        validate_restoration(result)
        target.parent.mkdir(parents=True, exist_ok=True)
        write_json_exclusive(target, result)
        return result
    finally:
        if owned:
            client.close()


def run_full_document(manifest_path, output_dir, *, client=None, max_input_chars=120000):
    """Standalone artifact bundle, sharing the standard file correction path."""
    output = Path(output_dir)
    result = run_full_correction(manifest_path, output/'restoration.json', client=client,
                                 max_input_chars=max_input_chars, context_dir=output)
    write_bytes_exclusive(output/'document.md', result['markdown'].encode())
    return result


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
