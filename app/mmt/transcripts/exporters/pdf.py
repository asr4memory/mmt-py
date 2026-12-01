"""Export a document as PDF, for a person who reads."""

from datetime import datetime
from pathlib import Path

from django.template.loader import render_to_string

from mmt.transcripts.exporters.document import Layout, build_document
from mmt.transcripts.mmt_schema import Transcript

# The bundled fonts, so that the PDF looks the same on every server. The
# template refers to them relative to this directory.
FONTS_DIRECTORY = Path(__file__).parent / 'fonts'


def export_to_pdf(
    transcript: Transcript,
    *,
    label: str,
    project_title: str,
    filename: str,
    created_at: datetime,
    layout: Layout,
) -> bytes:
    # Imported here, so that importing the views does not load the rendering
    # stack.
    from weasyprint import HTML

    html = render_pdf_html(
        transcript,
        label=label,
        project_title=project_title,
        filename=filename,
        created_at=created_at,
        layout=layout,
    )
    # PDF/A-2a: an archival PDF that is tagged for screen readers. WeasyPrint
    # adds the sRGB output intent that PDF/A requires.
    return HTML(string=html, base_url=f'{FONTS_DIRECTORY}/').write_pdf(
        pdf_variant='pdf/a-2a', pdf_tags=True
    )


def render_pdf_html(
    transcript: Transcript,
    *,
    label: str,
    project_title: str,
    filename: str,
    created_at: datetime,
    layout: Layout,
) -> str:
    """The HTML document the PDF is rendered from."""
    document = build_document(transcript, title=label, layout=layout)

    return render_to_string(
        'transcripts/export_pdf.html',
        {
            'label': label,
            'project_title': project_title,
            'filename': filename,
            'created_at': created_at,
            'language': transcript.language,
            'blocks': document.blocks,
        },
    )
