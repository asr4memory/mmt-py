"""Export as OpenDocument spreadsheet: one row per segment, for a spreadsheet.

The columns are those of the CSV export. Start and end are time values, so
the spreadsheet can calculate with them.
"""

import datetime

from mmt.transcripts.exporters.opendocument import Cell, Column, spreadsheet
from mmt.transcripts.exporters.speakers import speaker_labels_by_id
from mmt.transcripts.exporters.words import segment_text
from mmt.transcripts.mmt_schema import Transcript

COLUMNS = [
    Column('index', '1.5cm'),
    Column('start', '3cm'),
    Column('end', '3cm'),
    Column('speaker', '4cm'),
    Column('text', '15cm', wrap=True),
]


def export_to_ods(transcript: Transcript) -> bytes:
    speaker_labels = speaker_labels_by_id(transcript)

    rows: list[list[Cell]] = [
        [
            index,
            datetime.timedelta(seconds=segment.start),
            datetime.timedelta(seconds=segment.end),
            speaker_labels[segment.speakerId]
            if segment.speakerId is not None
            else None,
            segment_text(segment, merge_redactions=True),
        ]
        for index, segment in enumerate(transcript.segments, start=1)
    ]
    return spreadsheet(COLUMNS, rows)
