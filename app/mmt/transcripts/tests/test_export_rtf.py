from mmt.transcripts.exporters.document import Document, Layout, Span, build_document
from mmt.transcripts.exporters.rtf import export_to_rtf


def exported(document):
    return export_to_rtf(document).decode('ascii')


def test_the_file_is_an_rtf_group_with_the_title(export_transcript):
    text = exported(
        build_document(export_transcript, title='Interview', layout=Layout.TURNS)
    )

    assert text.startswith('{\\rtf1\\ansi')
    assert text.endswith('}\n')
    assert '\\b\\fs32 Interview\\par}' in text


def test_bold_and_italic_spans_are_groups(export_transcript):
    text = exported(build_document(export_transcript, title='T', layout=Layout.TURNS))

    assert '{\\b Alice:} {\\i [00:00:00]}\\par}' in text


def test_non_ascii_characters_are_written_as_signed_utf16_units():
    document = Document(
        title='T',
        language='de',
        blocks=[[[Span('ü 中 한 😀', 'plain')]]],
    )

    # 한 is U+D55C, above 32767, so its value is negative. 😀 is U+1F600,
    # written as the surrogates U+D83D and U+DE00.
    assert '\\u252? \\u20013? \\u-10916? \\u-10179?\\u-8704?' in exported(document)


def test_rtf_control_characters_are_escaped():
    document = Document(
        title='T', language=None, blocks=[[[Span('a\\b {c}', 'plain')]]]
    )

    assert 'a\\\\b \\{c\\}' in exported(document)
