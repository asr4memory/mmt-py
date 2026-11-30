"""Export for the import into Oral-History.Digital: one tab-separated row per segment.

The format follows the tool whose output Oral-History.Digital imports: a
start timecode, the speaker name and the text. The format has no end times,
so pauses are written into the text as <pN> markers.
"""

import csv
import io

from mmt.transcripts.exporters.speakers import speaker_labels_by_id
from mmt.transcripts.exporters.timecode import hhmmssmmm
from mmt.transcripts.exporters.words import word_text
from mmt.transcripts.mmt_schema import Transcript, Word

PAUSE_THRESHOLD = 2.0


def export_to_ohd(transcript: Transcript, *, pause_markers: bool) -> bytes:
    speaker_labels = speaker_labels_by_id(transcript)
    texts = _segment_texts(transcript, pause_markers=pause_markers)

    output = io.StringIO(newline='')
    writer = csv.writer(output, delimiter='\t')
    writer.writerow(['IN', 'SPEAKER', 'TRANSCRIPT'])

    for segment, text in zip(transcript.segments, texts, strict=True):
        speaker = (
            speaker_labels[segment.speakerId] if segment.speakerId is not None else ''
        )
        writer.writerow([hhmmssmmm(segment.start), speaker, text])

    return output.getvalue().encode('utf-8')


def _segment_texts(transcript: Transcript, *, pause_markers: bool) -> list[str]:
    """The text of each segment, with a pause marker at the position of each pause.

    A gap of at least PAUSE_THRESHOLD seconds between two consecutive words is
    a pause, also across segments. Its marker follows the word before the gap,
    so a pause between segments is marked at the end of the preceding one. A
    run of words of the same redaction is one marker, and a pause within the
    run is not marked.
    """
    texts: list[list[str]] = [[] for _ in transcript.segments]
    previous: Word | None = None
    previous_index = 0

    for index, segment in enumerate(transcript.segments):
        for word in segment.words:
            continues_redaction = (
                previous is not None
                and word.redactionId is not None
                and word.redactionId == previous.redactionId
            )
            if pause_markers and previous is not None and not continues_redaction:
                gap = word.start - previous.end
                if gap >= PAUSE_THRESHOLD:
                    texts[previous_index].append(f'<p{int(gap)}>')
            if not continues_redaction:
                texts[index].append(word_text(word))
            previous, previous_index = word, index

    return [' '.join(words) for words in texts]
