"""Grouping segments into speaker turns, for the formats meant for reading."""

from dataclasses import dataclass

from mmt.export.words import segment_text
from mmt.transcript_format.schema import Segment, Speaker, Transcript


@dataclass(frozen=True)
class SpeakerTurn:
    start: float
    end: float
    speaker: Speaker | None
    text: str


def speaker_turns(
    transcript: Transcript, *, texts: list[str] | None = None
) -> list[SpeakerTurn]:
    """Join consecutive segments with the same speakerId into one turn.

    None is a speakerId like any other, so consecutive segments without a
    speaker are also one turn. texts, one per segment, replaces the plain
    segment texts, for example by texts with pause markers.
    """
    if texts is None:
        texts = [
            segment_text(segment, merge_redactions=True)
            for segment in transcript.segments
        ]
    speakers_by_id = {speaker.id: speaker for speaker in transcript.speakers}

    runs: list[list[tuple[Segment, str]]] = []
    for segment, text in zip(transcript.segments, texts, strict=True):
        if runs and runs[-1][-1][0].speakerId == segment.speakerId:
            runs[-1].append((segment, text))
        else:
            runs.append([(segment, text)])

    return [
        SpeakerTurn(
            start=run[0][0].start,
            end=run[-1][0].end,
            speaker=speakers_by_id.get(run[0][0].speakerId),
            text=' '.join(text for _, text in run),
        )
        for run in runs
    ]
