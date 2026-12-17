from django.db import migrations


def seed(apps, schema_editor):
    EmailTemplate = apps.get_model('accounts', 'EmailTemplate')
    EmailTemplate.objects.get_or_create(name='issued_letter', defaults={
        'display_name': 'Letter sent to an employee',
        'description': 'The email that carries a PDF letter HR issues from an employee\'s record.',
        'subject': '{letter_name} from {company_name}',
        'body': ('<p>Dear {employee_name},</p><p>Please find your <strong>{letter_name}</strong> attached to this email as a PDF.</p>'
                 '<p>Contact HR if you have any questions.</p><p>Regards,<br/><strong>{company_name}</strong></p>'),
        'template_type': 'hr', 'is_active': True, 'is_builtin': True,
        'available_variables': ['employee_name', 'letter_name', 'company_name'],
    })


class Migration(migrations.Migration):
    dependencies = [('accounts', '0241_issued_letters')]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
