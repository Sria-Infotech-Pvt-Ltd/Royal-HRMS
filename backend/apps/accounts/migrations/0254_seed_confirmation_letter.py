"""The offer letter sent when somebody is confirmed after probation. It is switched on, so confirming works from the first day; HR changes
the wording in Settings > Letters (PDF). Also marks the letters issued so far that show pay, so they open only for people who may see salaries."""
from django.db import migrations

CODE = 'confirmation-letter'


def seed_letter(apps, schema_editor):
    from apps.accounts.letter_seed_confirmation import CONFIRMATION, CONFIRMATION_NAME

    Template = apps.get_model('accounts', 'LetterTemplate')
    Version = apps.get_model('accounts', 'LetterTemplateVersion')
    template, created = Template.objects.get_or_create(
        code=CODE, defaults={'name': CONFIRMATION_NAME, 'letter_type': 'offer', 'data': CONFIRMATION, 'is_active': True})
    if created:
        Version.objects.create(template=template, number=1, data=CONFIRMATION, note='Starter wording')


def _shows_pay(data) -> bool:
    return any(block.get('type') == 'salary_table' for block in (data or {}).get('blocks', []))


def mark_letters_with_pay(apps, schema_editor):
    """A letter whose template is gone, or had a pay table in any version, is treated as showing pay: hiding one too many is the safe side."""
    Template = apps.get_model('accounts', 'LetterTemplate')
    Issued = apps.get_model('accounts', 'IssuedLetter')
    with_pay = [template.pk for template in Template.objects.prefetch_related('versions')
                if _shows_pay(template.data) or any(_shows_pay(version.data) for version in template.versions.all())]
    Issued.objects.filter(template_id__in=with_pay).update(has_salary=True)
    Issued.objects.filter(template__isnull=True).update(has_salary=True)


class Migration(migrations.Migration):
    dependencies = [('accounts', '0253_employee_confirmation')]
    operations = [
        migrations.RunPython(seed_letter, migrations.RunPython.noop),
        migrations.RunPython(mark_letters_with_pay, migrations.RunPython.noop),
    ]
