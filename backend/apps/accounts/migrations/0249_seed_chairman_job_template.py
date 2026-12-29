"""
Adds "Chairman" to the starter JobTemplate rows seeded by 0101, so the head
seat of the company can pick its own title instead of "Managing Director".

The name match ignores case so an installation where an admin already added
it from Org Chart → "Manage job templates" keeps its own row untouched.
Reverse is a no-op: positions may already use the template, and deleting it
would silently clear them (Position.job_template is SET_NULL).
"""
from django.db import migrations

TEMPLATE_NAME = 'Chairman'
TEMPLATE_BAND = 'EXEC'


def seed_forward(apps, schema_editor):
    JobTemplate = apps.get_model('accounts', 'JobTemplate')
    if not JobTemplate.objects.filter(name__iexact=TEMPLATE_NAME).exists():
        JobTemplate.objects.get_or_create(name=TEMPLATE_NAME, defaults={'band': TEMPLATE_BAND})


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0248_certificate_background_image'),
    ]

    operations = [
        migrations.RunPython(seed_forward, migrations.RunPython.noop),
    ]
