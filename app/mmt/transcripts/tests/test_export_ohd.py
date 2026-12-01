import csv
import io

import pytest

from mmt.transcripts.exporters import export_to_ohd, export_to_ohd_ods
from mmt.transcripts.normalize import normalize_content
from mmt.transcripts.tests.ods_cells import ods_rows


def rows(transcript, *, pause_markers):
    text = export_to_ohd(transcript, pause_markers=pause_markers).decode('utf-8')
    return list(csv.reader(io.StringIO(text, newline=''), delimiter='\t'))


def transcript_of(export_content, *segments):
    """A transcript with one segment per list of (start, end, word) tuples.

    A tuple may have a fourth element, the id of the word's redaction.
    """
    redaction_ids = {word[3] for words in segments for word in words if len(word) > 3}
    export_content['entities'] = {}
    export_content['mentions'] = {}
    export_content['redactions'] = {
        redaction_id: {'reason': 'Wohnort', 'start': None, 'end': None}
        for redaction_id in redaction_ids
    }
    export_content['segments'] = [
        {
            'id': f'sg{segment_number}',
            'start': words[0][0],
            'end': words[-1][1],
            'speakerId': 's1',
            'words': [
                {
                    'id': f'w{segment_number}_{word_number}',
                    'start': start,
                    'end': end,
                    'word': word,
                    'score': 1.0,
                    'speakerId': 's1',
                    'mentionId': None,
                    'redactionId': redaction[0] if redaction else None,
                }
                for word_number, (start, end, word, *redaction) in enumerate(words)
            ],
        }
        for segment_number, words in enumerate(segments)
    ]
    return normalize_content(export_content)


def texts(transcript):
    return [row[2] for row in rows(transcript, pause_markers=True)[1:]]


@pytest.mark.parametrize('pause_markers', [True, False])
def test_the_file_is_a_header_and_one_row_per_segment(export_transcript, pause_markers):
    assert rows(export_transcript, pause_markers=pause_markers) == [
        ['IN', 'SPEAKER', 'TRANSCRIPT'],
        ['00:00:00.000', 'Alice', 'Hi, wie geht es dir?'],
        ['00:00:04.200', 's2', 'Ich wohne [redacted]'],
        ['00:00:08.500', '', 'Aha, schön.'],
    ]


def test_columns_are_tab_separated_and_lines_end_with_crlf(export_transcript):
    assert export_to_ohd(export_transcript, pause_markers=True).startswith(
        b'IN\tSPEAKER\tTRANSCRIPT\r\n00:00:00.000\tAlice\t'
    )


@pytest.mark.parametrize(
    ('next_start', 'expected'),
    [
        (2.9, 'Eins Zwei'),
        (3.0, 'Eins <p2> Zwei'),
        (5.7, 'Eins <p4> Zwei'),
    ],
)
def test_a_pause_of_at_least_two_seconds_is_marked_in_whole_seconds(
    export_content, next_start, expected
):
    transcript = transcript_of(
        export_content, [(0.0, 1.0, 'Eins'), (next_start, 6.0, 'Zwei')]
    )

    assert texts(transcript) == [expected]


def test_a_pause_within_a_segment_is_marked_where_it_occurs(export_content):
    transcript = transcript_of(
        export_content,
        [(0.0, 1.0, 'Eins'), (4.0, 4.5, 'Zwei'), (7.0, 7.5, 'Drei')],
    )

    assert texts(transcript) == ['Eins <p3> Zwei <p2> Drei']


def test_a_pause_between_segments_is_marked_at_the_end_of_the_preceding_one(
    export_content,
):
    transcript = transcript_of(
        export_content, [(0.0, 1.0, 'Eins')], [(3.5, 4.0, 'Zwei')]
    )

    assert texts(transcript) == ['Eins <p2>', 'Zwei']


def test_a_pause_within_a_redaction_is_not_marked(export_content):
    transcript = transcript_of(
        export_content,
        [
            (0.0, 1.0, 'Ich'),
            (3.5, 4.0, 'wohne', 'r1'),
            (6.5, 7.0, 'in', 'r1'),
            (9.5, 10.0, 'Berlin.'),
        ],
    )

    assert texts(transcript) == ['Ich <p2> [redacted] <p2> Berlin.']


def test_without_pause_markers_no_pause_is_marked(export_content):
    transcript = transcript_of(
        export_content, [(0.0, 1.0, 'Eins')], [(3.5, 4.0, 'Zwei')]
    )

    assert [row[2] for row in rows(transcript, pause_markers=False)[1:]] == [
        'Eins',
        'Zwei',
    ]


@pytest.mark.parametrize('pause_markers', [True, False])
def test_the_ods_file_has_the_rows_of_the_tab_separated_file_as_text_cells(
    export_content, pause_markers
):
    transcript = transcript_of(
        export_content,
        [(0.0, 1.0, 'Eins'), (3.5, 4.0, 'Zwei')],
        [(4.1, 5.0, 'Drei')],
    )

    cells = ods_rows(export_to_ohd_ods(transcript, pause_markers=pause_markers))

    assert cells == [
        [('string', value) for value in row]
        for row in rows(transcript, pause_markers=pause_markers)
    ]
