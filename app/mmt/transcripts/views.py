import json
from collections.abc import Callable
from functools import partial

import pydantic
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import permission_required
from django.http import (
    HttpRequest,
    HttpResponse,
    HttpResponseBadRequest,
    HttpResponseServerError,
    JsonResponse,
)
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.translation import get_language, gettext
from django.utils.translation import gettext_lazy as _
from django.views.decorators.http import (
    require_GET,
    require_http_methods,
    require_POST,
)

from mmt.core.utils import filename_safe
from mmt.export import (
    export_to_csv,
    export_to_entities,
    export_to_mmt,
    export_to_ods,
    export_to_ohd,
    export_to_ohd_ods,
    export_to_pdf,
    export_to_srt,
    export_to_tei,
    export_to_vtt,
    export_to_vtt_words,
    export_to_whisperx,
)
from mmt.export.document import Document, build_document
from mmt.export.maxqda import export_to_maxqda
from mmt.export.opendocument import text_document
from mmt.export.rtf import export_to_rtf
from mmt.export.txt import export_to_txt
from mmt.transcript_format import schema
from mmt.transcript_format.schema import parse_mmt_content
from mmt.transcripts.forms import (
    LayoutForm,
    TranscriptLabelForm,
    maxqda_form,
    pdf_form,
    tei_form,
    word_processor_form,
)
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
            validated = parse_mmt_content(content)
        except pydantic.ValidationError as error:
            # One message per error, prefixed with the location in the document.
            messages = [
                f'{".".join(str(part) for part in item["loc"])}: {item["msg"]}'
                for item in error.errors()
            ]
            return JsonResponse(
                {'message': 'The transcript is not valid.', 'errors': messages},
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
def export_page(
    request: HttpRequest,
    pk: int,
    template: str,
    form: Callable[[], forms.Form] | None = None,
) -> HttpResponse:
    """A page of the export flow. The route passes the template and, for a page
    with options, the function that creates the unbound form."""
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
        'form': form() if form is not None else None,
    }
    return render(request, template, context)


def _export(
    request: HttpRequest,
    pk: int,
    export: Callable[[schema.Transcript], bytes],
    extension: str,
    content_type: str,
) -> HttpResponse:
    """Shared body of the export views. A helper, never routed to directly."""
    user = request.user
    transcript = get_object_or_404(Transcript, pk=pk, uploaded_file__project__user=user)

    content = parse_mmt_content(transcript.content)

    response = HttpResponse(export(content), content_type=content_type)
    response['Content-Disposition'] = (
        f'attachment; filename="{_export_filename(transcript, extension)}"'
    )
    return response


def _export_document(
    request: HttpRequest,
    pk: int,
    form_class: Callable[..., LayoutForm],
    write: Callable[[Document], bytes],
    extension: str,
    content_type: str,
) -> HttpResponse:
    """Shared body of the document export views. A helper, never routed to
    directly."""
    form = form_class(request.GET)
    if not form.is_valid():
        return HttpResponseBadRequest()

    transcript = get_object_or_404(
        Transcript, pk=pk, uploaded_file__project__user=request.user
    )
    document = build_document(
        parse_mmt_content(transcript.content),
        title=transcript.label,
        layout=form.selected_layout,
    )

    response = HttpResponse(write(document), content_type=content_type)
    response['Content-Disposition'] = (
        f'attachment; filename="{_export_filename(transcript, extension)}"'
    )
    return response


def _export_filename(transcript: Transcript, extension: str) -> str:
    try:
        stem = filename_safe(transcript.label)
    except ValueError:
        # A label of only punctuation leaves nothing to name the file after.
        stem = f'transcript_{transcript.pk}'

    return f'{stem}.{extension}'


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
def export_vtt_words(request: HttpRequest, pk: int) -> HttpResponse:
    # The suffix keeps the file apart from the VTT file with one cue per segment.
    return _export(
        request, pk, export_to_vtt_words, 'words.vtt', 'text/vtt; charset=utf-8'
    )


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


@require_GET
@permission_required('transcripts.view_transcript')
def export_ods(request: HttpRequest, pk: int) -> HttpResponse:
    return _export(
        request,
        pk,
        export_to_ods,
        'ods',
        'application/vnd.oasis.opendocument.spreadsheet',
    )


@require_GET
@permission_required('transcripts.view_transcript')
def export_ohd(request: HttpRequest, pk: int) -> HttpResponse:
    pause_markers = 'pause_markers' in request.GET
    # Tab-separated, but named .csv, because Oral-History.Digital imports this form.
    return _export(
        request,
        pk,
        partial(export_to_ohd, pause_markers=pause_markers),
        'csv',
        'text/tab-separated-values; charset=utf-8',
    )


@require_GET
@permission_required('transcripts.view_transcript')
def export_ohd_ods(request: HttpRequest, pk: int) -> HttpResponse:
    pause_markers = 'pause_markers' in request.GET
    return _export(
        request,
        pk,
        partial(export_to_ohd_ods, pause_markers=pause_markers),
        'ods',
        'application/vnd.oasis.opendocument.spreadsheet',
    )


@require_GET
@permission_required('transcripts.view_transcript')
def export_odt(request: HttpRequest, pk: int) -> HttpResponse:
    return _export_document(
        request,
        pk,
        word_processor_form,
        text_document,
        'odt',
        'application/vnd.oasis.opendocument.text',
    )


@require_GET
@permission_required('transcripts.view_transcript')
def export_rtf(request: HttpRequest, pk: int) -> HttpResponse:
    return _export_document(
        request,
        pk,
        word_processor_form,
        export_to_rtf,
        'rtf',
        'application/rtf',
    )


@require_GET
@permission_required('transcripts.view_transcript')
def export_txt(request: HttpRequest, pk: int) -> HttpResponse:
    return _export_document(
        request,
        pk,
        word_processor_form,
        export_to_txt,
        'txt',
        'text/plain; charset=utf-8',
    )


@require_GET
@permission_required('transcripts.view_transcript')
def export_maxqda(request: HttpRequest, pk: int) -> HttpResponse:
    form = maxqda_form(request.GET)
    if not form.is_valid():
        return HttpResponseBadRequest()

    return _export(
        request,
        pk,
        partial(export_to_maxqda, layout=form.selected_layout),
        'txt',
        'text/plain; charset=utf-8',
    )


@require_GET
@permission_required('transcripts.view_transcript')
def export_tei(request: HttpRequest, pk: int) -> HttpResponse:
    # The steps of _export, written out: the TEI header needs values from the
    # uploaded file, which _export does not pass to an exporter.
    form = tei_form(request.GET)
    if not form.is_valid():
        return HttpResponseBadRequest()

    user = request.user
    transcript = get_object_or_404(
        Transcript.objects.select_related('uploaded_file'),
        pk=pk,
        uploaded_file__project__user=user,
    )
    uploaded_file = transcript.uploaded_file

    content = parse_mmt_content(transcript.content)

    data = export_to_tei(
        content,
        title=transcript.label,
        media_filename=uploaded_file.filename,
        media_type=uploaded_file.media_type,
        duration=uploaded_file.duration,
        export_date=timezone.localdate(),
        layout=form.selected_layout,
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
    form = pdf_form(request.GET)
    if not form.is_valid():
        return HttpResponseBadRequest()

    user = request.user
    transcript = get_object_or_404(
        Transcript.objects.select_related('uploaded_file__project'),
        pk=pk,
        uploaded_file__project__user=user,
    )
    uploaded_file = transcript.uploaded_file

    content = parse_mmt_content(transcript.content)

    metadata = [
        (gettext('Project'), uploaded_file.project.title),
        (gettext('Filename'), uploaded_file.filename),
        (
            gettext('Created at'),
            date_format(timezone.localtime(transcript.created_at), 'SHORT_DATE_FORMAT'),
        ),
    ]
    if content.language is not None:
        metadata.append((gettext('Language'), content.language))

    data = export_to_pdf(
        content,
        title=transcript.label,
        metadata=metadata,
        metadata_language=get_language(),
        layout=form.selected_layout,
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

    content = parse_mmt_content(transcript.content)

    data = export_to_entities(content, duration=transcript.uploaded_file.duration)
    response = HttpResponse(data, content_type='application/json')
    # The suffix keeps the file apart from the other JSON downloads.
    response['Content-Disposition'] = (
        f'attachment; filename="{_export_filename(transcript, "entities.json")}"'
    )
    return response
