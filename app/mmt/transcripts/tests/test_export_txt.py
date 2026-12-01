from mmt.transcripts.exporters.document import Layout, build_document
from mmt.transcripts.exporters.txt import export_to_txt


def exported(transcript, layout):
    document = build_document(transcript, title='Interview', layout=layout)
    return export_to_txt(document)


def test_segments(export_transcript):
    assert exported(export_transcript, Layout.SEGMENTS).decode('utf-8') == (
        'Interview\n'
        '\n'
        'Alice:\n'
        '[00:00:00.000 --> 00:00:04.200]\n'
        'Hi, wie geht es dir?\n'
        '\n'
        's2:\n'
        '[00:00:04.200 --> 00:00:07.900]\n'
        'Ich wohne [redacted]\n'
        '\n'
        '[no speaker]:\n'
        '[00:00:08.500 --> 00:00:10.000]\n'
        'Aha, schön.\n'
    )


def test_turns(export_transcript):
    assert exported(export_transcript, Layout.TURNS).decode('utf-8') == (
        'Interview\n'
        '\n'
        'Alice: [00:00:00]\n'
        'Hi, wie geht es dir?\n'
        '\n'
        's2: [00:00:04]\n'
        'Ich wohne [redacted]\n'
        '\n'
        '[no speaker]: [00:00:08]\n'
        'Aha, schön.\n'
    )


def test_text_only(export_transcript):
    assert exported(export_transcript, Layout.TEXT).decode('utf-8') == (
        'Interview\n\nHi, wie geht es dir?\nIch wohne [redacted]\nAha, schön.\n'
    )


def test_the_file_is_utf8_without_a_byte_order_mark(export_transcript):
    assert exported(export_transcript, Layout.TEXT).startswith(b'Interview\n')
