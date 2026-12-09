import pytest

from mmt.export.maxqda import MaxqdaLayout, export_to_maxqda
from mmt.transcript_format.schema import parse_mmt_content


def exported(transcript, layout):
    return export_to_maxqda(transcript, layout=layout).decode('utf-8')


def test_one_line_per_segment_with_speakers(export_transcript):
    assert exported(export_transcript, MaxqdaLayout.SEGMENTS) == (
        '0:00:00.0\tAlice:\tHi, wie geht es dir?\n'
        '0:00:04.2\ts2:\tIch wohne [redacted]\n'
        '0:00:08.5\t[no speaker]:\tAha, schön.\n'
    )


def test_one_line_per_segment_without_speakers(export_transcript):
    assert exported(export_transcript, MaxqdaLayout.SEGMENTS_WITHOUT_SPEAKERS) == (
        '0:00:00.0\tHi, wie geht es dir?\n'
        '0:00:04.2\tIch wohne [redacted]\n'
        '0:00:08.5\tAha, schön.\n'
    )


def test_one_line_per_speaker_turn(export_content):
    # sg2 moves to speaker s1 and starts 2.5 s after the end of sg1, so the
    # first turn spans two segments with a pause between them.
    segment = export_content['segments'][1]
    segment['speakerId'] = 's1'
    for word in segment['words']:
        word['speakerId'] = 's1'
        word['start'] += 2.5
        word['end'] += 2.5
    segment['start'] += 2.5
    segment['end'] += 2.5
    export_content['segments'][2]['start'] = 10.5
    export_content['segments'][2]['end'] = 12.0
    export_content['segments'][2]['words'][0].update(start=10.5, end=11.2)
    export_content['segments'][2]['words'][1].update(start=11.3, end=12.0)
    transcript = parse_mmt_content(export_content)

    assert exported(transcript, MaxqdaLayout.TURNS) == (
        '0:00:00.0\tAlice:\tHi, wie geht es dir? [Pause 2,5 s] Ich wohne [redacted]\n'
        '0:00:10.5\t[no speaker]:\tAha, schön.\n'
    )


@pytest.mark.parametrize(
    ('next_start', 'marker'),
    [(3.0, '[Pause 2,0 s]'), (3.35, '[Pause 2,4 s]'), (2.9, None)],
)
def test_a_pause_is_marked_in_seconds_with_one_decimal_place_at_its_position(
    export_content, next_start, marker
):
    words = export_content['segments'][0]['words']
    # w2 ends at 1.0. The words after it are moved behind the gap.
    words[2].update(start=next_start, end=next_start + 0.2)
    words[3].update(start=next_start + 0.3, end=next_start + 0.5)
    words[4].update(start=next_start + 0.6, end=4.2)
    transcript = parse_mmt_content(export_content)

    first_line = exported(transcript, MaxqdaLayout.SEGMENTS).splitlines()[0]

    expected = (
        'Hi, wie geht es dir?' if marker is None else f'Hi, wie {marker} geht es dir?'
    )
    assert first_line == f'0:00:00.0\tAlice:\t{expected}'
