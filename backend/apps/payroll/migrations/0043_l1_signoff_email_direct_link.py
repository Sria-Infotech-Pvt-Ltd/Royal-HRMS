"""Give the manager's attendance sign-off email a direct link to Approvals > Attendance Approval ({signoff_link}, built by
apps.payroll.signoff.signoff_link_html; empty when the company portal URL is not set). Only a body that still holds the wording
0042 left is changed: a template an admin has rewritten in Settings is left alone (the extra variable is then simply unused)."""
from django.db import migrations

TEMPLATE = 'payroll_l1_approval_required'
ANCHOR = 'under <strong>Approvals &rarr; Attendance Approval</strong>.</p>'
LINK = '{signoff_link}'


def forwards(apps, schema_editor):
    EmailTemplate = apps.get_model('accounts', 'EmailTemplate')
    for template in EmailTemplate.objects.filter(name=TEMPLATE):
        changed = []
        if ANCHOR in template.body and LINK not in template.body:
            template.body = template.body.replace(ANCHOR, ANCHOR + LINK)
            changed.append('body')
        variables = list(template.available_variables or [])
        if 'signoff_link' not in variables:
            template.available_variables = variables + ['signoff_link']
            changed.append('available_variables')
        if changed:
            template.save(update_fields=changed)


def backwards(apps, schema_editor):
    EmailTemplate = apps.get_model('accounts', 'EmailTemplate')
    for template in EmailTemplate.objects.filter(name=TEMPLATE):
        template.body = template.body.replace(ANCHOR + LINK, ANCHOR)
        template.available_variables = [v for v in (template.available_variables or []) if v != 'signoff_link']
        template.save(update_fields=['body', 'available_variables'])


class Migration(migrations.Migration):

    dependencies = [
        ('payroll', '0042_fix_l1_signoff_email_menu_path'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
