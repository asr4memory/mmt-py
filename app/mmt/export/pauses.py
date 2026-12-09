"""Pauses in a transcript, written into the segment texts as markers."""

from collections.abc import Callable

from mmt.export.words import word_text
from mmt.transcript_format.schema import Transcript, Word

PAUSE_THRESHOLD = 2.0


def segment_texts(
    transcript: Transcript, *, pause_marker: Callable[[float], str] | None
) -> list[str]:
    """The text of each segment, with a pause marker at the position of each pause.

    A gap of at least PAUSE_THRESHOLD seconds between two consecutive words is
    a pause, also across segments. Its marker, pause_marker(gap), follows the
    word before the gap, so a pause between segments is marked at the end of
    the preceding one. A run of words of the same redaction is one marker, and
    a pause within the run is not marked. Without pause_marker, no pause is
    marked.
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
            if (
                pause_marker is not None
                and previous is not None
                and not continues_redaction
            ):
                gap = word.start - previous.end
                if gap >= PAUSE_THRESHOLD:
                    texts[previous_index].append(pause_marker(gap))
            if not continues_redaction:
                texts[index].append(word_text(word))
            previous, previous_index = word, index

    return [' '.join(words) for words in texts]
