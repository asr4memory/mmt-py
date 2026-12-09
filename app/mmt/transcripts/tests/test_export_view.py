"""Tests for the export views, described in
specs/2026-07-30-transcript-export.md under "Tests".

The stored content and all six formats are covered here.
"""

import datetime
import io
import json
import zipfile
from http import HTTPStatus
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission

from mmt.export.document import Layout
from mmt.export.tei import TeiLayout
from mmt.projects.use_cases import create_project
from mmt.transcripts.models import Transcript
from mmt.uploaded_files.models import UploadedFile

User = get_user_model()


@pytest.fixture
def alice(db):
    user = User.objects.create_user(
        username='alice',
        password='password',
        email='alice@example.com',
        terms_accepted_version=1,
    )
    user.user_permissions.add(Permission.objects.get(codename='view_transcript'))
    return user


@pytest.fixture
def bob(db):
    user = User.objects.create_user(
        username='bob',
        password='password',
        email='bob@example.com',
        terms_accepted_version=1,
    )
    user.user_permissions.add(Permission.objects.get(codename='view_transcript'))
    return user


@pytest.fixture
def make_transcript(db):
    def factory(user, content, label='Test transcript'):
        project = create_project(title='Test project', user=user)
        uploaded_file = UploadedFile.objects.create(
            project=project,
            filename='test_file.mp4',
            original_filename='test_file.mp4',
            has_file=True,
            size=20000,
            media_type='video/mp4',
        )
        return Transcript.objects.create(
            label=label, content=content, uploaded_file=uploaded_file
        )

    return factory


@pytest.fixture
def transcript(make_transcript, alice, export_content):
    return make_transcript(alice, export_content)


def test_whisperx_export_is_a_json_download(client, alice, transcript):
    client.force_login(alice)

    response = client.get(f'/transcripts/{transcript.pk}/export/whisperx/')

    assert response.status_code == HTTPStatus.OK
    assert response['Content-Type'] == 'application/json'
    assert (
        response['Content-Disposition'] == 'attachment; filename="test_transcript.json"'
    )
    document = json.loads(response.content)
    assert document['language'] == 'de'
    assert len(document['segments']) == 3


def test_mmt_export_is_a_json_download_of_the_stored_content(client, alice, transcript):
    client.force_login(alice)

    response = client.get(f'/transcripts/{transcript.pk}/export/mmt/')

    assert response.status_code == HTTPStatus.OK
    assert response['Content-Type'] == 'application/json'
    assert (
        response['Content-Disposition'] == 'attachment; filename="test_transcript.json"'
    )
    document = json.loads(response.content)
    assert document['format'] == 'mmt-transcript'
    assert document['redactions'] == transcript.content['redactions']


def test_vtt_export_is_a_subtitle_download(client, alice, transcript):
    client.force_login(alice)

    response = client.get(f'/transcripts/{transcript.pk}/export/vtt/')

    assert response.status_code == HTTPStatus.OK
    assert response['Content-Type'] == 'text/vtt; charset=utf-8'
    assert (
        response['Content-Disposition'] == 'attachment; filename="test_transcript.vtt"'
    )
    assert response.content.decode('utf-8').startswith('WEBVTT\n')


def test_word_vtt_export_is_a_subtitle_download_with_its_own_suffix(
    client, alice, transcript
):
    client.force_login(alice)

    response = client.get(f'/transcripts/{transcript.pk}/export/vtt-words/')

    assert response.status_code == HTTPStatus.OK
    assert response['Content-Type'] == 'text/vtt; charset=utf-8'
    assert (
        response['Content-Disposition']
        == 'attachment; filename="test_transcript.words.vtt"'
    )
    assert response.content.decode('utf-8').startswith('WEBVTT\n')


def test_srt_export_is_a_subtitle_download(client, alice, transcript):
    client.force_login(alice)

    response = client.get(f'/transcripts/{transcript.pk}/export/srt/')

    assert response.status_code == HTTPStatus.OK
    assert response['Content-Type'] == 'application/x-subrip; charset=utf-8'
    assert (
        response['Content-Disposition'] == 'attachment; filename="test_transcript.srt"'
    )
    assert response.content.decode('utf-8').startswith('1\n')


def test_csv_export_is_a_table_download(client, alice, transcript):
    client.force_login(alice)

    response = client.get(f'/transcripts/{transcript.pk}/export/csv/')

    assert response.status_code == HTTPStatus.OK
    assert response['Content-Type'] == 'text/csv; charset=utf-8'
    assert (
        response['Content-Disposition'] == 'attachment; filename="test_transcript.csv"'
    )
    assert response.content.startswith(b'index,start,end,speaker,text\r\n')


@pytest.fixture
def transcript_with_a_pause(make_transcript, alice, export_content):
    """The export transcript with a pause of 2.1 s before segment sg3."""
    segment = export_content['segments'][2]
    segment['start'], segment['end'] = 10.0, 11.0
    segment['words'][0]['start'], segment['words'][0]['end'] = 10.0, 10.5
    segment['words'][1]['start'], segment['words'][1]['end'] = 10.6, 11.0
    return make_transcript(alice, export_content)


@pytest.mark.parametrize(
    ('query', 'second_row_end'),
    [
        ('?pause_markers=on', b'[redacted] <p2>\r\n'),
        ('', b'[redacted]\r\n'),
    ],
)
def test_ohd_export_is_a_table_download_with_optional_pause_markers(
    client, alice, transcript_with_a_pause, query, second_row_end
):
    client.force_login(alice)

    response = client.get(
        f'/transcripts/{transcript_with_a_pause.pk}/export/ohd/{query}'
    )

    assert response.status_code == HTTPStatus.OK
    assert response['Content-Type'] == 'text/tab-separated-values; charset=utf-8'
    assert (
        response['Content-Disposition'] == 'attachment; filename="test_transcript.csv"'
    )
    second_row = response.content.split(b'\r\n')[2] + b'\r\n'
    assert second_row.endswith(second_row_end)


def test_ods_export_is_a_spreadsheet_download(client, alice, transcript):
    client.force_login(alice)

    response = client.get(f'/transcripts/{transcript.pk}/export/ods/')

    assert response.status_code == HTTPStatus.OK
    assert response['Content-Type'] == 'application/vnd.oasis.opendocument.spreadsheet'
    assert (
        response['Content-Disposition'] == 'attachment; filename="test_transcript.ods"'
    )
    assert response.content.startswith(b'PK')


def test_ohd_ods_export_is_a_spreadsheet_download(
    client, alice, transcript_with_a_pause
):
    client.force_login(alice)

    response = client.get(
        f'/transcripts/{transcript_with_a_pause.pk}/export/ohd/ods/?pause_markers=on'
    )

    assert response.status_code == HTTPStatus.OK
    assert response['Content-Type'] == 'application/vnd.oasis.opendocument.spreadsheet'
    assert (
        response['Content-Disposition'] == 'attachment; filename="test_transcript.ods"'
    )
    assert b'&lt;p2&gt;' in zipfile.ZipFile(io.BytesIO(response.content)).read(
        'content.xml'
    )


def test_odt_export_is_a_text_document_download(client, alice, transcript):
    client.force_login(alice)

    response = client.get(f'/transcripts/{transcript.pk}/export/odt/?layout=text')

    assert response.status_code == HTTPStatus.OK
    assert response['Content-Type'] == 'application/vnd.oasis.opendocument.text'
    assert (
        response['Content-Disposition'] == 'attachment; filename="test_transcript.odt"'
    )
    assert response.content.startswith(b'PK')


def test_rtf_export_is_a_rich_text_download(client, alice, transcript):
    client.force_login(alice)

    response = client.get(f'/transcripts/{transcript.pk}/export/rtf/')

    assert response.status_code == HTTPStatus.OK
    assert response['Content-Type'] == 'application/rtf'
    assert (
        response['Content-Disposition'] == 'attachment; filename="test_transcript.rtf"'
    )
    assert response.content.startswith(b'{\\rtf1')


def test_txt_export_defaults_to_the_segment_layout(client, alice, transcript):
    client.force_login(alice)

    response = client.get(f'/transcripts/{transcript.pk}/export/txt/')

    assert response.status_code == HTTPStatus.OK
    assert response['Content-Type'] == 'text/plain; charset=utf-8'
    assert (
        response['Content-Disposition'] == 'attachment; filename="test_transcript.txt"'
    )
    assert b'[00:00:00.000 --> 00:00:04.200]' in response.content


def test_txt_export_follows_the_layout(client, alice, transcript):
    client.force_login(alice)

    response = client.get(f'/transcripts/{transcript.pk}/export/txt/?layout=turns')

    assert b'Alice: [00:00:00]\n' in response.content


def test_txt_export_rejects_an_unknown_layout(client, alice, transcript):
    client.force_login(alice)

    response = client.get(f'/transcripts/{transcript.pk}/export/txt/?layout=poem')

    assert response.status_code == HTTPStatus.BAD_REQUEST


def test_maxqda_export_defaults_to_segments_with_speakers(client, alice, transcript):
    client.force_login(alice)

    response = client.get(f'/transcripts/{transcript.pk}/export/maxqda/txt/')

    assert response.status_code == HTTPStatus.OK
    assert response['Content-Type'] == 'text/plain; charset=utf-8'
    assert (
        response['Content-Disposition'] == 'attachment; filename="test_transcript.txt"'
    )
    assert response.content.startswith(b'0:00:00.0\tAlice:\t')


def test_maxqda_export_follows_the_layout(client, alice, transcript):
    client.force_login(alice)

    response = client.get(
        f'/transcripts/{transcript.pk}/export/maxqda/txt/?layout=segments-without-speakers'
    )

    assert response.content.startswith(b'0:00:00.0\tHi,')


def test_maxqda_export_rejects_an_unknown_layout(client, alice, transcript):
    client.force_login(alice)

    response = client.get(f'/transcripts/{transcript.pk}/export/maxqda/txt/?layout=x')

    assert response.status_code == HTTPStatus.BAD_REQUEST


@pytest.mark.parametrize(
    ('query', 'layout'), [('', TeiLayout.SEGMENTS), ('?layout=words', TeiLayout.WORDS)]
)
def test_tei_export_passes_the_layout(client, alice, transcript, query, layout):
    client.force_login(alice)

    with patch('mmt.transcripts.views.export_to_tei', return_value=b'<TEI/>') as export:
        client.get(f'/transcripts/{transcript.pk}/export/tei/{query}')

    assert export.call_args.kwargs['layout'] == layout


def test_tei_export_rejects_an_unknown_layout(client, alice, transcript):
    client.force_login(alice)

    response = client.get(f'/transcripts/{transcript.pk}/export/tei/?layout=x')

    assert response.status_code == HTTPStatus.BAD_REQUEST


def test_tei_export_is_an_xml_download_describing_the_uploaded_file(
    client, alice, transcript
):
    uploaded_file = transcript.uploaded_file
    uploaded_file.duration = 600
    uploaded_file.save()
    client.force_login(alice)

    response = client.get(f'/transcripts/{transcript.pk}/export/tei/')

    assert response.status_code == HTTPStatus.OK
    assert response['Content-Type'] == 'application/tei+xml; charset=utf-8'
    assert (
        response['Content-Disposition'] == 'attachment; filename="test_transcript.xml"'
    )
    content = response.content.decode('utf-8')
    assert '<title>Test transcript</title>' in content
    assert 'dur="PT600S"' in content
    assert 'url="test_file.mp4" mimeType="video/mp4"' in content


def test_tei_export_of_another_users_transcript_is_not_found(client, bob, transcript):
    client.force_login(bob)

    response = client.get(f'/transcripts/{transcript.pk}/export/tei/')

    assert response.status_code == HTTPStatus.NOT_FOUND


def test_entities_export_is_a_json_download_with_the_media_duration(
    client, alice, transcript
):
    uploaded_file = transcript.uploaded_file
    uploaded_file.duration = 600
    uploaded_file.save()
    client.force_login(alice)

    response = client.get(f'/transcripts/{transcript.pk}/export/entities/')

    assert response.status_code == HTTPStatus.OK
    assert response['Content-Type'] == 'application/json'
    assert response['Content-Disposition'] == (
        'attachment; filename="test_transcript.entities.json"'
    )
    assert json.loads(response.content) == {'duration': 600, 'entities': []}


def test_entities_export_of_another_users_transcript_is_not_found(
    client, bob, transcript
):
    client.force_login(bob)

    response = client.get(f'/transcripts/{transcript.pk}/export/entities/')

    assert response.status_code == HTTPStatus.NOT_FOUND


def test_pdf_export_is_a_pdf_download(client, alice, transcript):
    client.force_login(alice)

    response = client.get(f'/transcripts/{transcript.pk}/export/pdf/')

    assert response.status_code == HTTPStatus.OK
    assert response['Content-Type'] == 'application/pdf'
    assert (
        response['Content-Disposition'] == 'attachment; filename="test_transcript.pdf"'
    )
    assert response.content.startswith(b'%PDF-')


@pytest.mark.parametrize(
    ('query', 'layout'),
    [('', Layout.TURNS), ('?layout=segments', Layout.SEGMENTS)],
)
def test_pdf_export_passes_the_layout(client, alice, transcript, query, layout):
    client.force_login(alice)

    with patch('mmt.transcripts.views.export_to_pdf', return_value=b'%PDF-') as export:
        client.get(f'/transcripts/{transcript.pk}/export/pdf/{query}')

    assert export.call_args.kwargs['layout'] == layout


@pytest.mark.parametrize(
    ('language', 'language_row'), [('de', [('Language', 'de')]), (None, [])]
)
def test_pdf_export_passes_the_translated_metadata(
    client, alice, make_transcript, export_content, language, language_row
):
    export_content['language'] = language
    transcript = make_transcript(alice, export_content)
    Transcript.objects.filter(pk=transcript.pk).update(
        created_at=datetime.datetime(2026, 10, 18, 9, 30, tzinfo=datetime.UTC)
    )
    client.force_login(alice)

    with patch('mmt.transcripts.views.export_to_pdf', return_value=b'%PDF-') as export:
        client.get(f'/transcripts/{transcript.pk}/export/pdf/')

    assert export.call_args.kwargs['title'] == 'Test transcript'
    assert export.call_args.kwargs['metadata'] == [
        ('Project', 'Test project'),
        ('Filename', 'test_file.mp4'),
        # SHORT_DATE_FORMAT of the default language, English.
        ('Created at', '10/18/2026'),
        *language_row,
    ]
    assert export.call_args.kwargs['metadata_language'] == 'en'


def test_pdf_export_rejects_the_text_only_layout(client, alice, transcript):
    client.force_login(alice)

    response = client.get(f'/transcripts/{transcript.pk}/export/pdf/?layout=text')

    assert response.status_code == HTTPStatus.BAD_REQUEST


def test_pdf_export_of_another_users_transcript_is_not_found(client, bob, transcript):
    client.force_login(bob)

    response = client.get(f'/transcripts/{transcript.pk}/export/pdf/')

    assert response.status_code == HTTPStatus.NOT_FOUND


def test_export_of_another_users_transcript_is_not_found(client, bob, transcript):
    client.force_login(bob)

    response = client.get(f'/transcripts/{transcript.pk}/export/whisperx/')

    assert response.status_code == HTTPStatus.NOT_FOUND


def test_export_without_the_view_permission_redirects_to_the_login_page(
    client, db, transcript
):
    carol = User.objects.create_user(
        username='carol',
        password='password',
        email='carol@example.com',
        terms_accepted_version=1,
    )
    client.force_login(carol)

    response = client.get(f'/transcripts/{transcript.pk}/export/whisperx/')

    assert response.status_code == HTTPStatus.FOUND
    assert response['Location'] == (
        f'/accounts/login/?next=/transcripts/{transcript.pk}/export/whisperx/'
    )


def test_a_label_without_usable_characters_falls_back_to_the_id(
    client, alice, make_transcript, export_content
):
    transcript = make_transcript(alice, export_content, label='...')
    client.force_login(alice)

    response = client.get(f'/transcripts/{transcript.pk}/export/whisperx/')

    assert response.status_code == HTTPStatus.OK
    assert response['Content-Disposition'] == (
        f'attachment; filename="transcript_{transcript.pk}.json"'
    )


def test_the_export_page_links_to_every_use_case(client, alice, transcript):
    client.force_login(alice)

    response = client.get(f'/transcripts/{transcript.pk}/export/')

    assert response.status_code == HTTPStatus.OK
    html = response.content.decode()
    for use_case in (
        'word-processor',
        'reading',
        'spreadsheet',
        'subtitles',
        'maxqda',
        'oral-history-digital',
        'digital-edition',
        'data',
        'backup',
    ):
        response = client.get(f'/transcripts/{transcript.pk}/export/{use_case}/')
        assert response.status_code == HTTPStatus.OK
        assert f'/transcripts/{transcript.pk}/export/{use_case}/' in html


def test_a_use_case_page_links_to_its_formats(client, alice, transcript):
    client.force_login(alice)

    response = client.get(f'/transcripts/{transcript.pk}/export/subtitles/')

    assert response.status_code == HTTPStatus.OK
    html = response.content.decode()
    assert f'/transcripts/{transcript.pk}/export/vtt/' in html
    assert f'/transcripts/{transcript.pk}/export/srt/' in html
    assert f'/transcripts/{transcript.pk}/export/pdf/' not in html


def test_the_export_page_of_another_users_transcript_is_not_found(
    client, bob, transcript
):
    client.force_login(bob)

    response = client.get(f'/transcripts/{transcript.pk}/export/subtitles/')

    assert response.status_code == HTTPStatus.NOT_FOUND
