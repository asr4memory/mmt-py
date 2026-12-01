"""Export a document as PDF, for a person who reads."""

from pathlib import Path

import jinja2

from mmt.transcripts.exporters.document import Layout, build_document
from mmt.transcripts.mmt_schema import Transcript

EXPORTERS_DIRECTORY = Path(__file__).parent
# The bundled fonts, so that the PDF looks the same on every server. The
# template refers to them relative to this directory.
FONTS_DIRECTORY = EXPORTERS_DIRECTORY / 'fonts'

_environment = jinja2.Environment(
    loader=jinja2.FileSystemLoader(EXPORTERS_DIRECTORY),
    autoescape=True,
    trim_blocks=True,
    lstrip_blocks=True,
)


def export_to_pdf(
    transcript: Transcript,
    *,
    title: str,
    metadata: list[tuple[str, str]],
    metadata_language: str,
    layout: Layout,
) -> bytes:
    """The metadata are (label, value) pairs for the title block, with the
    labels in metadata_language."""
    # Imported here, so that importing the views does not load the rendering
    # stack.
    from weasyprint import HTML

    html = render_pdf_html(
        transcript,
        title=title,
        metadata=metadata,
        metadata_language=metadata_language,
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
    title: str,
    metadata: list[tuple[str, str]],
    metadata_language: str,
    layout: Layout,
) -> str:
    """The HTML document the PDF is rendered from."""
    document = build_document(transcript, title=title, layout=layout)

    return _environment.get_template('pdf.html').render(
        title=title,
        metadata=metadata,
        metadata_language=metadata_language,
        language=transcript.language,
        blocks=document.blocks,
    )
