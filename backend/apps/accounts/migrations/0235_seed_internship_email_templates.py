"""
Seed the four letters of an internship, all editable under Settings > Email Templates:

  - internship_offer_letter        sent when HR sets the intern's internship period
  - internship_completion_letter   sent when the internship ends, whether the intern is kept or not
  - internship_employment_offer    sent when the intern is converted to an employee (the offer letter)
  - internship_termination_letter  sent, together with the completion letter, when the intern is not continuing

Idempotent (get_or_create): a template an administrator has already edited is left exactly as it is. The reverse step removes only these.
"""
from django.db import migrations

VARIABLES = ['employee_name', 'company_name', 'designation', 'internship_start', 'internship_end', 'period_months', 'effective_date']

TEMPLATES = [
    {
        'name': 'internship_offer_letter',
        'display_name': 'Internship offer letter',
        'description': 'Sent to an intern when their internship period is set.',
        'subject': 'Your internship at {company_name}',
        'body': (
            '<p>Dear {employee_name},</p>'
            '<p>We are pleased to confirm your internship with <strong>{company_name}</strong> as {designation}. '
            'The internship runs for {period_months} month(s), from {internship_start} to {internship_end}.</p>'
            '<p>Please contact HR if you have any questions. We look forward to working with you.</p>'
            '<p>Regards,<br/><strong>{company_name}</strong></p>'
        ),
    },
    {
        'name': 'internship_completion_letter',
        'display_name': 'Internship completion letter',
        'description': 'Sent to an intern when their internship ends, whether or not they are offered a job.',
        'subject': 'Completion of your internship at {company_name}',
        'body': (
            '<p>Dear {employee_name},</p>'
            '<p>This letter confirms that your internship with <strong>{company_name}</strong> as {designation}, '
            'from {internship_start} to {internship_end}, concluded on {effective_date}.</p>'
            '<p>Thank you for your contribution, and we wish you every success ahead.</p>'
            '<p>Regards,<br/><strong>{company_name}</strong></p>'
        ),
    },
    {
        'name': 'internship_employment_offer',
        'display_name': 'Employment offer letter (after internship)',
        'description': 'Sent to an intern who is converted to an employee at the end of the internship.',
        'subject': 'Your offer of employment at {company_name}',
        'body': (
            '<p>Dear {employee_name},</p>'
            '<p>Following your internship with us, we are delighted to offer you a position with <strong>{company_name}</strong> '
            'as {designation}, effective {effective_date}.</p>'
            '<p>HR will share your employment terms and the next steps with you shortly. Congratulations and welcome to the team.</p>'
            '<p>Regards,<br/><strong>{company_name}</strong></p>'
        ),
    },
    {
        'name': 'internship_termination_letter',
        'display_name': 'Internship termination letter',
        'description': 'Sent, with the completion letter, to an intern who is not continuing after the internship.',
        'subject': 'End of your engagement with {company_name}',
        'body': (
            '<p>Dear {employee_name},</p>'
            '<p>We regret to inform you that your engagement with <strong>{company_name}</strong> as {designation} will not '
            'continue beyond your internship, and is terminated with effect from {effective_date}.</p>'
            '<p>Please return any company property and speak to HR about any pending matters. We thank you for your time with us.</p>'
            '<p>Regards,<br/><strong>{company_name}</strong></p>'
        ),
    },
]


def seed(apps, schema_editor):
    EmailTemplate = apps.get_model('accounts', 'EmailTemplate')
    for template in TEMPLATES:
        defaults = {k: v for k, v in template.items() if k != 'name'}
        defaults.update(template_type='hr', is_active=True, is_builtin=True, available_variables=VARIABLES)
        EmailTemplate.objects.get_or_create(name=template['name'], defaults=defaults)


def unseed(apps, schema_editor):
    apps.get_model('accounts', 'EmailTemplate').objects.filter(name__in=[t['name'] for t in TEMPLATES]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0234_internship_period'),
    ]

    operations = [
        migrations.RunPython(seed, unseed),
    ]
