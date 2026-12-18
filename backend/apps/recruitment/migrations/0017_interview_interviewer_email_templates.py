"""
Email templates for interviewers and for cancelled interviews:

  * interview_scheduled_interviewer — interview details (and calendar invite) to the assigned
    interviewer when the interview is scheduled, updated, or assigned to them;
  * interview_cancelled_interviewer — to an interviewer whose upcoming interview was cancelled
    (Reject / Reopen) or assigned to someone else;
  * interview_cancelled_candidate — to a candidate whose upcoming interview was cancelled.

Templates only (get_or_create: an edited template is never replaced); no candidate data is read
or changed, so existing interviews send nothing because of this migration.
"""
from django.db import migrations

_ROW = ('  <tr>'
        '    <td style="padding:6px 12px;font-weight:600;color:#555;vertical-align:top;">{label}</td>'
        '    <td style="padding:6px 12px;">{value}</td>'
        '  </tr>')


def _table(*rows):
    return ('<table style="border-collapse:collapse;margin:16px 0;">'
            + ''.join(_ROW.format(label=label, value='{' + var + '}') for label, var in rows)
            + '</table>')


_INTERVIEW_ROWS = (
    ('Candidate', 'candidate_name'),
    ('Position', 'position_applied'),
    ('Date', 'interview_date_display'),
    ('Time', 'interview_time_display'),
    ('Mode', 'interview_mode_display'),
    ('Venue / Meeting Link', 'location_details'),
    ('Branch', 'branch_name'),
)

_INTERVIEWER_VARS = [
    'interviewer_name', 'interview_notice', 'candidate_name', 'position_applied', 'interview_date_display',
    'interview_time_display', 'interview_mode_display', 'location_details', 'meeting_link', 'branch_name',
    'company_name',
]

_TEMPLATES = [
    {
        'name':          'interview_scheduled_interviewer',
        'display_name':  'Interview Scheduled — Interviewer Notification',
        'description':   'Sent to the assigned interviewer when an interview is scheduled, its details '
                         'change, or it is assigned to them.',
        'template_type': 'recruitment',
        'subject':       'Interview: {candidate_name} — {position_applied} on {interview_date_display}',
        'body': (
            '<p>Dear {interviewer_name},</p>'
            '<p>{interview_notice}</p>'
            + _table(*_INTERVIEW_ROWS) +
            '<p>A calendar invite is attached to this email.</p>'
            '<p>Regards,<br/><strong>HR Team — {company_name}</strong></p>'
        ),
        'is_active':  True,
        'is_builtin': True,
        'available_variables': _INTERVIEWER_VARS,
    },
    {
        'name':          'interview_cancelled_interviewer',
        'display_name':  'Interview Cancelled — Interviewer Notification',
        'description':   'Sent to an interviewer when their upcoming interview is cancelled or assigned '
                         'to another interviewer.',
        'template_type': 'recruitment',
        'subject':       'Interview no longer required: {candidate_name} on {interview_date_display}',
        'body': (
            '<p>Dear {interviewer_name},</p>'
            '<p>{interview_notice}</p>'
            + _table(*_INTERVIEW_ROWS[:5]) +
            '<p>Please remove it from your calendar.</p>'
            '<p>Regards,<br/><strong>HR Team — {company_name}</strong></p>'
        ),
        'is_active':  True,
        'is_builtin': True,
        'available_variables': _INTERVIEWER_VARS,
    },
    {
        'name':          'interview_cancelled_candidate',
        'display_name':  'Interview Cancelled — Candidate Notification',
        'description':   'Sent to a candidate when their upcoming interview is cancelled.',
        'template_type': 'recruitment',
        'subject':       'Your interview has been cancelled — {company_name}',
        'body': (
            '<p>Dear {candidate_name},</p>'
            '<p>Your interview for the <strong>{position_applied}</strong> role at '
            '<strong>{company_name}</strong> has been cancelled.</p>'
            + _table(('Date', 'interview_date_display'), ('Time', 'interview_time_display')) +
            '<p>You do not need to attend. If you have any questions, please contact HR.</p>'
            '<p>Warm regards,<br/><strong>HR Team — {company_name}</strong></p>'
        ),
        'is_active':  True,
        'is_builtin': True,
        'available_variables': ['candidate_name', 'position_applied', 'interview_date_display',
                                'interview_time_display', 'company_name'],
    },
]


def seed_templates(apps, schema_editor):
    EmailTemplate = apps.get_model('accounts', 'EmailTemplate')
    for tpl in _TEMPLATES:
        EmailTemplate.objects.get_or_create(
            name=tpl['name'], defaults={k: v for k, v in tpl.items() if k != 'name'})


def remove_templates(apps, schema_editor):
    EmailTemplate = apps.get_model('accounts', 'EmailTemplate')
    EmailTemplate.objects.filter(name__in=[t['name'] for t in _TEMPLATES]).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('recruitment', '0016_public_applications'),
    ]

    operations = [
        migrations.RunPython(seed_templates, remove_templates),
    ]
