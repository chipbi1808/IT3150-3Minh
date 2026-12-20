"""Render literal content in explicit order, without reinterpreting the exam."""

from pathlib import Path

from src.contracts.io import read_json, write_bytes_exclusive
from src.llm_correction.inputs import validate_corrected_document
from src.llm_correction.restoration import validate_restoration


def render_markdown(document):
    """Validate the artifact's mode contract, then return literal Markdown bytes."""
    if isinstance(document, dict) and document.get('mode') == 'full_document':
        validate_restoration(document)
        return document['markdown'].encode('utf-8')
    validate_corrected_document(document)
    return b"\n\n".join(
        b"\n".join(line["content"].encode("utf-8")
                   for line in sorted(page["lines"], key=lambda l: l["reading_order"]))
        for page in sorted(document["pages"], key=lambda p: p["page_index"])
    )


def export_document(input_path, output_path):
    """Export a self-contained JSON artifact to one new Markdown file."""
    document = read_json(input_path)
    content = render_markdown(document)
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    write_bytes_exclusive(output, content)
    return {"document_id": document["document_id"], "status": document["status"],
            "output": str(output)}
