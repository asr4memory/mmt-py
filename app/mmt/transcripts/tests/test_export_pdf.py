import re
import zlib

import pytest

from mmt.transcripts.exporters import export_to_pdf
from mmt.transcripts.exporters.document import Layout
from mmt.transcripts.exporters.pdf import render_pdf_html
from mmt.transcripts.mmt_schema import parse_mmt_content

ARGUMENTS = {
    'title': 'Interview mit Alice',
    'metadata': [('Project', 'Oral History'), ('Filename', 'interview.wav')],
    'metadata_language': 'en',
    'layout': Layout.TURNS,
}


@pytest.fixture
def html(export_transcript):
    return render_pdf_html(export_transcript, **ARGUMENTS)


def test_the_result_is_a_pdf(export_transcript):
    result = export_to_pdf(export_transcript, **ARGUMENTS)

    assert result.startswith(b'%PDF-')
    assert len(result) > 5000


def test_the_pdf_declares_pdf_a_2a(export_transcript):
    result = export_to_pdf(export_transcript, **ARGUMENTS)

    # The XMP metadata identifies the PDF/A part and conformance level, as an
    # element or as an attribute. Its stream may be compressed.
    metadata = b''.join(
        _decompressed(match.group(1))
        for match in re.finditer(rb'stream\r?\n(.*?)\r?\nendstream', result, re.DOTALL)
    )
    assert re.search(rb'pdfaid:part(>|=")2', metadata)
    assert re.search(rb'pdfaid:conformance(>|=")A', metadata)


def _decompressed(stream: bytes) -> bytes:
    try:
        return zlib.decompress(stream)
    except zlib.error:
        return stream


def test_the_title_block_names_the_transcript_and_its_source(html):
    assert '<h1>Interview mit Alice</h1>' in html
    assert 'Oral History' in html
    assert '<dt>Project</dt>' in html
    assert 'interview.wav' in html


def test_every_turn_shows_its_start_speaker_and_text(html):
    assert '00:00:04' in html
    assert 'Alice' in html
    assert 'Ich wohne [redacted]' in html


def test_a_speaker_without_a_name_is_shown_by_id(html):
    assert '<strong>s2:</strong>' in html


def test_a_turn_without_a_speaker_is_labelled_as_such(html):
    assert '<strong>[no speaker]:</strong>' in html


def test_the_segment_layout_shows_each_time_range(export_transcript):
    html = render_pdf_html(
        export_transcript, **{**ARGUMENTS, 'layout': Layout.SEGMENTS}
    )

    assert '<em>[00:00:04.200 --&gt; 00:00:07.900]</em>' in html


def test_the_document_language_is_the_transcript_language(export_content):
    export_content['language'] = 'en'
    transcript = parse_mmt_content(export_content)

    html = render_pdf_html(transcript, **{**ARGUMENTS, 'metadata_language': 'de'})

    assert '<html lang="en">' in html
    assert '<dl class="meta" lang="de">' in html
