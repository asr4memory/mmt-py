"""Writing OpenDocument files: a table as a spreadsheet, a document as a text.

The spreadsheet has one sheet with a bold header row that is frozen in
LibreOffice. The type of each cell value decides the type of the cell. The
text document has the document's title, its paragraphs and a gap after each
block, and declares the document's language.
"""

import datetime
import io
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass

from mmt.transcripts.exporters.document import Document, Paragraph

SPREADSHEET_MIMETYPE = 'application/vnd.oasis.opendocument.spreadsheet'
TEXT_MIMETYPE = 'application/vnd.oasis.opendocument.text'
ODF_VERSION = '1.3'
SHEET_NAME = 'Transcript'

# The elements are written with their prefixes, and each root declares the
# namespaces. ET.register_namespace is not used, because its registry is
# process-wide.
NAMESPACES = {
    'xmlns:office': 'urn:oasis:names:tc:opendocument:xmlns:office:1.0',
    'xmlns:style': 'urn:oasis:names:tc:opendocument:xmlns:style:1.0',
    'xmlns:text': 'urn:oasis:names:tc:opendocument:xmlns:text:1.0',
    'xmlns:table': 'urn:oasis:names:tc:opendocument:xmlns:table:1.0',
    'xmlns:fo': 'urn:oasis:names:tc:opendocument:xmlns:xsl-fo-compatible:1.0',
    'xmlns:number': 'urn:oasis:names:tc:opendocument:xmlns:datastyle:1.0',
    'xmlns:config': 'urn:oasis:names:tc:opendocument:xmlns:config:1.0',
    'xmlns:meta': 'urn:oasis:names:tc:opendocument:xmlns:meta:1.0',
    'xmlns:dc': 'http://purl.org/dc/elements/1.1/',
}


@dataclass(frozen=True)
class Column:
    name: str
    # A length with its unit, for example '3cm'.
    width: str
    wrap: bool = False


# A str is a text cell, an int a number, a timedelta a time and None an empty
# cell.
Cell = str | int | datetime.timedelta | None


def spreadsheet(columns: list[Column], rows: list[list[Cell]]) -> bytes:
    return _package(
        SPREADSHEET_MIMETYPE,
        {
            'content.xml': _spreadsheet_content(columns, rows),
            'settings.xml': _settings(),
        },
    )


def text_document(document: Document) -> bytes:
    return _package(
        TEXT_MIMETYPE,
        {
            'content.xml': _text_content(document),
            'styles.xml': _text_styles(document.language),
            'meta.xml': _meta(document),
        },
    )


def _package(mimetype: str, parts: dict[str, bytes]) -> bytes:
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as package:
        # ODF requires the mimetype as the first entry, uncompressed.
        package.writestr('mimetype', mimetype, compress_type=zipfile.ZIP_STORED)
        package.writestr('META-INF/manifest.xml', _manifest(mimetype, parts))
        for path, data in parts.items():
            package.writestr(path, data)

    return output.getvalue()


def _manifest(mimetype: str, parts: dict[str, bytes]) -> bytes:
    root = ET.Element(
        'manifest:manifest',
        {
            'xmlns:manifest': 'urn:oasis:names:tc:opendocument:xmlns:manifest:1.0',
            'manifest:version': ODF_VERSION,
        },
    )
    ET.SubElement(
        root,
        'manifest:file-entry',
        {
            'manifest:full-path': '/',
            'manifest:media-type': mimetype,
            'manifest:version': ODF_VERSION,
        },
    )
    for path in parts:
        ET.SubElement(
            root,
            'manifest:file-entry',
            {'manifest:full-path': path, 'manifest:media-type': 'text/xml'},
        )

    return _serialize(root)


def _text_content(document: Document) -> bytes:
    root = ET.Element(
        'office:document-content', {**NAMESPACES, 'office:version': ODF_VERSION}
    )
    styles = ET.SubElement(root, 'office:automatic-styles')
    _add_paragraph_style(styles, 'P_title', margin_bottom='0.6cm', font_size='16pt')
    _add_paragraph_style(styles, 'P_line', margin_bottom='0cm')
    _add_paragraph_style(styles, 'P_gap', margin_bottom='0.4cm')
    for name, attribute, value in [
        ('T_bold', 'fo:font-weight', 'bold'),
        ('T_italic', 'fo:font-style', 'italic'),
    ]:
        style = ET.SubElement(
            styles, 'style:style', {'style:name': name, 'style:family': 'text'}
        )
        ET.SubElement(style, 'style:text-properties', {attribute: value})

    body = ET.SubElement(ET.SubElement(root, 'office:body'), 'office:text')
    ET.SubElement(body, 'text:p', {'text:style-name': 'P_title'}).text = document.title
    for block in document.blocks:
        for index, paragraph in enumerate(block):
            # The last paragraph of a block carries the gap as its margin.
            style_name = 'P_gap' if index == len(block) - 1 else 'P_line'
            _add_paragraph(body, paragraph, style_name)

    return _serialize(root)


def _add_paragraph_style(
    styles: ET.Element, name: str, *, margin_bottom: str, font_size: str | None = None
) -> None:
    style = ET.SubElement(
        styles, 'style:style', {'style:name': name, 'style:family': 'paragraph'}
    )
    ET.SubElement(
        style,
        'style:paragraph-properties',
        {'fo:margin-top': '0cm', 'fo:margin-bottom': margin_bottom},
    )
    if font_size is not None:
        ET.SubElement(
            style,
            'style:text-properties',
            {'fo:font-size': font_size, 'fo:font-weight': 'bold'},
        )


def _add_paragraph(body: ET.Element, paragraph: Paragraph, style_name: str) -> None:
    element = ET.SubElement(body, 'text:p', {'text:style-name': style_name})
    last_span: ET.Element | None = None
    for span in paragraph:
        if span.style == 'plain':
            # Plain text is the text of the paragraph or the tail of the
            # previous span element.
            if last_span is None:
                element.text = (element.text or '') + span.text
            else:
                last_span.tail = (last_span.tail or '') + span.text
        else:
            style_name = 'T_bold' if span.style == 'bold' else 'T_italic'
            last_span = ET.SubElement(
                element, 'text:span', {'text:style-name': style_name}
            )
            last_span.text = span.text


def _text_styles(language: str | None) -> bytes:
    """The default paragraph style, which carries the language for spell
    checking and hyphenation."""
    root = ET.Element(
        'office:document-styles', {**NAMESPACES, 'office:version': ODF_VERSION}
    )
    default = ET.SubElement(
        ET.SubElement(root, 'office:styles'),
        'style:default-style',
        {'style:family': 'paragraph'},
    )
    properties = ET.SubElement(default, 'style:text-properties')
    if language is not None:
        properties.set('fo:language', language)
        properties.set('fo:country', 'none')

    return _serialize(root)


def _meta(document: Document) -> bytes:
    root = ET.Element(
        'office:document-meta', {**NAMESPACES, 'office:version': ODF_VERSION}
    )
    meta = ET.SubElement(root, 'office:meta')
    ET.SubElement(meta, 'dc:title').text = document.title
    if document.language is not None:
        ET.SubElement(meta, 'dc:language').text = document.language

    return _serialize(root)


def _spreadsheet_content(columns: list[Column], rows: list[list[Cell]]) -> bytes:
    root = ET.Element(
        'office:document-content', {**NAMESPACES, 'office:version': ODF_VERSION}
    )
    _add_styles(ET.SubElement(root, 'office:automatic-styles'), columns)

    sheet = ET.SubElement(
        ET.SubElement(ET.SubElement(root, 'office:body'), 'office:spreadsheet'),
        'table:table',
        {'table:name': SHEET_NAME},
    )
    for index in range(len(columns)):
        ET.SubElement(sheet, 'table:table-column', {'table:style-name': f'co{index}'})

    header = ET.SubElement(
        ET.SubElement(sheet, 'table:table-header-rows'), 'table:table-row'
    )
    for column in columns:
        _add_cell(header, column.name, 'ce_header')

    for cells in rows:
        row = ET.SubElement(sheet, 'table:table-row')
        for column, value in zip(columns, cells, strict=True):
            _add_cell(row, value, 'ce_wrapped' if column.wrap else 'ce_top')

    return _serialize(root)


def _add_styles(styles: ET.Element, columns: list[Column]) -> None:
    # Hours are not truncated at 24: a recording position is a duration.
    time_style = ET.SubElement(
        styles,
        'number:time-style',
        {'style:name': 'N_time', 'number:truncate-on-overflow': 'false'},
    )
    ET.SubElement(time_style, 'number:hours', {'number:style': 'long'})
    ET.SubElement(time_style, 'number:text').text = ':'
    ET.SubElement(time_style, 'number:minutes', {'number:style': 'long'})
    ET.SubElement(time_style, 'number:text').text = ':'
    ET.SubElement(
        time_style,
        'number:seconds',
        {'number:style': 'long', 'number:decimal-places': '3'},
    )

    for index, column in enumerate(columns):
        column_style = ET.SubElement(
            styles,
            'style:style',
            {'style:name': f'co{index}', 'style:family': 'table-column'},
        )
        ET.SubElement(
            column_style,
            'style:table-column-properties',
            {'style:column-width': column.width},
        )

    header = _add_cell_style(styles, 'ce_header')
    ET.SubElement(header, 'style:text-properties', {'fo:font-weight': 'bold'})

    _add_cell_style(styles, 'ce_top')
    _add_cell_style(styles, 'ce_time').set('style:data-style-name', 'N_time')
    wrapped = _add_cell_style(styles, 'ce_wrapped')
    wrapped.find('style:table-cell-properties').set('fo:wrap-option', 'wrap')


def _add_cell_style(styles: ET.Element, name: str) -> ET.Element:
    """A cell style whose content is aligned to the top of the cell."""
    style = ET.SubElement(
        styles, 'style:style', {'style:name': name, 'style:family': 'table-cell'}
    )
    ET.SubElement(style, 'style:table-cell-properties', {'style:vertical-align': 'top'})
    return style


def _add_cell(row: ET.Element, value: Cell, style_name: str) -> None:
    cell = ET.SubElement(row, 'table:table-cell', {'table:style-name': style_name})

    if isinstance(value, str):
        cell.set('office:value-type', 'string')
        ET.SubElement(cell, 'text:p').text = value
    elif isinstance(value, datetime.timedelta):
        cell.set('office:value-type', 'time')
        cell.set('office:time-value', _iso_duration(value))
        cell.set('table:style-name', 'ce_time')
    elif isinstance(value, int):
        cell.set('office:value-type', 'float')
        cell.set('office:value', str(value))


def _iso_duration(duration: datetime.timedelta) -> str:
    """Format a duration as ISO 8601, truncated to milliseconds."""
    total_milliseconds = duration // datetime.timedelta(milliseconds=1)
    total_seconds, milliseconds = divmod(total_milliseconds, 1000)
    hours, remainder = divmod(total_seconds, 3600)
    minutes, whole_seconds = divmod(remainder, 60)

    return f'PT{hours}H{minutes}M{whole_seconds}.{milliseconds:03d}S'


def _settings() -> bytes:
    """The view settings that freeze the header row in LibreOffice."""
    root = ET.Element(
        'office:document-settings',
        {
            **NAMESPACES,
            # LibreOffice reads the name ooo:view-settings as a qualified name
            # and ignores the set if the ooo prefix is not declared.
            'xmlns:ooo': 'http://openoffice.org/2004/office',
            'office:version': ODF_VERSION,
        },
    )
    view_settings = ET.SubElement(
        ET.SubElement(root, 'office:settings'),
        'config:config-item-set',
        {'config:name': 'ooo:view-settings'},
    )
    view = ET.SubElement(
        ET.SubElement(
            view_settings,
            'config:config-item-map-indexed',
            {'config:name': 'Views'},
        ),
        'config:config-item-map-entry',
    )
    _add_config_item(view, 'ViewId', 'string', 'view1')
    sheet = ET.SubElement(
        ET.SubElement(view, 'config:config-item-map-named', {'config:name': 'Tables'}),
        'config:config-item-map-entry',
        {'config:name': SHEET_NAME},
    )
    _add_config_item(sheet, 'VerticalSplitMode', 'short', '2')
    _add_config_item(sheet, 'VerticalSplitPosition', 'int', '1')
    _add_config_item(sheet, 'ActiveSplitRange', 'short', '2')
    _add_config_item(sheet, 'PositionBottom', 'int', '1')

    return _serialize(root)


def _add_config_item(
    parent: ET.Element, name: str, value_type: str, value: str
) -> None:
    ET.SubElement(
        parent,
        'config:config-item',
        {'config:name': name, 'config:type': value_type},
    ).text = value


def _serialize(root: ET.Element) -> bytes:
    return ET.tostring(root, encoding='utf-8', xml_declaration=True)
