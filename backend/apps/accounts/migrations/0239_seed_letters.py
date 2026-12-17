from django.db import migrations


def seed(apps, schema_editor):
    from apps.accounts.letter_seed_data import DEFAULT_FOOTER, STARTERS

    Design = apps.get_model('accounts', 'LetterPageDesign')
    Template = apps.get_model('accounts', 'LetterTemplate')
    Version = apps.get_model('accounts', 'LetterTemplateVersion')
    design, _ = Design.objects.get_or_create(name='Company default', defaults={'footer_columns': DEFAULT_FOOTER, 'is_default': True})
    for code, name, kind, data in STARTERS:
        template, created = Template.objects.get_or_create(
            code=code, defaults={'name': name, 'letter_type': kind, 'data': data, 'page_design': design})
        if created:
            Version.objects.create(template=template, number=1, data=data, note='Starter wording')


class Migration(migrations.Migration):
    dependencies = [('accounts', '0238_letter_designs')]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
