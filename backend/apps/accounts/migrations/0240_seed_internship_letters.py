from django.db import migrations


def seed(apps, schema_editor):
    from apps.accounts.letter_seed_data import STARTERS

    Design = apps.get_model('accounts', 'LetterPageDesign')
    Template = apps.get_model('accounts', 'LetterTemplate')
    Version = apps.get_model('accounts', 'LetterTemplateVersion')
    design = Design.objects.filter(is_default=True).first()
    for code, name, kind, data in STARTERS:
        if not code.startswith('internship-'):
            continue
        template, created = Template.objects.get_or_create(
            code=code, defaults={'name': name, 'letter_type': kind, 'data': data, 'page_design': design})
        if created:
            Version.objects.create(template=template, number=1, data=data, note='Starter wording')


class Migration(migrations.Migration):
    dependencies = [('accounts', '0239_seed_letters')]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
