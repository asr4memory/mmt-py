"""Reading the cells of an ODS file, for the tests of the ODS exports."""

import io
import xml.etree.ElementTree as ET
import zipfile

OFFICE = '{urn:oasis:names:tc:opendocument:xmlns:office:1.0}'
TABLE = '{urn:oasis:names:tc:opendocument:xmlns:table:1.0}'
TEXT = '{urn:oasis:names:tc:opendocument:xmlns:text:1.0}'


def ods_rows(data: bytes):
    """Each row as a list of (value type, value) pairs, one per cell."""
    package = zipfile.ZipFile(io.BytesIO(data))
    content = ET.fromstring(package.read('content.xml'))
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
