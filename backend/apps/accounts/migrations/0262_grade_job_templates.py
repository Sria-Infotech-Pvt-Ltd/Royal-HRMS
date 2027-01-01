"""
The job templates of the grade structure A1-A3, B1-B2, C1-C2 and D1: one per grade.

The earlier templates (Accountant, SAP Architect, ...) are switched off, not deleted: positions that use one keep it until
somebody chooses a new one, and no position, grade or designation is changed here.
Reverse is a no-op: which templates were active before is not recorded.
"""
from django.db import migrations

GRADES = ('A1', 'A2', 'A3', 'B1', 'B2', 'C1', 'C2', 'D1')


def add_grade_templates(apps, schema_editor):
    JobTemplate = apps.get_model('accounts', 'JobTemplate')
    JobTemplate.objects.exclude(band__in=GRADES).update(is_active=False)
    for grade in GRADES:
        if not JobTemplate.objects.filter(band=grade, is_active=True).exists():
            JobTemplate.objects.update_or_create(name=f'Job Template {grade}', defaults={'band': grade, 'is_active': True})


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0261_personal_email_of_hired_employees'),
    ]

    operations = [
        migrations.RunPython(add_grade_templates, migrations.RunPython.noop),
    ]
