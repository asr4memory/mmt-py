from django.db import migrations


def _rename_format(apps, old, new):
    """Set the format of every transcript whose format is old to new."""
    Transcript = apps.get_model('transcripts', 'Transcript')
    for transcript in Transcript.objects.only('content').iterator():
        content = transcript.content
        if isinstance(content, dict) and content.get('format') == old:
            content['format'] = new
            transcript.save(update_fields=['content'])


def rename_to_staf(apps, schema_editor):
    _rename_format(apps, 'mmt-transcript', 'staf')


def rename_to_mmt_transcript(apps, schema_editor):
    _rename_format(apps, 'staf', 'mmt-transcript')


class Migration(migrations.Migration):
    dependencies = [
        ('transcripts', '0010_transcriptionjob_model'),
    ]

    operations = [
        migrations.RunPython(rename_to_staf, rename_to_mmt_transcript),
    ]
