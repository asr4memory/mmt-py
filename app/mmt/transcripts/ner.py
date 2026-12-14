"""Batches of words for the NER worker, and the merge of its results."""

from uuid import uuid4


def _new_id(prefix: str) -> str:
    return f'{prefix}_{uuid4().hex}'


def speaker_turn_batches(content: dict) -> list[list[dict]]:
    """Group segments into speaker turns: runs of consecutive segments with
    equal ``speakerId``. ``None`` is a value like any other, so a
    speakerless transcript is one single turn (the NER service windows long
    batches internally). Returns each turn's word dicts in flattened order.
    """
    batches = []
    previous_speaker = object()
    for segment in content['segments']:
        if segment['speakerId'] != previous_speaker:
            previous_speaker = segment['speakerId']
            batches.append([])
        batches[-1].extend(segment['words'])
    return batches


def apply_mention_spans(
    content: dict, results: list[list[dict]], batches: list[list[dict]]
) -> dict:
    """Materialise the NER service's word-index spans into mentions.

    ``results`` is the ``/extract`` response and ``batches`` the exact
    batch list the request was built from — the same word dicts by
    reference, so request and merge cannot disagree on the mapping. Each
    span is a half-open ``{start, end, label, score}`` over its batch's
    word indices, with spans within a batch guaranteed non-overlapping by
    the service. Each span becomes one entry in the transcript-level
    ``mentions`` map, whose ``type`` is the span's ``label``, and the
    covered words point at it via ``mentionId``
    — a span crossing a segment boundary yields one cross-segment mention.
    Pre-existing mentions and word links are replaced. Mutates and returns
    ``content``.
    """
    for segment in content['segments']:
        for word in segment['words']:
            word['mentionId'] = None

    mentions = {}
    for words, spans in zip(batches, results, strict=True):
        for span in spans:
            mention_id = _new_id('men')
            mentions[mention_id] = {'type': span['label'], 'score': span['score']}
            for index in range(span['start'], span['end']):
                words[index]['mentionId'] = mention_id
    content['mentions'] = mentions
    return content
