"""The content of the document exports, independent of the file format.

A document is a title and a list of blocks. A block is a list of paragraphs,
and a gap follows each block. A paragraph is a list of styled spans. The
format writers only decide how a block, a paragraph and a style look.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

from mmt.transcripts.exporters.speakers import speaker_labels_by_id
from mmt.transcripts.exporters.timecode import hhmmss, hhmmssmmm
from mmt.transcripts.exporters.turns import speaker_turns
from mmt.transcripts.exporters.words import segment_text
from mmt.transcripts.mmt_schema import Transcript

NO_SPEAKER = '[no speaker]'


class Layout(StrEnum):
    SEGMENTS = 'segments'
    TURNS = 'turns'
    TEXT = 'text'


@dataclass(frozen=True)
class Span:
    text: str
    style: Literal['plain', 'bold', 'italic']


Paragraph = list[Span]
Block = list[Paragraph]


@dataclass(frozen=True)
class Document:
    title: str
    language: str | None
    blocks: list[Block]


def build_document(transcript: Transcript, *, title: str, layout: Layout) -> Document:
    if layout is Layout.SEGMENTS:
        blocks = _segment_blocks(transcript)
    elif layout is Layout.TURNS:
        blocks = _turn_blocks(transcript)
    else:
        # One block, so the paragraphs follow each other without gaps.
        blocks = [
            [
                [Span(segment_text(segment, merge_redactions=True), 'plain')]
                for segment in transcript.segments
            ]
        ]

    return Document(title=title, language=transcript.language, blocks=blocks)


def _segment_blocks(transcript: Transcript) -> list[Block]:
    """One block per segment. The first block and each block whose speaker
    differs from the previous one start with a speaker line."""
    speaker_labels = speaker_labels_by_id(transcript)

    blocks = []
    for index, segment in enumerate(transcript.segments):
        block: Block = []
        # No speaker counts as a speaker, so a change to it gets a line.
        if index == 0 or segment.speakerId != transcript.segments[index - 1].speakerId:
            name = _speaker_name(segment.speakerId, speaker_labels)
            block.append([Span(f'{name}:', 'bold')])
        times = f'[{hhmmssmmm(segment.start)} --> {hhmmssmmm(segment.end)}]'
        block.append([Span(times, 'italic')])
        block.append([Span(segment_text(segment, merge_redactions=True), 'plain')])
        blocks.append(block)

    return blocks


def _turn_blocks(transcript: Transcript) -> list[Block]:
    """One block per speaker turn: a speaker line with the start, then the text."""
    speaker_labels = speaker_labels_by_id(transcript)

    blocks = []
    for turn in speaker_turns(transcript):
        speaker_id = turn.speaker.id if turn.speaker is not None else None
        name = _speaker_name(speaker_id, speaker_labels)
        speaker_line = [
            Span(f'{name}:', 'bold'),
            Span(' ', 'plain'),
            Span(f'[{hhmmss(turn.start)}]', 'italic'),
        ]
        blocks.append([speaker_line, [Span(turn.text, 'plain')]])

    return blocks


def _speaker_name(speaker_id: str | None, speaker_labels: dict[str, str]) -> str:
    return NO_SPEAKER if speaker_id is None else speaker_labels[speaker_id]
