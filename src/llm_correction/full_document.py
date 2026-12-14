"""Restore an entire exam from two raw OCR Markdown sources, with review."""

from .inputs import load_exam_with_raw_pages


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
