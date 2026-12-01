"""Export a document as plain text: one line per paragraph, an empty line per gap."""

from mmt.transcripts.exporters.document import Document


def export_to_txt(document: Document) -> bytes:
    lines = [document.title]
    for block in document.blocks:
        lines.append('')
        lines.extend(''.join(span.text for span in paragraph) for paragraph in block)

    return ('\n'.join(lines) + '\n').encode('utf-8')
