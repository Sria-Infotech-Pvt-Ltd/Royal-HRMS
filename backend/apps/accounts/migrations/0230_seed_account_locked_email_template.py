"""
Seed the email sent to a person when repeated failed sign-ins lock their account.

  - account_locked    "Your account was locked after failed sign-in attempts": tells the owner, so a lockout caused by someone else
                      guessing their password does not go unnoticed (the sign-in page itself no longer says an account is locked,
                      so as not to reveal which email addresses have accounts).

Idempotent (get_or_create): a template an administrator has already edited is left exactly as it is. The reverse step
removes only this template.
"""
from django.db import migrations

TEMPLATE = {
    'name': 'account_locked',
    'display_name': 'Account locked after failed sign-ins',
    'description': 'Sent to a person when too many wrong passwords lock their account for a while.',
    'template_type': 'accounts',
    'subject': 'Your {company_name} account was locked after failed sign-in attempts',
    'body': (
        '<p>Dear {employee_name},</p>'
        '<p>Your account was locked at {locked_at} after {attempts} wrong passwords in a row (last attempt from IP address {ip_address}). '
        'You can sign in again after {unlock_at}.</p>'
        '<p>If this was you, no action is needed. If it was not, someone may be trying to guess your password: once the lock ends, '
        'reset your password from the sign-in page ("Forgot password?") and tell your HR or IT team.</p>'
        '<p>Regards,<br/><strong>{company_name}</strong></p>'
    ),
    'is_active': True,
    'is_builtin': True,
    'available_variables': ['employee_name', 'locked_at', 'unlock_at', 'attempts', 'ip_address', 'company_name'],
}


def seed(apps, schema_editor):
    EmailTemplate = apps.get_model('accounts', 'EmailTemplate')
    EmailTemplate.objects.get_or_create(name=TEMPLATE['name'], defaults={k: v for k, v in TEMPLATE.items() if k != 'name'})


def unseed(apps, schema_editor):
    apps.get_model('accounts', 'EmailTemplate').objects.filter(name=TEMPLATE['name']).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0229_company_support_email'),
    ]

    operations = [
        migrations.RunPython(seed, unseed),
    ]
