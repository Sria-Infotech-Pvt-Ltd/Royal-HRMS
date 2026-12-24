from django.db import migrations, models


def seed(apps, schema_editor):
    from apps.accounts.letter_seed_data import CERTIFICATE_INTERNSHIP

    Design = apps.get_model('accounts', 'LetterPageDesign')
    Template = apps.get_model('accounts', 'LetterTemplate')
    Version = apps.get_model('accounts', 'LetterTemplateVersion')
    # No company values are seeded: the values row is each installation's own text (Settings > Certificates > design > footer columns).
    design, _ = Design.objects.get_or_create(
        name='Classic certificate', defaults={'layout': 'certificate', 'is_default': True, 'show_page_number': False, 'margin_side_mm': 34})
    template, created = Template.objects.get_or_create(
        code='internship-certificate',
        defaults={'name': 'Internship certificate', 'letter_type': 'certificate', 'data': CERTIFICATE_INTERNSHIP, 'page_design': design})
    if created:
        Version.objects.create(template=template, number=1, data=CERTIFICATE_INTERNSHIP, note='Starter wording')
    else:   # a fresh database got this template from the earlier letters seed, pinned to the ordinary letter design
        Template.objects.filter(pk=template.pk).update(letter_type='certificate', page_design=design)


class Migration(migrations.Migration):
    dependencies = [('accounts', '0246_smtp_name_unique_among_active')]
    operations = [
        migrations.AddField(model_name='letterpagedesign', name='layout', field=models.CharField(default='letter', max_length=12)),
        migrations.AddField(model_name='letterpagedesign', name='accent_color', field=models.CharField(default='#d81b60', max_length=7)),
        migrations.AddField(model_name='letterpagedesign', name='style', field=models.JSONField(blank=True, default=dict)),
        migrations.AlterField(model_name='lettertemplate', name='letter_type', field=models.CharField(
            choices=[('offer', 'Offer letter'), ('appointment', 'Appointment letter'), ('relieving', 'Relieving letter'), ('experience', 'Experience letter'),
                     ('internship', 'Internship letter'), ('certificate', 'Certificate'), ('custom', 'Other')], default='custom', max_length=20)),
        migrations.RunPython(seed, migrations.RunPython.noop),
    ]
