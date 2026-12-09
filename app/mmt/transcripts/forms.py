from enum import StrEnum

from django import forms
from django.utils.translation import gettext_lazy as _

from mmt.export.document import Layout
from mmt.export.maxqda import MaxqdaLayout
from mmt.export.tei import TeiLayout
from mmt.transcripts.models import Transcript


class TranscriptLabelForm(forms.ModelForm):
    """Validates the label of a transcript on its way in from a client."""

    class Meta:
        model = Transcript
        fields = ['label']


LAYOUT_LABELS = {
    Layout.SEGMENTS: _('Segment by segment, with exact start and end times'),
    Layout.TURNS: _('One paragraph per speaker turn'),
    Layout.TEXT: _('Text only'),
}

MAXQDA_LAYOUT_LABELS = {
    MaxqdaLayout.SEGMENTS_WITHOUT_SPEAKERS: _(
        'Content analysis without speakers, with a timestamp for each segment'
    ),
    MaxqdaLayout.SEGMENTS: _('Analysis by speaker, with a timestamp for each segment'),
    MaxqdaLayout.TURNS: _(
        'Analysis of speaker turns, with a timestamp at each change of speaker, '
        'for example for focus groups'
    ),
}

TEI_LAYOUT_LABELS = {
    TeiLayout.SEGMENTS: _(
        'One utterance per segment, for digital editions and text corpora'
    ),
    TeiLayout.WORDS: _(
        'Word by word after ISO 24624, for linguistic corpus tools such as EXMARaLDA'
    ),
}


class LayoutForm(forms.Form):
    """The layout of an export. The layouts offered, in their order, and the
    default are given per export; a missing layout selects the default."""

    layout = forms.ChoiceField(
        widget=forms.RadioSelect(attrs={'class': 'checkbox__input'})
    )

    def __init__(self, data=None, *, labels: dict[StrEnum, str], default: StrEnum):
        if data is not None and 'layout' not in data:
            data = {**dict(data.items()), 'layout': default.value}
        super().__init__(data, initial={'layout': default.value})
        self.fields['layout'].choices = [
            (layout.value, label) for layout, label in labels.items()
        ]
        self._layout_type = type(default)

    @property
    def selected_layout(self) -> StrEnum:
        return self._layout_type(self.cleaned_data['layout'])


def word_processor_form(data=None) -> LayoutForm:
    return LayoutForm(data, labels=LAYOUT_LABELS, default=Layout.SEGMENTS)


def pdf_form(data=None) -> LayoutForm:
    labels = {
        layout: LAYOUT_LABELS[layout] for layout in (Layout.SEGMENTS, Layout.TURNS)
    }
    return LayoutForm(data, labels=labels, default=Layout.TURNS)


def maxqda_form(data=None) -> LayoutForm:
    return LayoutForm(data, labels=MAXQDA_LAYOUT_LABELS, default=MaxqdaLayout.SEGMENTS)


def tei_form(data=None) -> LayoutForm:
    return LayoutForm(data, labels=TEI_LAYOUT_LABELS, default=TeiLayout.SEGMENTS)
