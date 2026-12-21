"""The administrator "Reset Password" action was removed (14 Dec 2026): Change Password sets the new password directly and
e-mails `password_changed_by_admin` (0234). Its template `password_reset_by_admin` is no longer sent, so it leaves
Settings > Email Templates. Email Logs keep the e-mails already sent (they hold the template name as text, not a link)."""
from django.db import migrations

TEMPLATE_NAME = 'password_reset_by_admin'

# The body as 0213 left it, for the reverse migration.
LINK_BODY = """<p>Dear {employee_name},</p>

<p>Your password has been reset by an administrator. Click the link below to set a new password:</p>

<p style="text-align:center;margin:28px 0;">
  <a href="{reset_link}" style="background:#4f46e5;color:#fff;padding:12px 28px;
  border-radius:6px;text-decoration:none;font-weight:bold;display:inline-block;">
  Set Your New Password</a>
</p>

<p>This link is valid for <strong>24 hours</strong> and can only be used once. Your previous password no
longer works.</p>

<p style="color:#888;font-size:13px;">If you did not expect this change, please contact HR immediately.</p>

<p>Regards,<br/><strong>HR Team — {company_name}</strong></p>"""


def remove_template(apps, schema_editor):
    apps.get_model('accounts', 'EmailTemplate').objects.filter(name=TEMPLATE_NAME).delete()


def restore_template(apps, schema_editor):
    apps.get_model('accounts', 'EmailTemplate').objects.get_or_create(
        name=TEMPLATE_NAME,
        defaults={
            'display_name': 'Password Reset by Admin',
            'description': 'Sent to an employee when HR/Admin resets their password.',
            'template_type': 'accounts',
            'subject': 'Your {company_name} Password Has Been Reset',
            'body': LINK_BODY,
            'is_active': True,
            'is_builtin': False,
            'available_variables': ['employee_name', 'reset_link', 'company_name'],
        },
    )


class Migration(migrations.Migration):

    dependencies = [
        ('accounts', '0234_seed_password_changed_by_admin_template'),
    ]

    operations = [
        migrations.RunPython(remove_template, restore_template),
    ]
