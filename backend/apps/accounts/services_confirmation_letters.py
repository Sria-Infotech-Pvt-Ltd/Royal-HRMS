"""The PDFs of a confirmation: the offer letter and, for somebody with a completed internship, the internship certificate."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from django.utils import timezone

from apps.accounts.models import EmployeeConfirmation, IssuedLetter, User
from apps.accounts.services_confirmation_plan import CODES, KIND_CERTIFICATE, KIND_LETTER, ConfirmationPlan, InternshipFacts, kinds_for, position_on
from apps.accounts.services_letter import letter_for_employee
from core.date_utils import format_date_display

LONG_DATE = '%d %B %Y'
ID_NOT_ASSIGNED = 'Assigned on confirmation'
KINDS = {code: kind for kind, code in CODES.items()}


@dataclass(frozen=True)
class LetterFacts:
    """Everything the two documents print that does not come from the employee record itself."""
    effective_date: date
    annual_ctc: Decimal
    breakup: dict
    designation: str
    internship: InternshipFacts | None = None
    employee_id: str = ''
    letter_date: date | None = None   # None is today; one that is sent again keeps the day of the confirmation


def facts_from_plan(plan: ConfirmationPlan) -> LetterFacts:
    return LetterFacts(plan.effective_date, plan.annual_ctc, stored_breakup(plan.breakup), plan.employee.designation, plan.internship,
                       ID_NOT_ASSIGNED if plan.gets_new_id else plan.employee.employee_id)


def facts_from_confirmation(confirmation: EmployeeConfirmation) -> LetterFacts:
    internship = (InternshipFacts(confirmation.internship_start, confirmation.internship_end, confirmation.internship_role)
                  if confirmation.has_internship else None)
    return LetterFacts(confirmation.effective_date, confirmation.annual_ctc, confirmation.salary_breakup, confirmation.designation, internship,
                       confirmation.new_employee_id, timezone.localdate(confirmation.applied_at) if confirmation.applied_at else None)


def stored_breakup(preview: dict) -> dict:
    """Payroll's preview reduced to what the letter prints: the earnings, then any employer contributions that are part of the CTC. Without
    those the total earnings are the CTC, so it is not printed twice."""
    def row(label, monthly, annual):
        return {'label': label, 'monthly': str(monthly), 'annual': str(annual)}

    summary = preview['summary']
    rows = [row(item['label'], item['monthly'], item['annual']) for item in preview['earnings'] if item['monthly']]
    rows.append(row('Total Earnings', summary['gross_monthly'], summary['gross_annual']))
    contributions = [item for item in preview['employer_contributions'] if item['included_in_ctc'] and item['monthly']]
    if contributions:
        rows += [row(item['label'], item['monthly'], item['annual']) for item in contributions]
        rows.append(row('Total CTC', summary['monthly_ctc'], summary['annual_ctc']))
    return {'structure': preview['structure']['name'], 'rows': rows}


def _money(value) -> str:
    from apps.payroll.services_payslip_pdf_format import format_inr

    return f'INR {format_inr(Decimal(str(value)), with_symbol=False)}'


def _letter_values(employee: User, facts: LetterFacts) -> dict:
    position = position_on(employee, facts.effective_date)
    return {
        'band': position.grade if position else '', 'employee_id': facts.employee_id, 'designation': facts.designation, 'annual_ctc': _money(facts.annual_ctc),
        'effective_date': format_date_display(facts.effective_date, LONG_DATE),
        'salary_rows': [(row['label'], _money(row['monthly']), _money(row['annual'])) for row in facts.breakup.get('rows', [])],
    }


def _certificate_values(internship: InternshipFacts, employee_id: str) -> dict:
    return {
        'employee_id': employee_id, 'designation': internship.role, 'salary_rows': [], 'annual_ctc': '',
        'internship_start': format_date_display(internship.start, LONG_DATE), 'internship_end': format_date_display(internship.end, LONG_DATE),
        'last_working_date': format_date_display(internship.end, LONG_DATE),
    }


def _values(kind: str, employee: User, facts: LetterFacts) -> dict:
    return _letter_values(employee, facts) if kind == KIND_LETTER else _certificate_values(facts.internship, facts.employee_id)


def draw(kind: str, employee: User, facts: LetterFacts) -> tuple[str, bytes]:
    """(file name, PDF) from the template under Settings. Raises LetterError when the template is switched off."""
    return letter_for_employee(CODES[kind], employee, extra=_values(kind, employee, facts), letter_date=facts.letter_date)


def confirmed_values(code: str, employee: User) -> dict:
    """What "Issue letter" needs to print the same two documents again for somebody who was confirmed; nothing for any other letter."""
    kind = KINDS.get(code)
    confirmation = EmployeeConfirmation.objects.filter(employee=employee, status=EmployeeConfirmation.STATUS_APPLIED).first() if kind else None
    if confirmation is None or (kind == KIND_CERTIFICATE and not confirmation.has_internship):
        return {}
    return _values(kind, employee, facts_from_confirmation(confirmation))


def _title(template_name: str) -> str:
    """The name the employee reads. A note in brackets, as in "Offer letter (permanent)", only helps HR to tell its letters apart."""
    return re.sub(r'\s*\([^()]*\)$', '', template_name) or template_name


def sending_notes(confirmation: EmployeeConfirmation) -> list[IssuedLetter]:
    """One note per document: which one, and the address it went to. The PDF is not kept, it is drawn from the template for every e-mail.
    A document whose template is switched off is left out; a later resend adds it once it is on again."""
    from apps.accounts.models import LetterTemplate

    notes = []
    for kind in kinds_for(facts_from_confirmation(confirmation).internship):
        template = LetterTemplate.objects.filter(code=CODES[kind], is_active=True).first()
        if template is None:
            continue
        title = _title(template.name)
        note, _ = IssuedLetter.objects.update_or_create(confirmation=confirmation, template=template, defaults={'letter_name': title}, create_defaults={
            'employee': confirmation.employee, 'letter_name': title, 'template_version': template.version, 'file_name': f'{title}.pdf',
            'pdf': b'', 'has_salary': kind == KIND_LETTER, 'issued_by': confirmation.created_by,
        })
        notes.append(note)
    return notes


def draw_for_email(note: IssuedLetter, confirmation: EmployeeConfirmation) -> tuple[str, bytes]:
    file_name, pdf = draw(KINDS[note.template.code], confirmation.employee, facts_from_confirmation(confirmation))
    return file_name.replace(note.template.name, _title(note.template.name), 1), pdf


def mark_emailed(note: IssuedLetter, address: str) -> None:
    IssuedLetter.objects.filter(pk=note.pk).update(emailed_to=address, template_version=note.template.version, updated_at=timezone.now())
