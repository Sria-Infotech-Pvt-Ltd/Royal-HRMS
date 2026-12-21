"""The e-mail an employee gets when an administrator changes their password (Employees > Actions > Change Password).

It says that, and when; it never carries the password (0213 took the password out of the reset e-mail for that reason).
Editable afterwards in Settings > Email Templates."""
from django.db import migrations

TEMPLATE_NAME = 'password_changed_by_admin'

BODY = """<p>Dear {employee_name},</p>

<p>Your {company_name} account password was changed by an administrator on <strong>{changed_at}</strong>.</p>

<p>Sign in with the new password your administrator gives you. You have been signed out of every device, and your previous
password no longer works.</p>

<p style="color:#888;font-size:13px;">If you did not expect this change, please contact HR immediately.</p>

<p>Regards,<br/><strong>HR Team — {company_name}</strong></p>"""


def seed_template(apps, schema_editor):
    EmailTemplate = apps.get_model('accounts', 'EmailTemplate')
    EmailTemplate.objects.get_or_create(
        name=TEMPLATE_NAME,
        defaults={
            'display_name': 'Password Changed by Admin',
            'description': 'Sent to an employee when an administrator changes their password. Never includes the password.',
            'template_type': 'accounts',
            'subject': 'Your {company_name} password was changed by an administrator',
            'body': BODY,
            'is_active': True,
            'is_builtin': False,
            'available_variables': ['employee_name', 'changed_at', 'company_name'],
        },
    )


def remove_template(apps, schema_editor):
    apps.get_model('accounts', 'EmailTemplate').objects.filter(name=TEMPLATE_NAME).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0233_user_login_access'),
    ]

    operations = [
        migrations.RunPython(seed_template, remove_template),
    ]
