import copy
import logging

import pydantic
import requests
from celery import shared_task
from celery.result import AsyncResult
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from mmt.celery import app as celery_app
from mmt.transcript_format.normalize import (
    apply_mention_spans,
    normalize_content,
    speaker_turn_batches,
)
from mmt.transcript_format.schema import parse_mmt_content
from mmt.transcripts.models import (
    EntityExtractionJob,
    Transcript,
    TranscriptionJob,
)
from mmt.transcripts.validators import validate_whisper_input
from mmt.uploaded_files.tasks import ensure_transcript_editing_media

logger = logging.getLogger(__name__)

ASR = 'ASR'
NER = 'NER'

UNKNOWN_JOB_ERROR = 'The transcription service does not know this job.'
UNREACHABLE_SERVICE_ERROR = 'The transcription service could not be reached.'


@shared_task
def enrich_transcript(transcript_id: int) -> None:
    """Queue the extraction of the transcript's entities on the NER worker."""
    transcript = Transcript.objects.get(pk=transcript_id)
    job = EntityExtractionJob.objects.create(transcript=transcript)

    # The callback receives this copy, so it applies the spans to the words
    # the batches were built from, even if the transcript is edited meanwhile.
    content = copy.deepcopy(transcript.content)
    batches = speaker_turn_batches(content)

    # Sent by name: the app does not import the NER code.
    celery_app.send_task(
        'ner.extract',
        args=[[[word['word'] for word in batch] for batch in batches]],
        queue='ner',
        task_id=str(job.task_id),
        link=store_entities.s(job.pk, content).set(queue='celery'),
        link_error=mark_extraction_failed.si(job.pk).set(queue='celery'),
    )


@shared_task
def store_entities(results: list[list[dict]], job_id: int, content: dict) -> None:
    """Store the NER worker's spans as a new transcript."""
    try:
        merged = apply_mention_spans(content, results, speaker_turn_batches(content))
        merged = parse_mmt_content(merged).model_dump()
    except pydantic.ValidationError as exc:
        EntityExtractionJob.objects.filter(pk=job_id).update(
            status=EntityExtractionJob.FAILED, error=f'ValidationError: {exc}'
        )
        raise

    with transaction.atomic():
        job = (
            EntityExtractionJob.objects.select_for_update()
            .select_related('transcript')
            .get(pk=job_id)
        )
        # A second delivery of the same job.
        if job.result_transcript_id is not None:
            return
        job.result_transcript = Transcript.objects.create(
            uploaded_file=job.transcript.uploaded_file,
            label=f'{NER} ({timezone.localtime(job.created_at):%Y-%m-%d %H:%M})',
            content=merged,
        )
        job.status = EntityExtractionJob.SUCCEEDED
        job.save()


@shared_task
def mark_extraction_failed(job_id: int) -> None:
    """Mark the job failed after the NER task has failed its last attempt."""
    job = EntityExtractionJob.objects.get(pk=job_id)
    if job.status == EntityExtractionJob.SUCCEEDED:
        return
    exc = AsyncResult(str(job.task_id)).result
    job.status = EntityExtractionJob.FAILED
    job.error = f'{type(exc).__name__}: {exc}'
    job.save()


@shared_task
def task_submit_transcription_job(job_id: int) -> None:
    """Hand a pending job to the ASR service.

    A 400 means the service rejected the path; that is a permanent condition,
    so the job is marked failed with the service's response body. A request
    error, such as an unreachable service, marks the job failed as well: the
    sweep does not resubmit pending jobs, and a file that has a pending job
    cannot be submitted again, so a job left pending could never be retried by
    the user. Any other error status raises, so Celery records the failure.

    The error of an unreachable service is stored as one sentence rather than
    in the app's error format, because the format's exception text is the
    nested urllib3 message, which fills the job table and tells the user
    nothing they can act on. The exception is logged instead.
    """
    job = TranscriptionJob.objects.get(pk=job_id)

    body = {'path': job.media_path, 'diarize': job.diarize}
    if job.model:
        body['model'] = job.model
    if job.language:
        body['language'] = job.language

    try:
        response = requests.post(
            f'{settings.MMT_ASR_API_URL}/jobs',
            json=body,
            timeout=30,
        )
    except requests.ConnectionError:
        logger.warning(
            'Submitting transcription job %s failed: the ASR service at %s is '
            'unreachable',
            job.pk,
            settings.MMT_ASR_API_URL,
        )
        job.status = TranscriptionJob.FAILED
        job.error = UNREACHABLE_SERVICE_ERROR
        job.save()
        return
    except requests.RequestException as exc:
        job.status = TranscriptionJob.FAILED
        job.error = f'{type(exc).__name__}: {exc}'
        job.save()
        return

    if response.status_code == 400:
        job.status = TranscriptionJob.FAILED
        job.error = response.text
        job.save()
        return

    response.raise_for_status()

    job.asr_job_id = response.json()['id']
    job.status = TranscriptionJob.SUBMITTED
    job.save()


@shared_task
def task_sweep_transcription_jobs() -> None:
    """Poll every non-terminal job once.

    Scheduled by Celery beat. Each job is handled on its own, so one
    unreachable service or one malformed response does not stop the sweep for
    the remaining jobs. A job that cannot be polled keeps its status and is
    polled again by the next sweep.

    An unreachable service is an expected condition that repeats on every
    sweep for as long as it lasts, so it is logged as one warning line naming
    the service, without the request exception's nested text and without a
    traceback. Only an unexpected error is logged with its traceback.
    """
    jobs = TranscriptionJob.objects.filter(status__in=TranscriptionJob.IN_PROGRESS)

    for job in jobs:
        try:
            _poll_job(job)
        except requests.ConnectionError:
            logger.warning(
                'Polling transcription job %s failed: the ASR service at %s is '
                'unreachable',
                job.pk,
                settings.MMT_ASR_API_URL,
            )
        except requests.RequestException as exc:
            logger.warning('Polling transcription job %s failed: %s', job.pk, exc)
        except Exception:
            logger.exception('Polling transcription job %s failed', job.pk)


def _poll_job(job: TranscriptionJob) -> None:
    response = requests.get(
        f'{settings.MMT_ASR_API_URL}/jobs/{job.asr_job_id}',
        timeout=30,
    )

    # The service keeps its spool on a persistent volume, so a job it does not
    # know was removed or the volume was reset. The user re-runs it by
    # submitting a new transcription.
    if response.status_code == 404:
        job.status = TranscriptionJob.FAILED
        job.error = UNKNOWN_JOB_ERROR
        job.save()
        return

    response.raise_for_status()
    status = response.json()

    if status['status'] == 'queued':
        job.progress = status['progress']
        job.save()
        return

    job.started_at = _parse_time(status['started_at'])
    job.finished_at = _parse_time(status['finished_at'])

    if status['status'] == 'running':
        job.progress = status['progress']
        job.status = TranscriptionJob.RUNNING
    elif status['status'] == 'failed':
        job.error = status['error'] or ''
        job.status = TranscriptionJob.FAILED
    elif status['status'] == 'succeeded':
        result = requests.get(
            f'{settings.MMT_ASR_API_URL}/jobs/{job.asr_job_id}/result',
            timeout=300,
        )
        result.raise_for_status()
        _ingest_result(job, result.json())

    job.save()


def _ingest_result(job: TranscriptionJob, result: dict) -> None:
    """Store a finished transcription as a Transcript.

    Takes the same path as a manual whisperX upload: lenient input validation,
    then conversion to mmt content. The detected language is part of that
    content, so no language is set here. This is also where the uploaded file
    gets its first transcript on the ASR path, so the editing media is
    requested here, as the transcript upload view does. Sets the job's fields;
    the caller saves the job.
    """
    try:
        validate_whisper_input(result)
        content = normalize_content(result).model_dump()
    # validate_whisper_input raises Django's error, normalize_content
    # Pydantic's.
    except (ValidationError, pydantic.ValidationError) as exc:
        job.status = TranscriptionJob.FAILED
        job.error = f'{type(exc).__name__}: {exc}'
        return

    job.transcript = Transcript.objects.create(
        uploaded_file=job.uploaded_file,
        label=f'{ASR} ({timezone.localtime(job.created_at):%Y-%m-%d %H:%M})',
        content=content,
    )
    ensure_transcript_editing_media(job.uploaded_file)
    job.status = TranscriptionJob.SUCCEEDED
    job.progress = 1.0


def _parse_time(value: str | None):
    return parse_datetime(value) if value else None
