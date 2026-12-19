from django.db import migrations

BODY = (
    '<p>Hi {employee_name},</p>'
    '<p>HR has opened phone registration for Smart Geo Attendance. Enter this one-time code in the app to register your phone:</p>'
    '<p style="font-size:26px;font-weight:700;letter-spacing:4px;font-family:monospace;margin:16px 0;">{enrollment_code}</p>'
    '<p>It works once and is valid until <strong>{expires_at}</strong>. It stops working after 5 wrong tries.</p>'
    '<p style="color:#888;font-size:13px;">Do not forward this email. If you did not expect it, tell HR straight away.</p>'
    '<p>Regards,<br/><strong>HR Team - {company_name}</strong></p>'
)


def seed(apps, schema_editor):
    EmailTemplate = apps.get_model('accounts', 'EmailTemplate')
    EmailTemplate.objects.get_or_create(name='smart_geo_enrollment_code', defaults={
        'display_name': 'Smart Geo phone registration code',
        'description': 'Sent to an employee when HR opens phone registration for Smart Geo Attendance and chooses to email the code.',
        'template_type': 'hr',
        'subject': 'Your phone registration code for {company_name}',
        'body': BODY,
        'is_active': True,
        'is_builtin': True,
        'available_variables': ['employee_name', 'enrollment_code', 'expires_at', 'company_name'],
    })


class Migration(migrations.Migration):
    dependencies = [('accounts', '0242_seed_issued_letter_email')]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
