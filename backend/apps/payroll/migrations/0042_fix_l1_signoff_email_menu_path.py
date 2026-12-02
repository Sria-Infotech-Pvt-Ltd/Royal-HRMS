"""The manager's attendance sign-off email (seeded in 0009) sent people to "Payroll -> Approval". Managers usually cannot open
Payroll at all, and the sign-off lives on Approvals > Attendance Approval, so they found nothing to approve. Only a body that
still holds the seeded wording is changed: a template an admin has rewritten in Settings is left alone."""
from django.db import migrations

TEMPLATE = 'payroll_l1_approval_required'
OLD_PATH = '<strong>Payroll &rarr; Approval</strong>'
NEW_PATH = '<strong>Approvals &rarr; Attendance Approval</strong>'


def _swap(apps, old: str, new: str) -> None:
    EmailTemplate = apps.get_model('accounts', 'EmailTemplate')
    for template in EmailTemplate.objects.filter(name=TEMPLATE, body__contains=old):
        template.body = template.body.replace(old, new)
        template.save(update_fields=['body'])


def forwards(apps, schema_editor):
    _swap(apps, OLD_PATH, NEW_PATH)


def backwards(apps, schema_editor):
    _swap(apps, NEW_PATH, OLD_PATH)


class Migration(migrations.Migration):

    dependencies = [
        ('payroll', '0041_configurable_working_days_and_esi_threshold'),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
