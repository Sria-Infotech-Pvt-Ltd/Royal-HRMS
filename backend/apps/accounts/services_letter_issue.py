"""Issuing a letter to an employee: draw it with their real details, keep the exact PDF, and optionally email it to them."""
import logging
from datetime import date, datetime

from apps.accounts.letter_blocks import LetterError
from apps.accounts.models import IssuedLetter, LetterTemplate
from apps.accounts.services_letter import employee_context, draw_pdf
from apps.accounts.utils import send_template_email

logger = logging.getLogger(__name__)

EMAIL_TEMPLATE = 'issued_letter'
ALLOWED_EXTRA = ('last_working_date',)


def needs_salary(template: LetterTemplate) -> bool:
    """Whether the letter shows pay: the salary table, or the CTC inside its text."""
    blocks = (template.data or {}).get('blocks', [])
    return any(block.get('type') == 'salary_table' for block in blocks) or '{annual_ctc}' in str(blocks)


def _long_date(raw) -> str:
    text = str(raw or '').strip()
    if not text:
        return ''
    try:
        return datetime.strptime(text, '%Y-%m-%d').strftime('%d %B %Y')
    except ValueError:
        raise LetterError('Dates must be in YYYY-MM-DD format.')


def letter_values(raw: dict | None) -> dict:
    """The few values HR may type when issuing (today only the last working date); anything else is ignored."""
    raw = raw or {}
    return {key: _long_date(raw[key]) for key in ALLOWED_EXTRA if raw.get(key)}


def available_letters() -> list[LetterTemplate]:
    return list(LetterTemplate.objects.filter(is_active=True).order_by('name'))


def draw_for_employee(template: LetterTemplate, employee, raw_values: dict | None = None) -> tuple[str, bytes]:
    from apps.accounts.services_confirmation_letters import confirmed_values   # it imports this module through the internship service

    pdf = draw_pdf(template, employee_context(employee, extra={**confirmed_values(template.code, employee), **letter_values(raw_values)}))
    safe = ''.join(ch if ch.isalnum() else '_' for ch in (employee.full_name or 'employee')).strip('_')
    return f'{template.name} - {safe}.pdf', pdf


def issue_letter(template: LetterTemplate, employee, issued_by, raw_values: dict | None = None, send_email: bool = False) -> tuple[IssuedLetter, str]:
    """Draw, keep and (optionally) email the letter. Returns (record, email_problem): email_problem is '' when it was not asked for or went out.
    The record is kept even when the email fails, so HR can download the letter and send it another way."""
    file_name, pdf = draw_for_employee(template, employee, raw_values)
    record = IssuedLetter.objects.create(employee=employee, template=template, letter_name=template.name, template_version=template.version,
                                         file_name=file_name, pdf=pdf, has_salary=needs_salary(template), issued_by=issued_by)
    if not send_email:
        return record, ''
    if not employee.email:
        return record, 'This employee has no email address.'
    context = {'employee_name': employee.full_name, 'letter_name': template.name, 'company_name': employee_context(employee)['company_name']}
    try:
        send_template_email(employee.email, EMAIL_TEMPLATE, context, extra_attachments=[(file_name, pdf, 'application/pdf')],
                            module='accounts', triggered_by=issued_by)
    except Exception as exc:  # noqa: BLE001 - recorded in the email log and shown to HR, never swallowed silently
        logger.error('Issued letter %s could not be emailed to employee %s: %s', template.code, employee.employee_id, exc)
        return record, str(exc) or 'The email could not be sent.'
    record.emailed_to = employee.email
    record.save(update_fields=['emailed_to', 'updated_at'])
    return record, ''
