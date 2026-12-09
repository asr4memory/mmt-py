"""Export for the import into Oral-History.Digital: one row per segment, as a
tab-separated file or as an OpenDocument spreadsheet.

Each row holds a start timecode, the speaker name and the text. The format
has no end times, so pauses are written into the text as <pN> markers.
"""

import csv
import io

from mmt.export.opendocument import Column, spreadsheet
from mmt.export.pauses import segment_texts
from mmt.export.speakers import speaker_labels_by_id
from mmt.export.timecode import hhmmssmmm
from mmt.transcript_format.schema import Transcript

HEADER = ['IN', 'SPEAKER', 'TRANSCRIPT']


def export_to_ohd(transcript: Transcript, *, pause_markers: bool) -> bytes:
    output = io.StringIO(newline='')
    writer = csv.writer(output, delimiter='\t')
    writer.writerow(HEADER)
    writer.writerows(_rows(transcript, pause_markers=pause_markers))

    return output.getvalue().encode('utf-8')


def export_to_ohd_ods(transcript: Transcript, *, pause_markers: bool) -> bytes:
    # The timecode is a text cell, because Oral-History.Digital reads it as text.
    columns = [
        Column(HEADER[0], '3cm'),
        Column(HEADER[1], '4cm'),
        Column(HEADER[2], '15cm', wrap=True),
    ]
    return spreadsheet(columns, _rows(transcript, pause_markers=pause_markers))


def _rows(transcript: Transcript, *, pause_markers: bool) -> list[list[str]]:
    speaker_labels = speaker_labels_by_id(transcript)
    texts = segment_texts(
        transcript, pause_marker=_pause_marker if pause_markers else None
    )

    return [
        [
            hhmmssmmm(segment.start),
            speaker_labels[segment.speakerId] if segment.speakerId is not None else '',
            text,
        ]
        for segment, text in zip(transcript.segments, texts, strict=True)
    ]


def _pause_marker(seconds: float) -> str:
    """<pN>, N being the pause in whole seconds, rounded down."""
    return f'<p{int(seconds)}>'
