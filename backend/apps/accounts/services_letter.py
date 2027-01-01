"""Letter templates and page designs: saving with versions, the values a letter can use, and drawing the PDF."""
import logging

from django.db import transaction
from django.utils import timezone

from apps.accounts.letter_certificate import clean_style
from apps.accounts.letter_blocks import LetterError, normalise_data, normalise_footer_columns
from apps.accounts.letter_pdf import render_letter_pdf
from apps.accounts.models import Company, LetterPageDesign, LetterTemplate, LetterTemplateVersion
from apps.accounts.services_employment_defaults import probation_text
from apps.accounts.email_blocks_safe import choice, colour, number
from core.date_utils import format_date_display

logger = logging.getLogger(__name__)

MAX_VERSIONS = 50
MAX_DATA_BYTES = 300_000

# Every value a letter may use, with a plain-English label for the editor's "Insert variable" list.
VARIABLES = {
    'employee_name': 'Employee name', 'formal_name': 'Name with title (Mr., Ms.)', 'first_name': 'First name',
    'employee_address': 'Employee address', 'employee_id': 'Employee ID', 'designation': 'Designation',
    'department': 'Department', 'location': 'Work location', 'manager_name': 'Reporting manager', 'band': 'Band',
    'joining_date': 'Date of joining', 'last_working_date': 'Last working date', 'letter_date': 'Letter date',
    'reference': 'Reference number', 'probation_months': 'Probation (months)', 'probation_period': 'Probation period', 'internship_start': 'Internship start',
    'internship_end': 'Internship end', 'period_months': 'Internship period (months)',
    'effective_date': 'Effective date (confirmation letter)', 'annual_ctc': 'Annual CTC (confirmation letter)',
    'company_name': 'Company name', 'company_address': 'Company address', 'company_website': 'Company website',
}


def company_values() -> dict:
    from apps.accounts.utils import _get_company_branding

    name, _logo, website, address = _get_company_branding()
    return {'company_name': name or '', 'company_address': address or '', 'company_website': website or ''}


def sample_context() -> dict:
    """Made-up values for the editor's preview, so no real person's details are ever used while designing."""
    today = format_date_display(timezone.localdate(), '%d %B %Y')
    return {
        'employee_name': 'Asha Verma', 'formal_name': 'Ms. Asha Verma', 'first_name': 'Asha',
        'employee_address': '12 Sample Street, Hyderabad, Telangana, 500001', 'employee_id': 'EMP0001', 'designation': 'Software Developer',
        'department': 'Engineering', 'location': 'Hyderabad', 'manager_name': 'Ravi Kumar', 'band': 'B1',
        'joining_date': today, 'last_working_date': today, 'letter_date': today, 'reference': 'REF/SAMPLE/0001',
        'probation_months': '6', 'probation_period': '6 months', 'internship_start': today, 'internship_end': today, 'period_months': '3',
        'effective_date': today, 'annual_ctc': 'INR 4,80,000',
        'salary_rows': [('Basic', 'INR 20,000.00', 'INR 2,40,000'), ('HRA', 'INR 8,000.00', 'INR 96,000'),
                        ('Special Allowance', 'INR 12,000.00', 'INR 1,44,000'), ('Total Earnings', 'INR 40,000.00', 'INR 4,80,000')],
        **company_values(),
    }


def _personal_values(employee) -> dict:
    """The title and the present address from the employee's profile. Without a title on record the name stands alone: it is never guessed."""
    from apps.accounts.models import EmployeeProfile

    name, profile = employee.full_name or '', EmployeeProfile.objects.filter(user=employee).first()
    if profile is None:
        return {'formal_name': name, 'employee_address': ''}
    parts = (profile.current_address, profile.current_address_line2, profile.current_village, profile.current_district,
             profile.current_state, profile.current_pin_code)
    return {'formal_name': f'{profile.salutation} {name}'.strip(),
            'employee_address': ', '.join(part.strip().strip(',') for part in parts if part and part.strip())}


def employee_context(employee, letter_date=None, extra: dict | None = None) -> dict:
    """The values for one real employee. Anything the record does not hold is left blank."""
    letter_date = letter_date or timezone.localdate()
    from apps.accounts.services_reporting_line import resolve_manager
    manager = resolve_manager(employee)
    context = {
        'employee_name': employee.full_name or '', 'first_name': (employee.full_name or '').split(' ')[0],
        'employee_id': employee.employee_id or '', 'designation': employee.designation or '', 'department': employee.department or '',
        'location': employee.work_location or employee.branch or '', 'manager_name': manager.full_name if manager else '',
        'band': '', 'joining_date': format_date_display(employee.date_of_joining, '%d %B %Y'),
        'last_working_date': '', 'letter_date': format_date_display(letter_date, '%d %B %Y'),
        'reference': f'REF/{letter_date:%Y}/{employee.employee_id or str(employee.pk)[:8]}/{letter_date:%d%m%y}',
        'probation_months': str(employee.probation_period_months or ''), 'probation_period': probation_text(employee.probation_period_months or None),
        'effective_date': '', 'annual_ctc': '',   # only the confirmation flow fills these in
        'internship_start': '', 'internship_end': '', 'period_months': str(getattr(employee, 'internship_period_months', '') or ''),
        **_personal_values(employee), **company_values(),
    }
    from apps.payroll.services_letter_salary import salary_rows_for_letter

    context['salary_rows'] = salary_rows_for_letter(employee, letter_date)
    context.update(extra or {})
    return context


def _check_size(data: dict) -> None:
    if len(str(data)) > MAX_DATA_BYTES:
        raise LetterError('This letter is too long. Shorten it or split it into two letters.')


@transaction.atomic
def save_template(template: LetterTemplate, data, user, note: str = '', page_design_id=None) -> LetterTemplate:
    clean = normalise_data(data)
    _check_size(clean)
    template.version = (template.version + 1) if template.pk and template.versions.exists() else 1
    template.data = clean
    template.updated_by = user
    if page_design_id is not None:
        template.page_design = LetterPageDesign.objects.filter(pk=page_design_id).first() if page_design_id else None
    template.save()
    LetterTemplateVersion.objects.create(template=template, number=template.version, data=clean, note=note[:200], created_by=user)
    stale = list(template.versions.order_by('-number').values_list('pk', flat=True)[MAX_VERSIONS:])
    if stale:
        LetterTemplateVersion.objects.filter(pk__in=stale).delete()
    return template


@transaction.atomic
def restore_version(template: LetterTemplate, number_: int, user) -> LetterTemplate:
    version = template.versions.filter(number=number_).first()
    if version is None:
        raise LetterError('That version does not exist.')
    return save_template(template, version.data, user, note=f'Restored version {number_}')


@transaction.atomic
def duplicate_template(template: LetterTemplate, user) -> LetterTemplate:
    base, n = template.code, 2
    while LetterTemplate.objects.filter(code=f'{base}-copy-{n}'[:60]).exists():
        n += 1
    copy = LetterTemplate.objects.create(code=f'{base}-copy-{n}'[:60], name=f'{template.name} (copy)'[:150], letter_type=template.letter_type,
                                         page_design=template.page_design, data=template.data, is_active=False, updated_by=user)
    LetterTemplateVersion.objects.create(template=copy, number=1, data=copy.data, note='Copied', created_by=user)
    return copy


def update_page_design(design: LetterPageDesign, values: dict) -> LetterPageDesign:
    """Apply the editable settings (never the images; those have their own upload) after checking each one."""
    name = str(values.get('name', design.name) or '').strip()[:100]
    if not name:
        raise LetterError('Give the page design a name.')
    if LetterPageDesign.objects.exclude(pk=design.pk).filter(name__iexact=name).exists():
        raise LetterError('Another page design already has this name.')
    design.name = name
    design.banner_height_mm = number(values.get('banner_height_mm', design.banner_height_mm), 10, 60, 28)
    design.banner_first_page_only = bool(values.get('banner_first_page_only', design.banner_first_page_only))
    design.footer_columns = normalise_footer_columns(values.get('footer_columns', design.footer_columns))
    design.footer_bg = colour(values.get('footer_bg', design.footer_bg), '#0b2a5b')
    design.footer_text = colour(values.get('footer_text', design.footer_text), '#ffffff')
    design.footer_height_mm = number(values.get('footer_height_mm', design.footer_height_mm), 10, 50, 22)
    design.font = choice(values.get('font', design.font), ('sans', 'serif'), 'serif')
    design.font_size = number(values.get('font_size', design.font_size), 9, 14, 11)
    design.margin_side_mm = number(values.get('margin_side_mm', design.margin_side_mm), 12, 40, 22)
    design.show_page_number = bool(values.get('show_page_number', design.show_page_number))
    if design._state.adding:   # the kind of design is chosen when it is created and never changed afterwards
        design.layout = choice(values.get('layout'), ('letter', 'certificate'), 'letter')
    design.accent_color = colour(values.get('accent_color', design.accent_color), '#d81b60')
    design.style = clean_style(values.get('style', design.style))
    design.save()
    if values.get('is_default'):
        LetterPageDesign.objects.filter(layout=design.layout).exclude(pk=design.pk).update(is_default=False)
        LetterPageDesign.objects.filter(pk=design.pk).update(is_default=True)
    return design


def effective_design(template: LetterTemplate):
    layout = 'certificate' if template.letter_type == 'certificate' else 'letter'
    designs = LetterPageDesign.objects.filter(layout=layout)
    found = template.page_design or designs.filter(is_default=True).first() or designs.first()
    if found is None and layout == 'certificate':
        return LetterPageDesign(name='Built-in certificate', layout='certificate')   # not saved: a certificate is still drawn landscape when no design exists
    return found


def draw_pdf(template: LetterTemplate, context: dict, data: dict | None = None, design=None) -> bytes:
    """The letter as a PDF. `data` is a draft not yet saved (the editor's live preview); by default the saved wording is used."""
    clean = normalise_data(data if data is not None else template.data)   # also fills in defaults for wording stored before a setting existed
    return render_letter_pdf(clean, design or effective_design(template), context, title=template.name)


def letter_for_employee(code: str, employee, extra: dict | None = None, letter_date=None) -> tuple[str, bytes]:
    """(file name, PDF bytes) of the active letter `code` for an employee; raises LetterError when there is no such active letter."""
    template = LetterTemplate.objects.filter(code=code, is_active=True).first()
    if template is None:
        raise LetterError(f'There is no active letter called "{code}".')
    pdf = draw_pdf(template, employee_context(employee, letter_date, extra))
    safe = ''.join(ch if ch.isalnum() else '_' for ch in (employee.full_name or 'employee')).strip('_')
    return f'{template.name} - {safe}.pdf', pdf
