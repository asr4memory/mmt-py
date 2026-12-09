import datetime
import xml.etree.ElementTree as ET

import pytest

from mmt.export import export_to_tei
from mmt.export.tei import TeiLayout
from mmt.transcript_format.schema import parse_mmt_content

TEI = '{http://www.tei-c.org/ns/1.0}'
XML_ID = '{http://www.w3.org/XML/1998/namespace}id'
XML_LANG = '{http://www.w3.org/XML/1998/namespace}lang'


def exported(transcript, **overrides):
    arguments = {
        'layout': TeiLayout.SEGMENTS,
        'title': 'Interview mit Alice',
        'media_filename': 'interview.wav',
        'media_type': 'audio/wav',
        'duration': 3600,
        'export_date': datetime.date(2026, 10, 18),
    } | overrides
    return export_to_tei(transcript, **arguments)


def parsed(transcript, **overrides):
    return ET.fromstring(exported(transcript, **overrides))


def test_the_document_starts_with_an_xml_declaration(export_transcript):
    assert exported(export_transcript).startswith(
        b"<?xml version='1.0' encoding='utf-8'?>\n<TEI "
    )


def test_the_header_names_the_transcript_and_the_export_date(export_transcript):
    root = parsed(export_transcript)

    assert root.find(f'.//{TEI}titleStmt/{TEI}title').text == 'Interview mit Alice'
    assert '2026-10-18' in root.find(f'.//{TEI}publicationStmt/{TEI}p').text


def test_the_header_describes_the_recording(export_transcript):
    recording = parsed(export_transcript).find(f'.//{TEI}recording')

    assert recording.get('type') == 'audio'
    assert recording.get('dur') == 'PT3600S'
    media = recording.find(f'{TEI}media')
    assert media.get('url') == 'interview.wav'
    assert media.get('mimeType') == 'audio/wav'


def test_a_file_that_is_not_audio_is_a_video_recording(export_transcript):
    root = parsed(export_transcript, media_type='video/mp4')

    assert root.find(f'.//{TEI}recording').get('type') == 'video'


def test_a_zero_duration_omits_only_the_duration(export_transcript):
    recording = parsed(export_transcript, duration=0).find(
        f'.//{TEI}sourceDesc/{TEI}recordingStmt/{TEI}recording'
    )

    assert recording.get('dur') is None
    assert recording.find(f'{TEI}media').get('url') == 'interview.wav'


def test_the_language_is_declared(export_transcript):
    root = parsed(export_transcript)

    assert root.get(XML_LANG) == 'de'
    assert root.find(f'.//{TEI}langUsage/{TEI}language').get('ident') == 'de'


def test_a_null_language_omits_the_language_declarations(export_content):
    export_content['language'] = None
    root = parsed(parse_mmt_content(export_content))

    assert root.get(XML_LANG) is None
    assert root.find(f'.//{TEI}langUsage') is None


def test_every_speaker_is_a_person(export_transcript):
    persons = parsed(export_transcript).findall(f'.//{TEI}listPerson/{TEI}person')

    assert [(p.get(XML_ID), p.find(f'{TEI}persName').text) for p in persons] == [
        ('s1', 'Alice'),
        ('s2', 's2'),
    ]


def test_no_speakers_omits_the_participant_list(export_content):
    export_content['speakers'] = []
    for segment in export_content['segments']:
        segment['speakerId'] = None
        for word in segment['words']:
            word['speakerId'] = None
    root = parsed(parse_mmt_content(export_content))

    assert root.find(f'.//{TEI}particDesc') is None


def test_the_timeline_has_one_point_per_distinct_timestamp(export_transcript):
    timeline = parsed(export_transcript).find(f'.//{TEI}timeline')

    assert timeline.get('unit') == 's'
    assert timeline.get('origin') == '#t0'
    points = [
        (when.get(XML_ID), when.get('absolute'), when.get('interval'))
        for when in timeline.findall(f'{TEI}when')
    ]
    # sg1 ends where sg2 starts, so 4.2 is one point.
    assert points == [
        ('t0', '00:00:00', None),
        ('t1', None, '4.2'),
        ('t2', None, '7.9'),
        ('t3', None, '8.5'),
        ('t4', None, '10'),
    ]
    for when in timeline.findall(f'{TEI}when')[1:]:
        assert when.get('since') == '#t0'


def test_a_segment_not_starting_at_zero_still_has_the_origin(export_content):
    # Only sg3 is kept, so the maps its words do not reference are emptied.
    export_content['segments'] = export_content['segments'][2:]
    export_content['mentions'] = {}
    export_content['entities'] = {}
    export_content['redactions'] = {}
    timeline = parsed(parse_mmt_content(export_content)).find(f'.//{TEI}timeline')

    whens = timeline.findall(f'{TEI}when')
    assert [when.get(XML_ID) for when in whens] == ['t0', 't1', 't2']
    assert whens[1].get('interval') == '8.5'


def test_every_segment_is_an_utterance(export_transcript):
    utterances = parsed(export_transcript).findall(f'.//{TEI}body/{TEI}u')

    assert [
        (u.get(XML_ID), u.get('who'), u.get('start'), u.get('end'), u.text)
        for u in utterances
    ] == [
        ('sg1', '#s1', '#t0', '#t1', 'Hi, wie geht es dir?'),
        ('sg2', '#s2', '#t1', '#t2', 'Ich wohne [redacted]'),
        ('sg3', None, '#t3', '#t4', 'Aha, schön.'),
    ]


def test_markup_characters_are_escaped_by_the_serialiser(export_content):
    export_content['speakers'][0]['name'] = 'A & <B>'
    export_content['segments'][0]['words'][0]['word'] = '<Hi>'
    result = exported(parse_mmt_content(export_content))

    assert b'A &amp; &lt;B&gt;' in result
    root = ET.fromstring(result)
    assert root.find(f'.//{TEI}persName').text == 'A & <B>'
    assert root.find(f'.//{TEI}u').text.startswith('<Hi>')


def test_the_tei_namespace_is_the_default_after_another_is_registered(
    export_transcript, monkeypatch
):
    # WeasyPrint registers its own namespace under the empty prefix in the
    # process-wide registry of ElementTree.
    monkeypatch.setattr(ET, '_namespace_map', dict(ET._namespace_map))
    ET.register_namespace('', 'http://www.w3.org/2000/svg')

    assert b'\n<TEI xmlns="http://www.tei-c.org/ns/1.0"' in exported(export_transcript)


# The word layout, after ISO 24624.


def words_root(transcript):
    return parsed(transcript, layout=TeiLayout.WORDS)


def times(root):
    """Each timeline point's id mapped to its time in seconds."""
    return {
        when.get(XML_ID): float(when.get('interval') or 0)
        for when in root.iter(f'{TEI}when')
    }


def tokens(block):
    """The tokens of a block's contribution as (tag, text) pairs."""
    seg = block.find(f'{TEI}u/{TEI}seg')
    return [
        (element.tag.removeprefix(TEI), element.text)
        for element in seg
        if element.tag != f'{TEI}anchor'
    ]


def test_the_timeline_precedes_the_body_in_the_text(export_transcript):
    text = words_root(export_transcript).find(f'{TEI}text')

    assert [child.tag for child in text] == [f'{TEI}timeline', f'{TEI}body']


def test_every_segment_is_an_annotation_block_from_its_start_to_its_end(
    export_transcript,
):
    root = words_root(export_transcript)
    points = times(root)
    blocks = root.findall(f'.//{TEI}body/{TEI}annotationBlock')

    assert [
        (
            block.get(XML_ID),
            block.get('who'),
            points[block.get('start').removeprefix('#')],
            points[block.get('end').removeprefix('#')],
        )
        for block in blocks
    ] == [
        ('sg1', '#s1', 0.0, 4.2),
        ('sg2', '#s2', 4.2, 7.9),
        ('sg3', None, 8.5, 10.0),
    ]
    seg = blocks[0].find(f'{TEI}u/{TEI}seg')
    assert seg.get('type') == 'contribution'
    anchors = seg.findall(f'{TEI}anchor')
    assert [anchors[0], anchors[-1]] == [seg[0], seg[-1]]
    assert anchors[0].get('synch') == blocks[0].get('start')
    assert anchors[-1].get('synch') == blocks[0].get('end')


def test_words_and_trailing_punctuation_are_separate_tokens(export_transcript):
    blocks = words_root(export_transcript).findall(f'.//{TEI}annotationBlock')

    assert tokens(blocks[0]) == [
        ('w', 'Hi'),
        ('pc', ','),
        ('w', 'wie'),
        ('w', 'geht'),
        ('w', 'es'),
        ('w', 'dir'),
        ('pc', '?'),
    ]


def test_every_word_is_synchronised_to_its_start(export_transcript):
    root = words_root(export_transcript)
    points = times(root)
    words = root.find(f'.//{TEI}annotationBlock').findall(f'.//{TEI}w')

    assert [
        (w.get(XML_ID), points[w.get('synch').removeprefix('#')]) for w in words
    ] == [('w1', 0.0), ('w2', 0.4), ('w3', 1.1), ('w4', 1.7), ('w5', 2.1)]


def test_a_redacted_run_is_one_word_at_the_start_of_the_run(export_transcript):
    root = words_root(export_transcript)
    points = times(root)
    block = root.findall(f'.//{TEI}annotationBlock')[1]

    assert tokens(block) == [('w', 'Ich'), ('w', 'wohne'), ('w', '[redacted]')]
    redacted = block.findall(f'.//{TEI}w')[2]
    assert points[redacted.get('synch').removeprefix('#')] == 5.5


def test_a_word_of_punctuation_only_is_a_punctuation_token(export_content):
    export_content['segments'][2]['words'][1]['word'] = '…'
    root = words_root(parse_mmt_content(export_content))

    assert tokens(root.findall(f'.//{TEI}annotationBlock')[2]) == [
        ('w', 'Aha'),
        ('pc', ','),
        ('pc', '…'),
    ]


def test_a_pause_within_a_segment_is_between_its_words(export_content):
    words = export_content['segments'][0]['words']
    # w2 ends at 1.0; the words after it start 2.5 s later.
    words[2].update(start=3.5, end=3.7)
    words[3].update(start=3.8, end=3.9)
    words[4].update(start=4.0, end=4.2)
    block = words_root(parse_mmt_content(export_content)).find(
        f'.//{TEI}annotationBlock'
    )

    seg = block.find(f'{TEI}u/{TEI}seg')
    pause = seg.find(f'{TEI}pause')
    assert pause.get('dur') == 'PT2.5S'
    assert [child.tag.removeprefix(TEI) for child in seg][3:6] == ['w', 'pause', 'w']


@pytest.mark.parametrize(('gap', 'expected'), [(1.9, None), (2.6, 'PT2.6S')])
def test_a_pause_between_segments_is_in_the_body_between_the_blocks(
    export_content, gap, expected
):
    # sg2 ends at 7.9; sg3 is moved so that it starts gap seconds later.
    start = 7.9 + gap
    export_content['segments'][2].update(start=start, end=start + 1.5)
    export_content['segments'][2]['words'][0].update(start=start, end=start + 0.7)
    export_content['segments'][2]['words'][1].update(start=start + 0.8, end=start + 1.5)
    body = words_root(parse_mmt_content(export_content)).find(f'.//{TEI}body')

    children = [child.tag.removeprefix(TEI) for child in body]
    if expected is None:
        assert 'pause' not in children
    else:
        assert children == [
            'annotationBlock',
            'annotationBlock',
            'pause',
            'annotationBlock',
        ]
        assert body.find(f'{TEI}pause').get('dur') == expected
