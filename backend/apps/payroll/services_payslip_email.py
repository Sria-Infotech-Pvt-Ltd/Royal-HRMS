"""Whether each dispatched payslip's email went out, and which ones to send again.

Dispatch marks every payslip sent at once and emails them afterwards on a background thread (notifications.py), so a
payslip's own status says nothing about its email: when the mail server refused the sign-in, the Payslips step still
showed "Dispatched" for email that never left. Every send is recorded in the system email log (EmailLog, written by
send_template_email). A log row is a payslip's email when it has the payslip template, the employee's address and the
cycle's period text (every payslip email carries it), and was written after the payslip was dispatched. A resend asked
for on the Payslips step is recorded in the audit log with the payslips it covers, so those show as being sent until
their new attempt is logged.

Payslip emails can be switched off (settings.PAYSLIP_EMAIL_ENABLED; off for now, a temporary business decision). Dispatch
then emails nobody and stamps each payslip's email_skipped_at, which shows as "skipped": never as sent, never as failed, and
never offered for a resend, so switching emails back on does not mail those payslips later.
"""
from collections import defaultdict
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from apps.accounts.models import AuditLog, EmailLog
from apps.payroll.notifications import _period

PAYSLIP_EMAIL_TEMPLATE = 'payslip_dispatched'
RESEND_ACTION = 'payslip_emails_resent'
EMAILS_SWITCHED_OFF = 'Payslip emails are temporarily switched off, so no payslip email can be sent now.'

# With no attempt logged since dispatch (or since a resend was asked for), a payslip counts as still being emailed for
# this long: a branch's emails go out one after another, each with its PDF rendered first (about 2 seconds each).
SENDING_GRACE = timedelta(minutes=30)

EMAIL_SENT = 'sent'
EMAIL_FAILED = 'failed'
EMAIL_SENDING = 'sending'
EMAIL_NOT_SENT = 'not_sent'
EMAIL_NO_ADDRESS = 'no_email'
EMAIL_SKIPPED = 'skipped'
EMAIL_STATUSES = (EMAIL_SENT, EMAIL_FAILED, EMAIL_SENDING, EMAIL_NOT_SENT, EMAIL_NO_ADDRESS, EMAIL_SKIPPED)
# Sent again by "Resend emails": refused by the mail server, or never tried (the background thread stopped, for example
# when the server restarted part-way). Never a skipped one.
RESEND_STATUSES = (EMAIL_FAILED, EMAIL_NOT_SENT)

NOT_DISPATCHED = {'email_status': None, 'email_error': '', 'email_attempted_at': None}


def payslip_emails_enabled() -> bool:
    """The server-side switch for payslip emails: settings.PAYSLIP_EMAIL_ENABLED, off unless explicitly turned on."""
    return bool(getattr(settings, 'PAYSLIP_EMAIL_ENABLED', False))


def cycle_email_report(cycle, now=None):
    """(payslip id -> its email fields, for each dispatched payslip of the cycle; the cycle's count per status, with the
    reason of the latest refusal as 'latest_error'). The counts cover the whole cycle, not one page of payslips."""
    payslips = list(cycle.payslips.filter(sent_at__isnull=False).select_related('employee', 'cycle'))
    statuses = payslip_email_statuses(payslips, now)
    summary = dict.fromkeys(EMAIL_STATUSES, 0)
    latest_failure = None
    for item in statuses.values():
        summary[item['email_status']] += 1
        if item['email_status'] == EMAIL_FAILED and (
            latest_failure is None or item['email_attempted_at'] > latest_failure['email_attempted_at']
        ):
            latest_failure = item
    summary['latest_error'] = latest_failure['email_error'] if latest_failure else ''
    return statuses, summary


def payslips_to_email_again(cycle, now=None) -> list:
    """Ids of the cycle's dispatched payslips whose email did not go out."""
    statuses, _ = cycle_email_report(cycle, now)
    return [payslip_id for payslip_id, item in statuses.items() if item['email_status'] in RESEND_STATUSES]


def is_already_emailed(payslip) -> bool:
    """True once the payslip's email went out, so a resend running beside the first send never mails anyone twice."""
    return payslip_email_statuses([payslip])[payslip.pk]['email_status'] == EMAIL_SENT


def record_resend(cycle, payslip_ids, user, ip_address) -> None:
    """The audit entry for HR's "Resend emails". It also shows those payslips as being sent until a new attempt lands."""
    AuditLog.objects.create(
        user=user, action=RESEND_ACTION, module='payroll', object_id=str(cycle.pk),
        branch=cycle.branch.branch_name if cycle.branch else '',
        changes={'payslip_count': len(payslip_ids), 'payslip_ids': [str(payslip_id) for payslip_id in payslip_ids]},
        ip_address=ip_address,
    )


def payslip_email_statuses(payslips, now=None) -> dict:
    """Payslip id -> {'email_status', 'email_error', 'email_attempted_at'}, two queries for the lot. A payslip not
    dispatched yet has no email status. `payslips` need `employee` and `cycle` loaded."""
    now = now or timezone.now()
    dispatched = [payslip for payslip in payslips if payslip.sent_at]
    attempts = _attempts_by_recipient([
        payslip for payslip in dispatched if payslip.employee.email and not payslip.email_skipped_at
    ])
    resent_at = _resend_requests({payslip.cycle_id for payslip in dispatched}, now - SENDING_GRACE)
    return {
        payslip.pk: (
            _email_status(payslip, attempts, resent_at.get(str(payslip.pk)), now)
            if payslip.sent_at else dict(NOT_DISPATCHED)
        )
        for payslip in payslips
    }


def _attempts_by_recipient(payslips) -> dict:
    """Recipient address -> the payslip-email log rows sent to it since the earliest of these dispatches, oldest first."""
    if not payslips:
        return {}
    rows = EmailLog.objects.filter(
        module='payroll',   # module + created_at is indexed
        template_name=PAYSLIP_EMAIL_TEMPLATE,
        recipient_email__in={payslip.employee.email for payslip in payslips},
        created_at__gte=min(payslip.sent_at for payslip in payslips),
    ).order_by('created_at').values('recipient_email', 'status', 'error_message', 'created_at', 'context')
    attempts = defaultdict(list)
    for row in rows:
        attempts[row['recipient_email']].append(row)
    return attempts


def _resend_requests(cycle_ids, since) -> dict:
    """Payslip id (text) -> when a resend covering it was last asked for, if that was after `since`."""
    asked = {}
    entries = AuditLog.objects.filter(
        action=RESEND_ACTION, object_id__in=[str(cycle_id) for cycle_id in cycle_ids], created_at__gte=since,
    ).values_list('created_at', 'changes')
    for created_at, changes in entries:
        for payslip_id in (changes or {}).get('payslip_ids', ()):
            asked[payslip_id] = max(created_at, asked.get(payslip_id, created_at))
    return asked


def _email_status(payslip, attempts, resent_at, now) -> dict:
    if payslip.email_skipped_at:
        # Dispatched while payslip emails were switched off: nothing was sent or tried, and nothing will be.
        return _fields(EMAIL_SKIPPED)
    email = payslip.employee.email
    if not email:
        return _fields(EMAIL_NO_ADDRESS)
    period = _period(payslip.cycle)
    mine = [
        row for row in attempts.get(email, ())
        if row['created_at'] >= payslip.sent_at and (row['context'] or {}).get('period') == period
    ]
    latest = mine[-1] if mine else None
    asked_at = max(payslip.sent_at, resent_at) if resent_at else payslip.sent_at
    # Asked for (dispatch or a resend) and not tried since: still going out, until the grace runs out.
    if (latest is None or latest['created_at'] < asked_at) and now - asked_at < SENDING_GRACE:
        return _fields(EMAIL_SENDING)
    if latest is None:
        return _fields(EMAIL_NOT_SENT)
    if latest['status'] == EmailLog.STATUS_SENT:
        return _fields(EMAIL_SENT, attempted_at=latest['created_at'])
    return _fields(EMAIL_FAILED, latest['error_message'], latest['created_at'])


def _fields(status, error='', attempted_at=None) -> dict:
    return {'email_status': status, 'email_error': error, 'email_attempted_at': attempted_at}
