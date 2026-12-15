import json

from django.core.files.uploadedfile import SimpleUploadedFile

from mmt.uploaded_files.forms import TranscriptForm


def test_pasted_staf_content_is_kept(export_content, export_transcript):
    form = TranscriptForm({'label': 'Staf', 'content': json.dumps(export_content)})

    assert form.is_valid(), form.errors
    assert form.cleaned_data['content'] == export_transcript.model_dump()


def test_uploaded_staf_file_is_kept(export_content, export_transcript):
    json_file = SimpleUploadedFile(
        'transcript.json', json.dumps(export_content).encode()
    )
    form = TranscriptForm(
        {'label': 'Staf', 'content_source': 'file'}, {'content_file': json_file}
    )

    assert form.is_valid(), form.errors
    assert form.cleaned_data['content'] == export_transcript.model_dump()


def test_invalid_staf_content_is_not_imported_as_whisper(export_content):
    """The words alone would be valid Whisper input."""
    export_content['segments'][0]['speakerId'] = 'unknown'
    form = TranscriptForm({'label': 'Staf', 'content': json.dumps(export_content)})

    assert not form.is_valid()
    assert form.errors['content'] == [
        "Value error, segment sg1: unknown speakerId 'unknown'"
    ]


def test_content_that_is_not_an_object_is_rejected():
    form = TranscriptForm({'label': 'List', 'content': '[1]'})

    assert not form.is_valid()
    assert 'content' in form.errors
