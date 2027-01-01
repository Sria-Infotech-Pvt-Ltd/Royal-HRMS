"""Internships: when one ends, which interns need HR's decision, and the letters sent when HR decides.

HR picks the internship length for each intern. Nothing here ever ends or converts an internship by itself: an intern whose end date has
passed is only flagged "overdue" so HR sees a warning. HR then either converts the intern to an employee (offer letter + completion
letter) or ends the internship (completion letter + termination letter).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date

from dateutil.relativedelta import relativedelta
from django.utils import timezone

from apps.accounts.models import Company, IssuedLetter, LetterTemplate, User
from apps.accounts.services_letter import letter_for_employee
from apps.accounts.services_letter_issue import needs_salary
from apps.accounts.utils import send_template_email
from core.date_utils import format_date_display

logger = logging.getLogger(__name__)

WARNING_DAYS = 15
MAX_PERIOD_MONTHS = 24

STATUS_ONGOING = 'ongoing'
STATUS_ENDING_SOON = 'ending_soon'
STATUS_OVERDUE = 'overdue'
STATUS_CONVERTED = User.INTERNSHIP_OUTCOME_CONVERTED
STATUS_ENDED = User.INTERNSHIP_OUTCOME_ENDED

LETTER_OFFER = 'internship_offer_letter'
LETTER_COMPLETION = 'internship_completion_letter'
LETTER_EMPLOYMENT_OFFER = 'internship_employment_offer'
LETTER_TERMINATION = 'internship_termination_letter'


# The PDFs attached to each internship email: letters (Settings > Letters (PDF)) and, with the completion email, the certificate
# (Settings > Certificates). One that is archived or missing is simply not attached.
CERTIFICATE_CODE = 'internship-certificate'
PDF_LETTER_CODES = {
    LETTER_OFFER: ('internship-offer-letter',),
    LETTER_COMPLETION: ('internship-completion-letter', CERTIFICATE_CODE),
    LETTER_EMPLOYMENT_OFFER: ('internship-employment-offer',),
    LETTER_TERMINATION: ('internship-termination-letter',),
}


class InternshipError(ValueError):
    """The request is not allowed for this person; the message is safe to show to HR."""


@dataclass(frozen=True)
class LetterResult:
    template: str
    is_sent: bool
    error: str = ''


def is_intern(user: User) -> bool:
    return user.employee_type == User.EMPLOYMENT_TYPE_INTERN


def internship_end_date(user: User) -> date | None:
    if not user.date_of_joining or not user.internship_period_months:
        return None
    return user.date_of_joining + relativedelta(months=user.internship_period_months)


def internship_status(user: User, today: date | None = None) -> str | None:
    """None when the person has no internship on record; otherwise ongoing, ending_soon, overdue, converted or ended."""
    if user.internship_outcome:
        return user.internship_outcome
    end_date = internship_end_date(user)
    if end_date is None:
        return None
    today = today or timezone.localdate()
    if today > end_date:
        return STATUS_OVERDUE
    if (end_date - today).days <= WARNING_DAYS:
        return STATUS_ENDING_SOON
    return STATUS_ONGOING


def internship_summary(user: User) -> dict | None:
    """The internship facts shown on the employee's profile; None for anyone without an internship period."""
    status = internship_status(user)
    if status is None:
        return None
    end_date = internship_end_date(user)
    today = timezone.localdate()
    return {
        'status': status,
        'period_months': user.internship_period_months,
        'start_date': user.date_of_joining.isoformat() if user.date_of_joining else None,
        'end_date': end_date.isoformat() if end_date else None,
        'days_left': (end_date - today).days if end_date and not user.internship_outcome else None,
        'outcome_date': user.internship_outcome_date.isoformat() if user.internship_outcome_date else None,
    }


def interns_needing_attention() -> list[User]:
    """Active interns with no decision yet whose internship is overdue or ends within WARNING_DAYS, soonest end first."""
    candidates = User.objects.filter(
        employee_type=User.EMPLOYMENT_TYPE_INTERN, is_active=True, login_disabled=False, internship_outcome='',
        internship_period_months__isnull=False, date_of_joining__isnull=False,
    )
    flagged = [user for user in candidates if internship_status(user) in (STATUS_ENDING_SOON, STATUS_OVERDUE)]
    return sorted(flagged, key=lambda user: internship_end_date(user))


def _context(user: User, effective_date: date) -> dict:
    company = Company.objects.first()
    end_date = internship_end_date(user)
    return {
        'employee_name': user.full_name,
        'company_name': company.company_name if company else '',
        'designation': user.designation or 'Intern',
        'internship_start': format_date_display(user.date_of_joining),
        'internship_end': format_date_display(end_date),
        'period_months': str(user.internship_period_months or ''),
        'effective_date': format_date_display(effective_date),
    }


def _pdf_attachments(user: User, email_template: str, effective_date: date) -> list[tuple[str, bytes, str]]:
    """The PDF that goes with this email: [] when HR has no active PDF letter for it; a drawing failure raises, so the mail is reported as
    not sent instead of going out without the letter HR expects."""
    codes = _active_codes(email_template)
    if not codes:
        return []
    extra = {
        'designation': user.designation or 'Intern', 'internship_start': format_date_display(user.date_of_joining, '%d %B %Y'),
        'internship_end': format_date_display(internship_end_date(user), '%d %B %Y'), 'period_months': str(user.internship_period_months or ''),
        'last_working_date': format_date_display(effective_date, '%d %B %Y'),
    }
    attachments = []
    for code in codes:
        file_name, pdf = letter_for_employee(code, user, extra=extra)
        attachments.append((file_name, pdf, 'application/pdf'))
    return attachments


def _active_codes(email_template: str) -> list[str]:
    """The PDF letter codes this email carries that HR has switched on, in the order their attachments are made."""
    wanted = PDF_LETTER_CODES.get(email_template, ())
    active = set(LetterTemplate.objects.filter(code__in=wanted, is_active=True).values_list('code', flat=True))
    return [code for code in wanted if code in active]


def _keep_copies(user: User, email_template: str, attachments: list[tuple[str, bytes, str]], acting_user) -> None:
    """Keep the PDF that was just emailed on the employee's record (the same 'Issued letters' list the Issue letter button uses). The mail has
    already gone out, so a failure here is logged and never reported as an unsent letter."""
    try:
        for code, (file_name, pdf, _mime) in zip(_active_codes(email_template), attachments):
            template = LetterTemplate.objects.get(code=code)
            IssuedLetter.objects.create(employee=user, template=template, letter_name=template.name, template_version=template.version,
                                        file_name=file_name, pdf=pdf, has_salary=needs_salary(template), emailed_to=user.email, issued_by=acting_user)
    except Exception:  # noqa: BLE001 - see the docstring
        logger.error('The PDF of %s was emailed to employee %s but could not be kept on their record.', email_template, user.employee_id, exc_info=True)


def _send_letters(user: User, template_names: list[str], effective_date: date, acting_user) -> list[LetterResult]:
    """Send each letter on its own: one that fails is reported and does not stop the others, and a letter counts as sent only when the
    mail really went out (send_template_email raises otherwise and records the failure in the email log)."""
    context = _context(user, effective_date)
    results: list[LetterResult] = []
    for name in template_names:
        try:
            attachments = _pdf_attachments(user, name, effective_date)
            send_template_email(user.email, name, context, extra_attachments=attachments, module='accounts', triggered_by=acting_user)
            _keep_copies(user, name, attachments, acting_user)
            results.append(LetterResult(name, True))
        except Exception as exc:  # noqa: BLE001 - the failure is recorded in the email log and shown to HR, never swallowed silently
            logger.error('Internship letter %s could not be sent to employee %s: %s', name, user.employee_id, exc)
            results.append(LetterResult(name, False, str(exc)))
    return results


def _require_open_internship(user: User) -> None:
    if not is_intern(user):
        raise InternshipError('This person is not an intern.')
    if user.internship_outcome:
        raise InternshipError('This internship has already been closed.')
    if not user.internship_period_months:
        raise InternshipError('Set the internship period first.')


def set_internship_period(user: User, months: int, acting_user, send_letter: bool = True) -> list[LetterResult]:
    if not is_intern(user):
        raise InternshipError('Only an intern can have an internship period.')
    if user.internship_outcome:
        raise InternshipError('This internship has already been closed.')
    if not user.date_of_joining:
        raise InternshipError('Set the intern\'s joining date first.')
    if not 1 <= months <= MAX_PERIOD_MONTHS:
        raise InternshipError(f'The internship period must be between 1 and {MAX_PERIOD_MONTHS} months.')
    first_time = not user.internship_period_months
    user.internship_period_months = months
    user.save(update_fields=['internship_period_months', 'updated_at'])
    if send_letter and first_time:
        return _send_letters(user, [LETTER_OFFER], user.date_of_joining, acting_user)
    return []


def convert_to_employee(user: User, effective_date: date, acting_user) -> list[LetterResult]:
    _require_open_internship(user)
    user.employee_type = User.EMPLOYMENT_TYPE_PERMANENT
    user.employment_status = User.EMPLOYMENT_STATUS_PROBATION
    user.internship_outcome = User.INTERNSHIP_OUTCOME_CONVERTED
    user.internship_outcome_date = effective_date
    user.save(update_fields=['employee_type', 'employment_status', 'internship_outcome', 'internship_outcome_date', 'updated_at'])
    return _send_letters(user, [LETTER_EMPLOYMENT_OFFER, LETTER_COMPLETION], effective_date, acting_user)


def end_internship(user: User, effective_date: date, acting_user) -> list[LetterResult]:
    _require_open_internship(user)
    user.internship_outcome = User.INTERNSHIP_OUTCOME_ENDED
    user.internship_outcome_date = effective_date
    user.save(update_fields=['internship_outcome', 'internship_outcome_date', 'updated_at'])
    return _send_letters(user, [LETTER_COMPLETION, LETTER_TERMINATION], effective_date, acting_user)
