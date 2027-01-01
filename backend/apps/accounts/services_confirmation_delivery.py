"""
The letters of an applied confirmation, each in an e-mail of its own. The PDFs are drawn from the templates under Settings for each e-mail
and are not kept. This runs after the confirmation is saved and can fail on its own:
it is then tried again by the hourly job, and HR can press Resend. A letter that already went out is not sent again by such a retry.

A delivery is claimed (state "sending") before anything is sent, so two workers, or a worker and the Resend button, never send the same
mail at the same time. One that stopped half-way stays "sending": nobody can tell whether that mail went out, so only a person resends it.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from uuid import UUID

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from apps.accounts.letter_blocks import LetterError
from apps.accounts.models import EmployeeConfirmation, User
from apps.accounts.services_confirmation import audit, tell_creator
from apps.accounts.services_confirmation_letters import draw_for_email, mark_emailed, sending_notes
from apps.accounts.services_letter import company_values
from apps.accounts.utils import send_template_email

logger = logging.getLogger(__name__)

EMAIL_TEMPLATE = 'issued_letter'
MAX_AUTOMATIC_ATTEMPTS = 5
STUCK_AFTER = timedelta(minutes=10)      # a send takes seconds; after this it is considered interrupted
QUEUE_GRACE = timedelta(minutes=5)       # leaves the first try to the job that was queued when the confirmation was saved
NOTHING_TO_SEND = 'The offer letter is switched off. Switch it on under Settings > Letters (PDF), then resend.'
MAIL_PROBLEM = 'The e-mail could not be sent. Check Settings > Email Logs for the reason, then resend it.'


class DeliveryRefused(Exception):
    """The letters cannot be sent right now; the message is safe to show to HR."""


def is_interrupted(confirmation: EmployeeConfirmation, now: datetime | None = None) -> bool:
    started = confirmation.email_started_at
    return bool(confirmation.email_state == EmployeeConfirmation.EMAIL_SENDING and started and started < (now or timezone.now()) - STUCK_AFTER)


def _claim(confirmation_id: UUID | str, is_manual: bool) -> EmployeeConfirmation | None:
    """The confirmation, marked as being sent by this caller; None when an automatic try has nothing to do."""
    with transaction.atomic():
        confirmation = (EmployeeConfirmation.objects.select_for_update(of=('self',)).select_related('employee', 'created_by')
                        .filter(pk=confirmation_id, status=EmployeeConfirmation.STATUS_APPLIED).first())
        if confirmation is None:
            if is_manual:
                raise DeliveryRefused('There are no letters yet: this confirmation has not taken effect.')
            return None
        is_sending = confirmation.email_state == EmployeeConfirmation.EMAIL_SENDING
        if is_manual and is_sending and not is_interrupted(confirmation):
            raise DeliveryRefused('The e-mail is being sent at the moment. Wait a minute, then check again.')
        if not is_manual and (is_sending or confirmation.email_state == EmployeeConfirmation.EMAIL_SENT):
            return None
        confirmation.email_state, confirmation.email_started_at = EmployeeConfirmation.EMAIL_SENDING, timezone.now()
        confirmation.email_attempts, confirmation.email_error = confirmation.email_attempts + 1, ''
        confirmation.save(update_fields=['email_state', 'email_started_at', 'email_attempts', 'email_error', 'updated_at'])
        return confirmation


def _send(confirmation: EmployeeConfirmation, sent_by: User | None) -> str:
    """One e-mail per letter. '' when all of them went out; otherwise what went wrong, in words HR can act on. The CTC is only inside the
    PDF, never in the mail. After a stop half-way only the missing ones are sent; when all had gone out, Resend sends all of them again."""
    employee = confirmation.employee
    if not employee.email:
        return 'This employee has no registered e-mail address.'
    try:
        with transaction.atomic():
            notes = sending_notes(confirmation)
        if not notes:
            return NOTHING_TO_SEND
        company_name = company_values()['company_name']
        for note in [note for note in notes if note.emailed_to != employee.email] or notes:
            file_name, pdf = draw_for_email(note, confirmation)
            send_template_email(employee.email, EMAIL_TEMPLATE, {
                'employee_name': employee.full_name, 'letter_name': note.letter_name, 'company_name': company_name,
            }, extra_attachments=[(file_name, pdf, 'application/pdf')], module='accounts', triggered_by=sent_by)
            mark_emailed(note, employee.email)   # at once, so that a problem with the next one does not send this one twice
    except LetterError as exc:
        return str(exc)
    except Exception as exc:  # noqa: BLE001 - kept in the e-mail log and shown to HR; the text may hold addresses, so only its type is logged
        logger.error('The letters of confirmation %s could not be sent: %s', confirmation.pk, type(exc).__name__)
        return MAIL_PROBLEM
    return ''


def deliver(confirmation_id: UUID | str, *, sent_by: User | None = None, is_manual: bool = False, ip_address: str | None = None) -> EmployeeConfirmation | None:
    """Draw the PDFs and e-mail them. An automatic call does nothing when they were already sent; a manual one sends them again."""
    confirmation = _claim(confirmation_id, is_manual)
    if confirmation is None:
        return None
    problem = _send(confirmation, sent_by or confirmation.created_by)
    confirmation.email_error = problem[:300]
    confirmation.email_state = EmployeeConfirmation.EMAIL_FAILED if problem else EmployeeConfirmation.EMAIL_SENT
    if not problem:
        confirmation.emailed_to, confirmation.emailed_at = confirmation.employee.email, timezone.now()
    confirmation.save(update_fields=['email_error', 'email_state', 'emailed_to', 'emailed_at', 'updated_at'])
    audit(confirmation, 'confirmation_letters_failed' if problem else 'confirmation_letters_sent', sent_by, ip_address,
          attempt=confirmation.email_attempts, resent_by_hand=is_manual)
    if problem and confirmation.email_attempts == 1 and not is_manual:
        tell_creator(confirmation, 'Confirmation Letters Not Sent',
                     f'{confirmation.employee.full_name} is confirmed, but the letters could not be e-mailed. They are tried again automatically. {problem}')
    return confirmation


def _is_due(confirmation: EmployeeConfirmation, now: datetime) -> bool:
    """1, 2, 4 and 8 hours after the last try. The five minutes less keep an hourly job from missing its turn by a few seconds."""
    if confirmation.email_attempts == 0 or confirmation.email_started_at is None:
        return True
    return confirmation.email_started_at <= now - timedelta(hours=2 ** (confirmation.email_attempts - 1)) + timedelta(minutes=5)


def retry_undelivered(now: datetime | None = None) -> dict[str, int]:
    """Letters that were never tried (the job queue was down) or that failed and are due for another try."""
    now = now or timezone.now()
    counts = {'sent': 0, 'failed': 0}
    waiting = EmployeeConfirmation.objects.filter(
        status=EmployeeConfirmation.STATUS_APPLIED, email_state__in=(EmployeeConfirmation.EMAIL_WAITING, EmployeeConfirmation.EMAIL_FAILED),
        email_attempts__lt=MAX_AUTOMATIC_ATTEMPTS, applied_at__lte=now - QUEUE_GRACE, employee__login_disabled=False,
    ).order_by(F('applied_at').asc())
    for confirmation in list(waiting):
        if not _is_due(confirmation, now):
            continue
        result = deliver(confirmation.pk)
        if result is not None:
            counts['sent' if result.email_state == EmployeeConfirmation.EMAIL_SENT else 'failed'] += 1
    return counts
