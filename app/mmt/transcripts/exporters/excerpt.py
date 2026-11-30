"""The beginning of a transcript, for a preview of an export."""

from mmt.transcripts.mmt_schema import Transcript


def excerpt(transcript: Transcript, segment_count: int) -> Transcript:
    """A copy of the transcript with only its first segment_count segments."""
    return transcript.model_copy(
        update={'segments': transcript.segments[:segment_count]}
    )
