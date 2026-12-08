"""
Seed the three email templates of the payslip dispatch and query flow (apps/payroll/notifications.py).

payslip_dispatched      — to each employee when HR dispatches payslips, with their payslip PDF attached.
payslip_query_raised    — to branch HR / branch admins and payroll admins when an employee raises a payslip query.
payslip_query_answered  — to the employee when their query is answered.

get_or_create: a template an admin has already edited in Settings is left as it is.
"""
from django.db import migrations

_SIGN_OFF = '<p>Warm regards,<br/><strong>HR Team &mdash; {company_name}</strong></p>'

_TEMPLATES = [
    {
        'name':          'payslip_dispatched',
        'display_name':  'Payslip Dispatched (Employee)',
        'description':   'Sent to each employee when HR dispatches payslips. Their payslip PDF is attached.',
        'template_type': 'hrms',
        'subject':       'Your payslip for {period}',
        'body': (
            '<p>Dear {employee_name},</p>'
            '<p>Your payslip for <strong>{period}</strong> is attached to this email. Pay date: <strong>{pay_date}</strong>.</p>'
            '<p>Please check it. If anything looks wrong, raise a query in the portal under '
            '<strong>My Workspace &rarr; Payslips</strong> before <strong>{query_deadline}</strong>. '
            'A payslip with no query by then counts as accepted.</p>'
            '{payslips_link}'
            '<p style="color:#767A94;font-size:12px;">This email and its attachment contain your personal salary information. '
            'Please do not forward them.</p>'
            + _SIGN_OFF
        ),
        'is_active':  True,
        'is_builtin': True,
        'available_variables': ['employee_name', 'period', 'pay_date', 'query_deadline', 'payslips_link', 'company_name'],
    },
    {
        'name':          'payslip_query_raised',
        'display_name':  'Payslip Query Raised (HR)',
        'description':   'Sent to branch HR / branch admins and payroll admins when an employee raises a payslip query.',
        'template_type': 'hrms',
        'subject':       'Payslip query from {employee} for {period}',
        'body': (
            '<p>Dear {recipient_name},</p>'
            '<p><strong>{employee}</strong> raised a query on their payslip for <strong>{period}</strong>.</p>'
            '<p>Please read and answer it in the portal under <strong>Approvals &rarr; Payslip Queries</strong>. '
            'The salary transfer for this payroll cannot be confirmed until the query is answered.</p>'
            '{queries_link}'
            + _SIGN_OFF
        ),
        'is_active':  True,
        'is_builtin': True,
        'available_variables': ['recipient_name', 'employee', 'period', 'queries_link', 'company_name'],
    },
    {
        'name':          'payslip_query_answered',
        'display_name':  'Payslip Query Answered (Employee)',
        'description':   'Sent to the employee when HR answers their payslip query.',
        'template_type': 'hrms',
        'subject':       'Your payslip query for {period} was answered',
        'body': (
            '<p>Dear {employee_name},</p>'
            '<p>HR has answered your query on your payslip for <strong>{period}</strong>. '
            'You can read the answer in the portal under <strong>My Workspace &rarr; Payslips</strong>.</p>'
            '{payslips_link}'
            + _SIGN_OFF
        ),
        'is_active':  True,
        'is_builtin': True,
        'available_variables': ['employee_name', 'period', 'payslips_link', 'company_name'],
    },
]


def seed_templates(apps, schema_editor):
    EmailTemplate = apps.get_model('accounts', 'EmailTemplate')
    for template in _TEMPLATES:
        EmailTemplate.objects.get_or_create(
            name=template['name'],
            defaults={key: value for key, value in template.items() if key != 'name'},
        )


def remove_templates(apps, schema_editor):
    EmailTemplate = apps.get_model('accounts', 'EmailTemplate')
    EmailTemplate.objects.filter(name__in=[template['name'] for template in _TEMPLATES]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('payroll', '0044_payroll_committee_l1_approval'),
    ]

    operations = [
        migrations.RunPython(seed_templates, remove_templates),
    ]
