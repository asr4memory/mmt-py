import io
import xml.etree.ElementTree as ET
import zipfile

from mmt.transcripts.exporters import export_to_ods
from mmt.transcripts.mmt_schema import validate_mmt_content

OFFICE = '{urn:oasis:names:tc:opendocument:xmlns:office:1.0}'
TABLE = '{urn:oasis:names:tc:opendocument:xmlns:table:1.0}'
TEXT = '{urn:oasis:names:tc:opendocument:xmlns:text:1.0}'


def package(transcript):
    return zipfile.ZipFile(io.BytesIO(export_to_ods(transcript)))


def rows(transcript):
    """Each row as a list of (value type, value) pairs, one per cell."""
    content = ET.fromstring(package(transcript).read('content.xml'))
    return [
        [_cell(cell) for cell in row.iter(f'{TABLE}table-cell')]
        for row in content.iter(f'{TABLE}table-row')
    ]


def _cell(cell):
    value_type = cell.get(f'{OFFICE}value-type')
    if value_type == 'float':
        return ('float', cell.get(f'{OFFICE}value'))
    if value_type == 'time':
        return ('time', cell.get(f'{OFFICE}time-value'))
    if value_type == 'string':
        return ('string', ''.join(cell.find(f'{TEXT}p').itertext()))
    return (None, '')


def test_the_package_starts_with_the_uncompressed_mimetype(export_transcript):
    first = package(export_transcript).infolist()[0]

    assert first.filename == 'mimetype'
    assert first.compress_type == zipfile.ZIP_STORED
    assert (
        package(export_transcript).read('mimetype')
        == b'application/vnd.oasis.opendocument.spreadsheet'
    )


def test_the_sheet_is_a_header_and_one_row_per_segment(export_transcript):
    assert rows(export_transcript) == [
        [
            ('string', 'index'),
            ('string', 'start'),
            ('string', 'end'),
            ('string', 'speaker'),
            ('string', 'text'),
        ],
        [
            ('float', '1'),
            ('time', 'PT0H0M0.000S'),
            ('time', 'PT0H0M4.200S'),
            ('string', 'Alice'),
            ('string', 'Hi, wie geht es dir?'),
        ],
        [
            ('float', '2'),
            ('time', 'PT0H0M4.200S'),
            ('time', 'PT0H0M7.900S'),
            ('string', 's2'),
            ('string', 'Ich wohne [redacted]'),
        ],
        [
            ('float', '3'),
            ('time', 'PT0H0M8.500S'),
            ('time', 'PT0H0M10.000S'),
            (None, ''),
            ('string', 'Aha, schön.'),
        ],
    ]


def test_times_beyond_an_hour_keep_their_hours(export_content):
    segment = export_content['segments'][2]
    segment['start'], segment['end'] = 3725.5, 90061.25
    segment['words'][0]['start'], segment['words'][0]['end'] = 3725.5, 3726.0
    segment['words'][1]['start'], segment['words'][1]['end'] = 3726.1, 90061.25
    transcript = validate_mmt_content(export_content)

    last_row = rows(transcript)[-1]

    assert last_row[1:3] == [('time', 'PT1H2M5.500S'), ('time', 'PT25H1M1.250S')]


def test_markup_characters_in_the_text_are_kept(export_content):
    export_content['segments'][2]['words'][0]['word'] = '<Er> & "sie",'
    transcript = validate_mmt_content(export_content)

    assert rows(transcript)[-1][4] == ('string', '<Er> & "sie", schön.')
