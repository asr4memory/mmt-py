import io
import xml.etree.ElementTree as ET
import zipfile

from mmt.transcripts.exporters.document import Layout, build_document
from mmt.transcripts.exporters.opendocument import text_document
from mmt.transcripts.mmt_schema import validate_mmt_content

OFFICE = '{urn:oasis:names:tc:opendocument:xmlns:office:1.0}'
STYLE = '{urn:oasis:names:tc:opendocument:xmlns:style:1.0}'
TEXT = '{urn:oasis:names:tc:opendocument:xmlns:text:1.0}'
FO = '{urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0}'
DC = '{http://purl.org/dc/elements/1.1/}'


def package(transcript, layout=Layout.SEGMENTS):
    document = build_document(transcript, title='Interview', layout=layout)
    return zipfile.ZipFile(io.BytesIO(text_document(document)))


def paragraphs(transcript, layout):
    """Each paragraph of the body as a list of (style, text) spans, where the
    style is resolved from the automatic text styles to bold, italic or None."""
    content = ET.fromstring(package(transcript, layout).read('content.xml'))
    text_styles = {}
    for style in content.iter(f'{STYLE}style'):
        properties = style.find(f'{STYLE}text-properties')
        if properties is not None and style.get(f'{STYLE}family') == 'text':
            if properties.get(f'{FO}font-weight') == 'bold':
                text_styles[style.get(f'{STYLE}name')] = 'bold'
            elif properties.get(f'{FO}font-style') == 'italic':
                text_styles[style.get(f'{STYLE}name')] = 'italic'

    result = []
    for paragraph in content.iter(f'{TEXT}p'):
        spans = [(None, paragraph.text)] if paragraph.text else []
        for span in paragraph:
            style = text_styles.get(span.get(f'{TEXT}style-name'))
            spans.append((style, span.text))
            if span.tail:
                spans.append((None, span.tail))
        result.append(spans)
    return result


def test_the_package_is_an_opendocument_text(export_transcript):
    odt = package(export_transcript)

    assert odt.infolist()[0].filename == 'mimetype'
    assert odt.read('mimetype') == b'application/vnd.oasis.opendocument.text'


def test_segments_are_the_title_and_the_styled_paragraphs(export_transcript):
    assert paragraphs(export_transcript, Layout.SEGMENTS) == [
        [(None, 'Interview')],
        [('bold', 'Alice:')],
        [('italic', '[00:00:00.000 --> 00:00:04.200]')],
        [(None, 'Hi, wie geht es dir?')],
        [('bold', 's2:')],
        [('italic', '[00:00:04.200 --> 00:00:07.900]')],
        [(None, 'Ich wohne [redacted]')],
        [('bold', '[no speaker]:')],
        [('italic', '[00:00:08.500 --> 00:00:10.000]')],
        [(None, 'Aha, schön.')],
    ]


def test_the_turn_speaker_line_holds_name_and_start(export_transcript):
    assert paragraphs(export_transcript, Layout.TURNS)[1] == [
        ('bold', 'Alice:'),
        (None, ' '),
        ('italic', '[00:00:00]'),
    ]


def test_the_metadata_holds_the_title_and_the_language(export_transcript):
    meta = ET.fromstring(package(export_transcript).read('meta.xml'))

    assert meta.find(f'.//{DC}title').text == 'Interview'
    assert meta.find(f'.//{DC}language').text == 'de'


def test_markup_characters_in_the_text_are_kept(export_content):
    export_content['segments'][2]['words'][0]['word'] = '<Er> & "sie",'
    transcript = validate_mmt_content(export_content)

    assert paragraphs(transcript, Layout.TEXT)[-1] == [(None, '<Er> & "sie", schön.')]
