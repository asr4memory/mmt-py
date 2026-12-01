from mmt.transcripts.exporters.document import Layout, Span, build_document
from mmt.transcripts.normalize import normalize_content


def texts(document):
    """Each block as a list of paragraph texts."""
    return [
        [''.join(span.text for span in paragraph) for paragraph in block]
        for block in document.blocks
    ]


def test_the_document_carries_the_title_and_the_language(export_transcript):
    document = build_document(
        export_transcript, title='Interview', layout=Layout.SEGMENTS
    )

    assert document.title == 'Interview'
    assert document.language == 'de'


def test_segments_have_a_speaker_line_at_each_change_and_a_time_line(
    export_transcript,
):
    document = build_document(export_transcript, title='T', layout=Layout.SEGMENTS)

    assert texts(document) == [
        ['Alice:', '[00:00:00.000 --> 00:00:04.200]', 'Hi, wie geht es dir?'],
        ['s2:', '[00:00:04.200 --> 00:00:07.900]', 'Ich wohne [redacted]'],
        ['[no speaker]:', '[00:00:08.500 --> 00:00:10.000]', 'Aha, schön.'],
    ]


def test_segments_of_the_same_speaker_have_one_speaker_line(export_content):
    export_content['segments'][1]['speakerId'] = 's1'
    for word in export_content['segments'][1]['words']:
        word['speakerId'] = 's1'
    transcript = normalize_content(export_content)

    document = build_document(transcript, title='T', layout=Layout.SEGMENTS)

    assert [block[0] for block in texts(document)] == [
        'Alice:',
        '[00:00:04.200 --> 00:00:07.900]',
        '[no speaker]:',
    ]


def test_the_speaker_is_bold_and_the_time_italic(export_transcript):
    segments = build_document(export_transcript, title='T', layout=Layout.SEGMENTS)
    turns = build_document(export_transcript, title='T', layout=Layout.TURNS)

    assert segments.blocks[0][0] == [Span('Alice:', 'bold')]
    assert segments.blocks[0][1] == [Span('[00:00:00.000 --> 00:00:04.200]', 'italic')]
    assert turns.blocks[0][0] == [
        Span('Alice:', 'bold'),
        Span(' ', 'plain'),
        Span('[00:00:00]', 'italic'),
    ]


def test_turns_have_a_speaker_line_with_the_start_and_one_paragraph(
    export_transcript,
):
    document = build_document(export_transcript, title='T', layout=Layout.TURNS)

    assert texts(document) == [
        ['Alice: [00:00:00]', 'Hi, wie geht es dir?'],
        ['s2: [00:00:04]', 'Ich wohne [redacted]'],
        ['[no speaker]: [00:00:08]', 'Aha, schön.'],
    ]


def test_text_only_is_one_block_with_one_paragraph_per_segment(export_transcript):
    document = build_document(export_transcript, title='T', layout=Layout.TEXT)

    assert texts(document) == [
        ['Hi, wie geht es dir?', 'Ich wohne [redacted]', 'Aha, schön.'],
    ]
