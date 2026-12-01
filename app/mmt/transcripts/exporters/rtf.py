"""Export a document as Rich Text Format, for a word processor.

The file is ASCII: every other character is written as a Unicode control word.
"""

from mmt.transcripts.exporters.document import Document, Paragraph

# Space after a paragraph in twips (1/1440 inch): 0.6 cm after the title,
# 0.4 cm after a block.
TITLE_SPACE_AFTER = 340
GAP = 227


def export_to_rtf(document: Document) -> bytes:
    parts = [
        '{\\rtf1\\ansi\\ansicpg1252\\deff0\n',
        '{\\fonttbl{\\f0\\fswiss\\fcharset0 Arial;}}\n',
        '\\fs24\n',
        f'{{\\pard\\sa{TITLE_SPACE_AFTER}\\b\\fs32 {_escape(document.title)}\\par}}\n',
    ]
    for block in document.blocks:
        for index, paragraph in enumerate(block):
            # The last paragraph of a block carries the gap as its space after.
            space_after = GAP if index == len(block) - 1 else 0
            parts.append(f'{{\\pard\\sa{space_after} {_spans(paragraph)}\\par}}\n')
    parts.append('}\n')

    return ''.join(parts).encode('ascii')


def _spans(paragraph: Paragraph) -> str:
    result = []
    for span in paragraph:
        text = _escape(span.text)
        if span.style == 'bold':
            result.append(f'{{\\b {text}}}')
        elif span.style == 'italic':
            result.append(f'{{\\i {text}}}')
        else:
            result.append(text)
    return ''.join(result)


def _escape(text: str) -> str:
    """Escape the RTF control characters and write each character outside
    ASCII as \\uN? per UTF-16 code unit, N being a signed 16-bit value."""
    result = []
    for character in text:
        if character in '\\{}':
            result.append(f'\\{character}')
        elif ord(character) < 128:
            result.append(character)
        else:
            encoded = character.encode('utf-16-le')
            for offset in range(0, len(encoded), 2):
                unit = int.from_bytes(encoded[offset : offset + 2], 'little')
                signed = unit - 0x10000 if unit > 0x7FFF else unit
                # The ? is the replacement for a reader without Unicode support.
                result.append(f'\\u{signed}?')
    return ''.join(result)
