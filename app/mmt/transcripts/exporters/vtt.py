"""Export as WebVTT: one cue per segment for reading along, or one cue per word
for checking the word timing in a player."""

from mmt.transcripts.exporters.speakers import speaker_labels_by_id
from mmt.transcripts.exporters.timecode import hhmmssmmm
from mmt.transcripts.exporters.words import segment_text, word_text
from mmt.transcripts.mmt_schema import Segment, Transcript, Word


def export_to_vtt(transcript: Transcript) -> bytes:
    speaker_labels = speaker_labels_by_id(transcript)

    cues = [_cue(segment, speaker_labels) for segment in transcript.segments]
    return _file(cues)


def export_to_vtt_words(transcript: Transcript) -> bytes:
    """One cue per word. A redacted word is its own marker with its own times."""
    speaker_labels = speaker_labels_by_id(transcript)

    cues = [
        _word_cue(word, segment, speaker_labels)
        for segment in transcript.segments
        for word in segment.words
    ]
    return _file(cues)


def _file(cues: list[str]) -> bytes:
    # One blank line after the header and one between cues.
    return ('WEBVTT\n\n' + '\n\n'.join(cues) + '\n').encode('utf-8')


def _cue(segment: Segment, speaker_labels: dict[str, str]) -> str:
    times = f'{hhmmssmmm(segment.start)} --> {hhmmssmmm(segment.end)}'
    text = segment_text(segment, merge_redactions=True)

    # Cues are not numbered: VTT allows an optional identifier line, and no
    # player requires it.
    return f'{times}\n{_voiced(text, segment, speaker_labels)}'


def _word_cue(word: Word, segment: Segment, speaker_labels: dict[str, str]) -> str:
    times = f'{hhmmssmmm(word.start)} --> {hhmmssmmm(word.end)}'
    return f'{times}\n{_voiced(word_text(word), segment, speaker_labels)}'


def _voiced(text: str, segment: Segment, speaker_labels: dict[str, str]) -> str:
    """The escaped text, with the voice tag of the segment's speaker if it has one."""
    if segment.speakerId is None:
        return _escape(text)

    return f'<v {_escape(speaker_labels[segment.speakerId])}>{_escape(text)}'


def _escape(text: str) -> str:
    """Escape the three characters that are markup in VTT cue text."""
    return text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
