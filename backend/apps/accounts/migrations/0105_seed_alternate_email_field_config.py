"""
Adds the built-in "Alternative Email" field to each company's onboarding
wizard (Personal step, optional, last in the step), the same way 0077 seeded
the other built-in fields. HR can hide it or reorder it from Settings >
Onboarding Fields like any other built-in field.

Additive: existing rows and existing profiles are untouched (the column
added in 0104 defaults to ''). get_or_create, so re-running is harmless and a
company that somehow already has the key keeps its own settings.
"""
from django.db import migrations
from django.db.models import Max


def seed_alternate_email(apps, schema_editor):
    OnboardingFieldConfig = apps.get_model('accounts', 'OnboardingFieldConfig')
    last = OnboardingFieldConfig.objects.filter(step=0).aggregate(m=Max('order'))['m']
    OnboardingFieldConfig.objects.get_or_create(
        field_key='alternate_email',
        defaults={
            'label': 'Alternative Email',
            'field_type': 'text',
            'step': 0,
            'order': (last if last is not None else -1) + 1,
            'visible': True,
            'required': False,
            'is_custom': False,
            'is_locked': False,
        },
    )


def remove_alternate_email(apps, schema_editor):
    OnboardingFieldConfig = apps.get_model('accounts', 'OnboardingFieldConfig')
    OnboardingFieldConfig.objects.filter(field_key='alternate_email', is_custom=False).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0104_employeeprofile_alternate_email'),
    ]

    operations = [
        migrations.RunPython(seed_alternate_email, remove_alternate_email),
    ]
