import json

import pydantic
from django import forms
from django.utils.translation import gettext_lazy as _
from django_json_widget.widgets import JSONEditorWidget
from staf import from_whisper, parse_staf_content

from mmt.transcripts.asr import AsrInfo
from mmt.transcripts.models import WHISPERX_LANGUAGES, Transcript, TranscriptionJob
from mmt.uploaded_files.models import UploadedFile


class UploadedFileForm(forms.ModelForm):
    class Meta:
        model = UploadedFile
        fields = ['filename', 'media_type', 'size']


class TranscriptionJobForm(forms.ModelForm):
    language = forms.ChoiceField(
        choices=[('', _('Detect automatically'))] + WHISPERX_LANGUAGES,
        required=False,
        label=_('Language'),
    )

    class Meta:
        model = TranscriptionJob
        fields = ['model', 'language', 'diarize']
        labels = {'diarize': _('Recognize speakers')}
        widgets = {'model': forms.Select}

    def __init__(self, *args, info: AsrInfo | None = None, **kwargs):
        """Without info, model accepts any name; the service rejects unknown ones."""
        super().__init__(*args, **kwargs)
        if info is None:
            return
        self.fields['model'].widget.choices = [
            (model.name, model.name) for model in info.models
        ]
        self.fields['model'].initial = info.default_model
        if not info.diarization:
            del self.fields['diarize']


class TranscriptForm(forms.ModelForm):
    CONTENT_SOURCE_CHOICES = [
        ('json', _('Paste JSON')),
        ('file', _('Upload file')),
    ]

    content_source = forms.ChoiceField(
        choices=CONTENT_SOURCE_CHOICES,
        initial='json',
        required=False,
        widget=forms.RadioSelect,
        label=_('Content source'),
    )
    content_file = forms.FileField(
        required=False,
        label=_('Content file'),
        widget=forms.ClearableFileInput(attrs={'accept': '.json,application/json'}),
    )

    class Meta:
        model = Transcript
        fields = ['label', 'content']

        widgets = {
            'label': forms.TextInput(attrs={'placeholder': _('Name your transcript')}),
            'content': JSONEditorWidget,
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Only one of the two sources is filled in, so neither is required on
        # its own; clean() enforces that the selected source is present.
        self.fields['content'].required = False

    def clean(self):
        cleaned_data = super().clean()
        source = cleaned_data.get('content_source') or 'json'

        if source == 'file':
            # The pasted JSON editor is irrelevant in file mode; discard any
            # error it may have produced.
            self.errors.pop('content', None)
            cleaned_data.pop('content', None)

            uploaded = cleaned_data.get('content_file')
            if not uploaded:
                self.add_error('content_file', _('Please upload a JSON file.'))
            else:
                try:
                    cleaned_data['content'] = json.loads(uploaded.read())
                except json.JSONDecodeError, UnicodeDecodeError:
                    self.add_error(
                        'content_file',
                        _('The uploaded file is not valid JSON.'),
                    )
                else:
                    self._convert_content(cleaned_data, 'content_file')
        else:
            if cleaned_data.get('content') in (None, ''):
                self.add_error('content', _('Please paste the transcript JSON.'))
            else:
                self._convert_content(cleaned_data, 'content')

        return cleaned_data

    def _convert_content(self, cleaned_data: dict, field: str) -> None:
        """Replace the input in cleaned_data with validated staf content, or add
        each problem found as an error of field.

        Input that declares the staf format is read as staf, any other input as
        Whisper or WhisperX output."""
        content = cleaned_data['content']
        is_staf = isinstance(content, dict) and content.get('format') == 'staf'
        try:
            transcript = (
                parse_staf_content(content) if is_staf else from_whisper(content)
            )
        except pydantic.ValidationError as error:
            self.add_error(
                field, [_problem_message(problem) for problem in error.errors()]
            )
        else:
            cleaned_data['content'] = transcript.model_dump()


def _problem_message(problem) -> str:
    """The message, prefixed with the location unless it concerns the whole document."""
    location = '.'.join(str(part) for part in problem['loc'])
    return f'{location}: {problem["msg"]}' if location else problem['msg']
