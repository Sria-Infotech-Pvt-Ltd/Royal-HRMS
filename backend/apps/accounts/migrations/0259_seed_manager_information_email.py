"""The e-mail that keeps an employee's reporting manager and dotted-line manager informed (apps/notifications/manager_notices.py). Until
it exists they get the notice inside the app only."""
from django.db import migrations

NAME = 'manager_information'
TEMPLATE = {
    'display_name': 'Manager Information — Employee Update',
    'description': 'Sent to the reporting manager and the dotted-line manager when something about their employee was decided. No action is needed.',
    'template_type': 'hrms',
    'subject': '{subject_line}',
    'body': (
        '<p>Dear {manager_name},</p>'
        '<p>{message}</p>'
        '<p>This is for your information. No action is needed from you.</p>'
        '<p>Warm regards,<br/><strong>HR Team — {company_name}</strong></p>'
    ),
    'is_active': True,
    'is_builtin': True,
    'available_variables': ['manager_name', 'employee_name', 'subject_line', 'message', 'company_name'],
}


def add_template(apps, schema_editor):
    apps.get_model('accounts', 'EmailTemplate').objects.get_or_create(name=NAME, defaults=TEMPLATE)


def remove_template(apps, schema_editor):
    apps.get_model('accounts', 'EmailTemplate').objects.filter(name=NAME, is_builtin=True).delete()


class Migration(migrations.Migration):
    dependencies = [('accounts', '0258_encrypt_numbers_in_drafts')]
    operations = [migrations.RunPython(add_template, remove_template)]
