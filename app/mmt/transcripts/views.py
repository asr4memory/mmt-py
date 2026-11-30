import json
from collections.abc import Callable
from functools import partial

from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.core.exceptions import ValidationError
from django.http import (
    HttpRequest,
    HttpResponse,
    HttpResponseServerError,
    JsonResponse,
)
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from django.views.decorators.http import (
    require_GET,
    require_http_methods,
    require_POST,
)

from mmt.core.utils import filename_safe
from mmt.transcripts import mmt_schema
from mmt.transcripts.exporters import (
    excerpt,
    export_to_csv,
    export_to_entities,
    export_to_mmt,
    export_to_ohd,
    export_to_pdf,
    export_to_srt,
    export_to_tei,
    export_to_vtt,
    export_to_whisperx,
)
from mmt.transcripts.forms import OhdExportForm, TranscriptLabelForm
from mmt.transcripts.mmt_schema import validate_mmt_content
from mmt.transcripts.models import Transcript
from mmt.transcripts.statistics import derive_statistics
from mmt.transcripts.tasks import enrich_transcript


@require_GET
@permission_required('transcripts.view_transcript')
def detail(request, pk):
    user = request.user
    # The content is loaded here, unlike in the other transcript views: the
    # statistics are derived from it.
    transcript = get_object_or_404(Transcript, pk=pk, uploaded_file__project__user=user)
    uploaded_file = transcript.uploaded_file
    project = uploaded_file.project

    context = dict(
        transcript=transcript,
        uploaded_file=uploaded_file,
        project=project,
        statistics=derive_statistics(transcript.content),
    )
    return render(request, 'transcripts/detail.html', context)


@require_GET
@permission_required('transcripts.change_transcript')
def edit(request, pk):
    user = request.user
    # The editor fetches the content through the detail_json view.
    transcript = get_object_or_404(
        Transcript.objects.defer('content'), pk=pk, uploaded_file__project__user=user
    )
    uploaded_file = transcript.uploaded_file
    project = uploaded_file.project

    context = dict(transcript=transcript, uploaded_file=uploaded_file, project=project)
    return render(request, 'transcripts/edit.html', context)


@require_GET
@permission_required('transcripts.view_transcript', raise_exception=True)
def detail_json(request, pk):
    user = request.user
    transcript = get_object_or_404(Transcript, pk=pk, uploaded_file__project__user=user)

    return JsonResponse(transcript.content)


@require_http_methods(['PATCH'])
@permission_required('transcripts.change_transcript', raise_exception=True)
def update_json(request: HttpRequest, pk: int) -> HttpResponse:
    """Write the fields named in the request body, and only those.

    The editor saves the label and the content in one request, but either one
    may be sent on its own. A field the body does not name is not written, so
    a write made by another request in the meantime is kept.
    """
    user = request.user
    # The old content is overwritten without being read. Assigning content
    # below makes the field loaded again, so save() still writes it.
    transcript = get_object_or_404(
        Transcript.objects.defer('content'), pk=pk, uploaded_file__project__user=user
    )

    try:
        payload = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({'message': 'The body is not valid JSON.'}, status=400)

    if not isinstance(payload, dict):
        return JsonResponse({'message': 'No fields to update.'}, status=400)

    written = []

    # Both fields are validated before either is written, so a body with a
    # valid label and an invalid content leaves the transcript untouched.
    if 'label' in payload:
        form = TranscriptLabelForm({'label': payload['label']}, instance=transcript)
        if not form.is_valid():
            return JsonResponse(
                {
                    'message': 'The transcript is not valid.',
                    'errors': form.errors.get_json_data(),
                },
                status=400,
            )
        written.append('label')

    if 'content' in payload:
        content = payload['content']
        if not content:
            return JsonResponse({'message': 'content is required.'}, status=400)

        try:
            validated = validate_mmt_content(content)
        except ValidationError as error:
            return JsonResponse(
                {'message': 'The transcript is not valid.', 'errors': error.messages},
                status=400,
            )

        # The validated model is stored rather than the posted dict, so a field
        # the client left out is written with its schema default. Every stored
        # transcript then has the same set of keys, whichever path produced it.
        transcript.content = validated.model_dump()
        written.append('content')

    if not written:
        return JsonResponse({'message': 'No fields to update.'}, status=400)

    # The cleaned label is on the instance already: the form was built with the
    # transcript as its instance, and validating it writes the value there.
    transcript.save(update_fields=[*written, 'updated_at'])

    return JsonResponse({'message': 'Transcript updated successfully.'}, status=200)


@require_POST
@permission_required('transcripts.change_transcript')
def enrich(request, pk):
    user = request.user
    # The Celery task loads the content itself.
    transcript = get_object_or_404(
        Transcript.objects.defer('content'), pk=pk, uploaded_file__project__user=user
    )
    enrich_transcript.delay(transcript.pk)
    messages.add_message(request, messages.INFO, _('Enrichment started.'))
    return redirect('uploaded_files:detail', pk=transcript.uploaded_file_id)


@require_POST
@permission_required('transcripts.delete_transcript')
def delete(request, pk):
    user = request.user
    transcript = get_object_or_404(
        Transcript.objects.defer('content'), pk=pk, uploaded_file__project__user=user
    )
    uploaded_file = transcript.uploaded_file

    try:
        transcript.delete()
        messages.add_message(
            request, messages.SUCCESS, _('Transcript deleted successfully.')
        )
        return redirect('uploaded_files:detail', pk=uploaded_file.id)
    except Exception:
        return HttpResponseServerError(_('Could not delete transcript.'))


@require_GET
@permission_required('transcripts.view_transcript')
def export_page(request: HttpRequest, pk: int, template: str) -> HttpResponse:
    """A page of the export flow. The route passes the template."""
    transcript = get_object_or_404(
        Transcript.objects.defer('content')
        .with_statistics()
        .select_related('uploaded_file__project'),
        pk=pk,
        uploaded_file__project__user=request.user,
    )
    context = {
        'transcript': transcript,
        'uploaded_file': transcript.uploaded_file,
        'project': transcript.uploaded_file.project,
    }
    return render(request, template, context)


def _export(
    request: HttpRequest,
    pk: int,
    export: Callable[[mmt_schema.Transcript], bytes],
    extension: str,
    content_type: str,
    *,
    filename_suffix: str = '',
) -> HttpResponse:
    """Shared body of the export views. A helper, never routed to directly."""
    user = request.user
    transcript = get_object_or_404(Transcript, pk=pk, uploaded_file__project__user=user)

    # validate_mmt_content builds the Pydantic model.
    content = validate_mmt_content(transcript.content)

    response = HttpResponse(export(content), content_type=content_type)
    response['Content-Disposition'] = (
        f'attachment; filename="{_export_filename(transcript, extension, filename_suffix)}"'
    )
    return response


def _export_filename(transcript: Transcript, extension: str, suffix: str = '') -> str:
    try:
        stem = filename_safe(transcript.label)
    except ValueError:
        # A label of only punctuation leaves nothing to name the file after.
        stem = f'transcript_{transcript.pk}'

    return f'{stem}{suffix}.{extension}'


@require_GET
@permission_required('transcripts.view_transcript')
def export_mmt(request: HttpRequest, pk: int) -> HttpResponse:
    return _export(request, pk, export_to_mmt, 'json', 'application/json')


@require_GET
@permission_required('transcripts.view_transcript')
def export_whisperx(request: HttpRequest, pk: int) -> HttpResponse:
    return _export(request, pk, export_to_whisperx, 'json', 'application/json')


@require_GET
@permission_required('transcripts.view_transcript')
def export_vtt(request: HttpRequest, pk: int) -> HttpResponse:
    return _export(request, pk, export_to_vtt, 'vtt', 'text/vtt; charset=utf-8')


@require_GET
@permission_required('transcripts.view_transcript')
def export_srt(request: HttpRequest, pk: int) -> HttpResponse:
    return _export(
        request, pk, export_to_srt, 'srt', 'application/x-subrip; charset=utf-8'
    )


@require_GET
@permission_required('transcripts.view_transcript')
def export_csv(request: HttpRequest, pk: int) -> HttpResponse:
    return _export(request, pk, export_to_csv, 'csv', 'text/csv; charset=utf-8')


OHD_PAGE_TEMPLATE = 'transcripts/export/oral_history_digital.html'
SAMPLE_SEGMENT_COUNT = 3


@require_GET
@permission_required('transcripts.view_transcript')
def export_ohd_page(request: HttpRequest, pk: int) -> HttpResponse:
    """The export page for Oral-History.Digital, with a sample of the file."""
    transcript = get_object_or_404(
        Transcript.objects.with_statistics().select_related('uploaded_file__project'),
        pk=pk,
        uploaded_file__project__user=request.user,
    )
    form = _ohd_export_form(request)
    context = {
        'transcript': transcript,
        'uploaded_file': transcript.uploaded_file,
        'project': transcript.uploaded_file.project,
        'form': form,
        'sample': _ohd_sample(transcript, form),
    }
    return render(request, OHD_PAGE_TEMPLATE, context)


@require_GET
@permission_required('transcripts.view_transcript')
def export_ohd_sample(request: HttpRequest, pk: int) -> HttpResponse:
    """The sample of the export page alone, for the options in the query."""
    transcript = get_object_or_404(
        Transcript, pk=pk, uploaded_file__project__user=request.user
    )
    sample = _ohd_sample(transcript, _ohd_export_form(request))
    return render(request, f'{OHD_PAGE_TEMPLATE}#sample', {'sample': sample})


def _ohd_export_form(request: HttpRequest) -> OhdExportForm:
    form = OhdExportForm(request.GET)
    # The form has only optional boolean fields, so it is always valid.
    form.full_clean()
    return form


def _ohd_sample(transcript: Transcript, form: OhdExportForm) -> str:
    content = excerpt(validate_mmt_content(transcript.content), SAMPLE_SEGMENT_COUNT)
    return export_to_ohd(content, **form.cleaned_data).decode('utf-8')


@require_GET
@permission_required('transcripts.view_transcript')
def export_ohd(request: HttpRequest, pk: int) -> HttpResponse:
    pause_markers = _ohd_export_form(request).cleaned_data['pause_markers']
    # The file names of the original tool, which writes both variants.
    suffix = '_speaker' if pause_markers else '_speaker_nopause'
    # Tab-separated, but named .csv as in the original tool.
    return _export(
        request,
        pk,
        partial(export_to_ohd, pause_markers=pause_markers),
        'csv',
        'text/tab-separated-values; charset=utf-8',
        filename_suffix=suffix,
    )


@require_GET
@permission_required('transcripts.view_transcript')
def export_tei(request: HttpRequest, pk: int) -> HttpResponse:
    # The steps of _export, written out: the TEI header needs values from the
    # uploaded file, which _export does not pass to an exporter.
    user = request.user
    transcript = get_object_or_404(
        Transcript.objects.select_related('uploaded_file'),
        pk=pk,
        uploaded_file__project__user=user,
    )
    uploaded_file = transcript.uploaded_file

    content = validate_mmt_content(transcript.content)

    data = export_to_tei(
        content,
        title=transcript.label,
        media_filename=uploaded_file.filename,
        media_type=uploaded_file.media_type,
        duration=uploaded_file.duration,
        export_date=timezone.localdate(),
    )
    response = HttpResponse(data, content_type='application/tei+xml; charset=utf-8')
    response['Content-Disposition'] = (
        f'attachment; filename="{_export_filename(transcript, "xml")}"'
    )
    return response


@require_GET
@permission_required('transcripts.view_transcript')
def export_pdf(request: HttpRequest, pk: int) -> HttpResponse:
    # The steps of _export, written out: the title block needs values from the
    # uploaded file and the project, which _export does not pass to an exporter.
    user = request.user
    transcript = get_object_or_404(
        Transcript.objects.select_related('uploaded_file__project'),
        pk=pk,
        uploaded_file__project__user=user,
    )
    uploaded_file = transcript.uploaded_file

    content = validate_mmt_content(transcript.content)

    data = export_to_pdf(
        content,
        label=transcript.label,
        project_title=uploaded_file.project.title,
        filename=uploaded_file.filename,
        created_at=transcript.created_at,
    )
    response = HttpResponse(data, content_type='application/pdf')
    response['Content-Disposition'] = (
        f'attachment; filename="{_export_filename(transcript, "pdf")}"'
    )
    return response


@require_GET
@permission_required('transcripts.view_transcript')
def export_entities(request: HttpRequest, pk: int) -> HttpResponse:
    # The steps of _export, written out: the duration comes from the uploaded
    # file, which _export does not pass to an exporter.
    user = request.user
    transcript = get_object_or_404(
        Transcript.objects.select_related('uploaded_file'),
        pk=pk,
        uploaded_file__project__user=user,
    )

    content = validate_mmt_content(transcript.content)

    data = export_to_entities(content, duration=transcript.uploaded_file.duration)
    response = HttpResponse(data, content_type='application/json')
    # The suffix keeps the file apart from the other JSON downloads.
    response['Content-Disposition'] = (
        f'attachment; filename="{_export_filename(transcript, "entities.json")}"'
    )
    return response
