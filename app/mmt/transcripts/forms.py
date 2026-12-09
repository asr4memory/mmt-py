from django import forms
from django.utils.translation import gettext_lazy as _

from mmt.export.document import Layout
from mmt.export.maxqda import MaxqdaLayout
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


class DocumentExportForm(forms.Form):
    """The layout of a document export. The layouts a format allows and its
    default are given per format; a missing layout selects the default."""

    layout = forms.ChoiceField(
        widget=forms.RadioSelect(attrs={'class': 'checkbox__input'})
    )

    def __init__(self, data=None, *, layouts: list[Layout], default: Layout):
        if data is not None and 'layout' not in data:
            data = {**dict(data.items()), 'layout': default}
        super().__init__(data, initial={'layout': default})
        self.fields['layout'].choices = [
            (layout.value, LAYOUT_LABELS[layout]) for layout in layouts
        ]

    @classmethod
    def for_word_processor(cls, data=None) -> DocumentExportForm:
        return cls(
            data,
            layouts=[Layout.SEGMENTS, Layout.TURNS, Layout.TEXT],
            default=Layout.SEGMENTS,
        )

    @classmethod
    def for_pdf(cls, data=None) -> DocumentExportForm:
        return cls(data, layouts=[Layout.SEGMENTS, Layout.TURNS], default=Layout.TURNS)

    @property
    def selected_layout(self) -> Layout:
        return Layout(self.cleaned_data['layout'])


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


class MaxqdaExportForm(forms.Form):
    """The layout of the MAXQDA export; a missing layout selects one line per
    segment with speakers."""

    layout = forms.ChoiceField(
        choices=[
            (layout.value, label) for layout, label in MAXQDA_LAYOUT_LABELS.items()
        ],
        widget=forms.RadioSelect(attrs={'class': 'checkbox__input'}),
    )

    def __init__(self, data=None):
        default = MaxqdaLayout.SEGMENTS
        if data is not None and 'layout' not in data:
            data = {**dict(data.items()), 'layout': default}
        super().__init__(data, initial={'layout': default})

    @property
    def selected_layout(self) -> MaxqdaLayout:
        return MaxqdaLayout(self.cleaned_data['layout'])
