from django import forms
from django.utils.translation import gettext_lazy as _

from mmt.transcripts.models import Transcript


class TranscriptLabelForm(forms.ModelForm):
    """Validates the label of a transcript on its way in from a client."""

    class Meta:
        model = Transcript
        fields = ['label']


LAYOUT_LABELS = {
    'segments': _('Segment by segment, with exact start and end times'),
    'turns': _('One paragraph per speaker turn'),
    'text': _('Text only'),
}

MAXQDA_LAYOUT_LABELS = {
    'segments-without-speakers': _(
        'Content analysis without speakers, with a timestamp for each segment'
    ),
    'segments': _('Analysis by speaker, with a timestamp for each segment'),
    'turns': _(
        'Analysis of speaker turns, with a timestamp at each change of speaker, '
        'for example for focus groups'
    ),
}

TEI_LAYOUT_LABELS = {
    'segments': _('One utterance per segment, for digital editions and text corpora'),
    'words': _(
        'Word by word after ISO 24624, for linguistic corpus tools such as EXMARaLDA'
    ),
}


class LayoutForm(forms.Form):
    """The layout of an export. The layouts offered, in their order, and the
    default are given per export; a missing layout selects the default."""

    layout = forms.ChoiceField(
        widget=forms.RadioSelect(attrs={'class': 'checkbox__input'})
    )

    def __init__(self, data=None, *, labels: dict[str, str], default: str):
        if data is not None and 'layout' not in data:
            data = {**dict(data.items()), 'layout': default}
        super().__init__(data, initial={'layout': default})
        self.fields['layout'].choices = list(labels.items())

    @property
    def selected_layout(self) -> str:
        return self.cleaned_data['layout']


def word_processor_form(data=None) -> LayoutForm:
    return LayoutForm(data, labels=LAYOUT_LABELS, default='segments')


def pdf_form(data=None) -> LayoutForm:
    labels = {layout: LAYOUT_LABELS[layout] for layout in ('segments', 'turns')}
    return LayoutForm(data, labels=labels, default='turns')


def maxqda_form(data=None) -> LayoutForm:
    return LayoutForm(data, labels=MAXQDA_LAYOUT_LABELS, default='segments')


def tei_form(data=None) -> LayoutForm:
    return LayoutForm(data, labels=TEI_LAYOUT_LABELS, default='segments')
