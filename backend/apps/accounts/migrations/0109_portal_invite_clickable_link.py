"""
portal_invite: show the Portal URL as a clickable link instead of plain text.

Only the untouched default cell is changed; a company that customised that part of the
template keeps its text and is reported in the migration output. Nothing else is modified.
"""
from django.db import migrations

PLAIN_CELL = '<td style="padding:6px 12px;">{portal_url}</td>'
LINK_CELL = (
    '<td style="padding:6px 12px;"><a href="{portal_url}" '
    'style="color:#2563eb;text-decoration:underline;">{portal_url}</a></td>'
)


def _report(schema_editor, message):
    schema = getattr(schema_editor.connection, 'schema_name', '')
    print(f'  [{schema}] portal_invite: {message}')


def make_link(apps, schema_editor):
    EmailTemplate = apps.get_model('accounts', 'EmailTemplate')
    tpl = EmailTemplate.objects.filter(name='portal_invite').first()
    if tpl is None:
        _report(schema_editor, 'template not found, nothing changed')
    elif LINK_CELL in tpl.body:
        _report(schema_editor, 'already a link')
    elif tpl.body.count(PLAIN_CELL) == 1:
        tpl.body = tpl.body.replace(PLAIN_CELL, LINK_CELL)
        tpl.save(update_fields=['body'])
        _report(schema_editor, 'Portal URL is now a clickable link')
    else:
        _report(schema_editor, 'customised, left unchanged (review the Portal URL line manually)')


def undo_link(apps, schema_editor):
    EmailTemplate = apps.get_model('accounts', 'EmailTemplate')
    tpl = EmailTemplate.objects.filter(name='portal_invite').first()
    if tpl is not None and tpl.body.count(LINK_CELL) == 1:
        tpl.body = tpl.body.replace(LINK_CELL, PLAIN_CELL)
        tpl.save(update_fields=['body'])


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0108_seed_employees_view_all_permission'),
    ]

    operations = [
        migrations.RunPython(make_link, undo_link),
    ]
