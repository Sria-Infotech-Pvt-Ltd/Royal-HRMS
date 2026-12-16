"""Employee Data Excel export: column catalogue, masking and workbook builder.

Who may export and which employees they see is decided by the view
(EmployeeExportView), using the same scope helper as the Employees list. This
module only turns an already-scoped queryset into an .xlsx file.

Rules applied here:
- Only fields that exist on User / EmployeeProfile. No salary, no Aadhaar
  number (none is stored), no document URLs.
- PAN, UAN, ESI and bank account numbers are always masked (last 4 shown),
  including for users allowed to select them.
- Every text cell is written as a string cell, so Excel never evaluates it,
  and values starting with a formula character get a leading apostrophe.
- Identifiers and phone numbers stay text, so leading zeros are kept.
"""
from __future__ import annotations

import io
import re
from dataclasses import dataclass
from datetime import date
from typing import Callable

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

MAX_EXPORT_ROWS = 5000

# Field groups, in the order shown in the export popup and written to the file.
GROUP_BASIC      = 'basic'
GROUP_CONTACT    = 'contact'
GROUP_EMPLOYMENT = 'employment'
GROUP_PERSONAL   = 'personal'
GROUP_EDUCATION  = 'education'
GROUP_EMERGENCY  = 'emergency'
GROUP_STATUTORY  = 'statutory'
GROUP_BANK       = 'bank'
GROUP_CUSTOM     = 'custom'

# Fields whose values are per experience record, written one row per record
# to the "Previous Experience" worksheet (linked by Employee ID) rather than
# as columns of the Employees sheet.
SHEET_EMPLOYEES  = 'employees'
SHEET_EXPERIENCE = 'experience'

CUSTOM_KEY_PREFIX = 'custom__'

GROUP_LABELS = {
    GROUP_BASIC:      'Basic Information',
    GROUP_CONTACT:    'Contact Information',
    GROUP_EMPLOYMENT: 'Employment Details',
    GROUP_PERSONAL:   'Personal Information',
    GROUP_EDUCATION:  'Education and Previous Experience',
    GROUP_EMERGENCY:  'Emergency Contact',
    GROUP_STATUTORY:  'Statutory Details',
    GROUP_BANK:       'Bank Details',
    GROUP_CUSTOM:     'Custom Onboarding Fields',
}

_FORMULA_START = ('=', '+', '-', '@', '\t', '\r')
# "+91 98765 43210" / "-" style values: not formulas, and an apostrophe would
# corrupt real phone numbers. They are still written as string cells.
_PHONE_LIKE = re.compile(r'^[+-]([0-9][0-9 ()\-]*)?$')   # also a lone '-' / '+' placeholder


def safe_text(value) -> str:
    """Formula-injection-safe text for a spreadsheet cell."""
    text = '' if value is None else str(value)
    if text[:1] in _FORMULA_START and not _PHONE_LIKE.match(text):
        return "'" + text
    return text


def mask_identifier(value) -> str:
    """Show only the last 4 characters: 'ABCDE1234F' -> 'XXXXXX234F'."""
    text = (value or '').strip()
    if not text:
        return ''
    if len(text) <= 4:
        return 'X' * len(text)
    return 'X' * (len(text) - 4) + text[-4:]


def _profile(user):
    # select_related('profile') is used by the view; a missing profile is
    # normal for some accounts and must not break the export.
    try:
        return user.profile
    except Exception:
        return None


def _p(attr: str) -> Callable:
    def get(user):
        p = _profile(user)
        return getattr(p, attr, '') if p else ''
    return get


def _p_display(attr: str) -> Callable:
    def get(user):
        p = _profile(user)
        if not p or not getattr(p, attr, ''):
            return ''
        return getattr(p, f'get_{attr}_display')()
    return get


def _p_masked(attr: str) -> Callable:
    def get(user):
        p = _profile(user)
        return mask_identifier(getattr(p, attr, '')) if p else ''
    return get


def _status(user) -> str:
    if not user.is_active:
        return 'Inactive'
    if user.must_change_password:
        return 'Onboarding'
    return 'Active'


def _person_name(attr: str) -> Callable:
    def get(user):
        other = getattr(user, attr, None)
        return other.full_name if other else ''
    return get


def _person_code(attr: str) -> Callable:
    def get(user):
        other = getattr(user, attr, None)
        return other.employee_id if other else ''
    return get


def _total_experience(user):
    p = _profile(user)
    if not p or p.total_experience_years is None:
        return ''
    return str(p.total_experience_years)


@dataclass(frozen=True)
class ExportField:
    key:       str
    label:     str
    group:     str
    get:       Callable
    default:   bool = False
    sensitive: bool = False   # needs employees.edit in addition to export
    masked:    bool = False   # value is always masked
    kind:      str  = 'text'  # 'text' | 'date' | 'int'
    width:     int  = 18
    sheet:     str  = SHEET_EMPLOYEES


FIELDS: tuple[ExportField, ...] = (
    # Basic Information
    ExportField('employee_id', 'Employee ID',   GROUP_BASIC, lambda u: u.employee_id, default=True, width=14),
    ExportField('full_name',   'Employee Name', GROUP_BASIC, lambda u: u.full_name,   default=True, width=26),
    # Contact Information
    ExportField('email',           'Primary Email',     GROUP_CONTACT, lambda u: u.email, default=True, width=30),
    ExportField('phone',           'Mobile Number',     GROUP_CONTACT, lambda u: u.phone, default=True, width=16),
    ExportField('alternate_email', 'Alternative Email', GROUP_CONTACT, _p('alternate_email'), width=30),
    # Employment Details
    ExportField('date_of_joining',      'Date of Joining',      GROUP_EMPLOYMENT, lambda u: u.date_of_joining, default=True, kind='date', width=15),
    ExportField('branch',               'Branch',               GROUP_EMPLOYMENT, lambda u: u.branch,      default=True),
    ExportField('department',           'Department',           GROUP_EMPLOYMENT, lambda u: u.department,  default=True),
    ExportField('designation',          'Designation',          GROUP_EMPLOYMENT, lambda u: u.designation, default=True, width=22),
    ExportField('reporting_manager',    'Reporting Manager',    GROUP_EMPLOYMENT, _person_name('reporting_manager'), default=True, width=24),
    ExportField('status',               'Employee Status',      GROUP_EMPLOYMENT, _status, default=True, width=15),
    ExportField('reporting_manager_id', 'Reporting Manager ID', GROUP_EMPLOYMENT, _person_code('reporting_manager'), width=14),
    ExportField('hr',                   'HR',                   GROUP_EMPLOYMENT, _person_name('hr'), width=24),
    ExportField('reporting_approver',   'Reporting Approver',   GROUP_EMPLOYMENT, _person_name('reporting_approver'), width=24),
    ExportField('role',                 'Role',                 GROUP_EMPLOYMENT, lambda u: u.role.display_name if u.role else ''),
    ExportField('notice_period_days',   'Notice Period (Days)', GROUP_EMPLOYMENT, lambda u: u.notice_period_days, kind='int', width=14),
    # Personal Information
    ExportField('gender',            'Gender',            GROUP_PERSONAL, _p_display('gender'), width=12),
    ExportField('marital_status',    'Marital Status',    GROUP_PERSONAL, _p_display('marital_status'), width=14),
    ExportField('blood_group',       'Blood Group',       GROUP_PERSONAL, _p('blood_group'), width=12),
    ExportField('father_name',       "Father's Name",     GROUP_PERSONAL, _p('father_name'), width=24),
    ExportField('date_of_birth',     'Date of Birth',     GROUP_PERSONAL, _p('date_of_birth'), sensitive=True, kind='date', width=15),
    ExportField('current_address',   'Current Address',   GROUP_PERSONAL, _p('current_address'),   sensitive=True, width=40),
    ExportField('permanent_address', 'Permanent Address', GROUP_PERSONAL, _p('permanent_address'), sensitive=True, width=40),
    # Education and Previous Experience
    ExportField('highest_qualification',  'Highest Qualification',      GROUP_EDUCATION, _p('highest_qualification'), width=22),
    ExportField('institution',            'Institution',                GROUP_EDUCATION, _p('institution'), width=26),
    ExportField('year_of_passing',        'Year of Passing',            GROUP_EDUCATION, _p('year_of_passing'), kind='int', width=12),
    ExportField('specialization',         'Specialization',             GROUP_EDUCATION, _p('specialization'), width=22),
    ExportField('total_experience_years', 'Total Experience (Years)',   GROUP_EDUCATION, _total_experience, width=14),
    # Per-record experience fields: `get` receives one EmployeeExperience
    # record (from experience_records()), not the user.
    ExportField('previous_employer',      'Previous Employer',          GROUP_EDUCATION, lambda r: r.employer,
                width=24, sheet=SHEET_EXPERIENCE),
    ExportField('previous_designation',   'Previous Designation',       GROUP_EDUCATION, lambda r: r.designation,
                width=22, sheet=SHEET_EXPERIENCE),
    ExportField('experience_from',        'Experience From',            GROUP_EDUCATION, lambda r: r.from_date,
                kind='date', width=15, sheet=SHEET_EXPERIENCE),
    ExportField('experience_to',          'Experience To',              GROUP_EDUCATION, lambda r: r.to_date,
                kind='date', width=15, sheet=SHEET_EXPERIENCE),
    ExportField('leaving_reason',         'Reason for Leaving',         GROUP_EDUCATION, lambda r: r.leaving_reason,
                width=30, sheet=SHEET_EXPERIENCE),
    # Emergency Contact
    ExportField('emergency_name',         'Emergency Contact Name',         GROUP_EMERGENCY, _p('emergency_name'), width=24),
    ExportField('emergency_relationship', 'Emergency Contact Relationship', GROUP_EMERGENCY, _p('emergency_relationship'), width=16),
    ExportField('emergency_phone',        'Emergency Contact Phone',        GROUP_EMERGENCY, _p('emergency_phone'), width=16),
    ExportField('emergency_email',        'Emergency Contact Email',        GROUP_EMERGENCY, _p('emergency_email'), width=28),
    # Statutory Details (all sensitive; identifiers always masked)
    ExportField('name_as_per_aadhar', 'Name as per Aadhaar', GROUP_STATUTORY, _p('name_as_per_aadhar'), sensitive=True, width=26),
    ExportField('pan_number',         'PAN (Masked)',        GROUP_STATUTORY, _p_masked('pan_number'), sensitive=True, masked=True, width=14),
    ExportField('uan_number',         'UAN (Masked)',        GROUP_STATUTORY, _p_masked('uan_number'), sensitive=True, masked=True, width=16),
    ExportField('esi_number',         'ESI Number (Masked)', GROUP_STATUTORY, _p_masked('esi_number'), sensitive=True, masked=True, width=16),
    # Bank Details (all sensitive; account number always masked)
    ExportField('account_holder_name', 'Account Holder Name',     GROUP_BANK, _p('account_holder_name'), sensitive=True, width=24),
    ExportField('bank_name',           'Bank Name',               GROUP_BANK, _p('bank_name'), sensitive=True, width=22),
    ExportField('bank_branch_name',    'Bank Branch',             GROUP_BANK, _p('bank_branch_name'), sensitive=True, width=20),
    ExportField('account_type',        'Account Type',            GROUP_BANK, _p_display('account_type'), sensitive=True, width=12),
    ExportField('account_number',      'Account Number (Masked)', GROUP_BANK, _p_masked('account_number'), sensitive=True, masked=True, width=20),
    ExportField('ifsc_code',           'IFSC Code',               GROUP_BANK, _p('ifsc_code'), sensitive=True, width=14),
)

FIELDS_BY_KEY = {f.key: f for f in FIELDS}
DEFAULT_FIELD_KEYS = tuple(f.key for f in FIELDS if f.default)

def experience_records(user) -> list:
    """The employee's EmployeeExperience records, in order. The view
    prefetches `experiences` when an experience column is selected, so this
    costs no query per employee."""
    return sorted(user.experiences.all(), key=lambda r: (r.order, r.id))


def _custom_value(field_key: str) -> Callable:
    def get(user):
        p = _profile(user)
        value = (p.custom_field_values or {}).get(field_key) if p else None
        if value is None:
            return ''
        if isinstance(value, bool):
            return 'Yes' if value else 'No'
        if isinstance(value, (list, tuple)):
            return ', '.join(str(v) for v in value if v not in (None, ''))
        return value
    return get


def custom_export_fields() -> list[ExportField]:
    """HR-created onboarding fields (Settings > Onboarding Fields), except
    file/image fields — files are never exported. Values come from
    EmployeeProfile.custom_field_values, like the Employee Details page."""
    from apps.accounts.models import OnboardingFieldConfig
    configs = (
        OnboardingFieldConfig.objects
        .filter(is_custom=True)
        .exclude(field_type=OnboardingFieldConfig.TYPE_FILE)
        .order_by('step', 'order', 'label')
    )
    return [
        ExportField(f'{CUSTOM_KEY_PREFIX}{c.field_key}', c.label, GROUP_CUSTOM, _custom_value(c.field_key), width=22)
        for c in configs
    ]


def all_fields() -> list[ExportField]:
    """Built-in columns followed by this company's custom onboarding fields."""
    return list(FIELDS) + custom_export_fields()


def field_catalogue(can_view_sensitive: bool, fields: list[ExportField] | None = None) -> list[dict]:
    """Groups and fields for the export popup."""
    fields = all_fields() if fields is None else fields
    groups = []
    for group_key, group_label in GROUP_LABELS.items():
        group_fields = [f for f in fields if f.group == group_key]
        if not group_fields:
            continue
        groups.append({
            'key':   group_key,
            'label': group_label,
            'fields': [
                {
                    'key':       f.key,
                    'label':     f.label,
                    'default':   f.default,
                    'sensitive': f.sensitive,
                    'masked':    f.masked,
                    'allowed':   can_view_sensitive or not f.sensitive,
                    'sheet':     f.sheet,
                }
                for f in group_fields
            ],
        })
    return groups


def ordered_fields(keys, fields: list[ExportField] | None = None) -> list[ExportField]:
    """Requested keys in catalogue order (stable, readable column layout)."""
    fields = all_fields() if fields is None else fields
    wanted = set(keys)
    return [f for f in fields if f.key in wanted]


_HEADER_FONT = Font(bold=True, color='FFFFFF')
_HEADER_FILL = PatternFill('solid', fgColor='1E4E8C')
_HEADER_ALIGN = Alignment(vertical='center', wrap_text=True)


def _cell(ws, field: ExportField, value):
    cell = WriteOnlyCell(ws)
    if field.kind == 'date' and isinstance(value, date):
        cell.value = value
        cell.number_format = 'DD-MM-YYYY'
        return cell
    if field.kind == 'int' and isinstance(value, int) and not isinstance(value, bool):
        cell.value = value
        return cell
    # Everything else is text: forced string type (never a formula, leading
    # zeros kept) and '@' format so Excel keeps treating it as text on edit.
    text = safe_text(value)
    if not text:
        return cell                     # empty cell, not an empty string
    cell.value = text
    cell.data_type = 's'
    cell.number_format = '@'
    return cell


def _start_sheet(wb, title: str, columns: list[ExportField]):
    ws = wb.create_sheet(title)
    for idx, field in enumerate(columns, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = field.width
    ws.freeze_panes = 'A2'
    header = []
    for field in columns:
        cell = WriteOnlyCell(ws, value=field.label)
        cell.font = _HEADER_FONT
        cell.fill = _HEADER_FILL
        cell.alignment = _HEADER_ALIGN
        header.append(cell)
    ws.append(header)
    return ws


_LINK_ID   = FIELDS_BY_KEY['employee_id']
_LINK_NAME = FIELDS_BY_KEY['full_name']
_RECORD_NO = ExportField('record_no', 'Record No.', GROUP_EDUCATION, lambda r: r, kind='int', width=10)


def build_workbook(users, fields: list[ExportField]) -> bytes:
    """Write the scoped users to an .xlsx (openpyxl write-only mode).

    Sheet "Employees": one row per employee with the selected columns.
    Sheet "Previous Experience" (only when an experience field is selected):
    one row per EmployeeExperience record, linked by Employee ID."""
    main_fields = [f for f in fields if f.sheet == SHEET_EMPLOYEES]
    exp_fields = [f for f in fields if f.sheet == SHEET_EXPERIENCE]
    if not main_fields:
        main_fields = [_LINK_ID, _LINK_NAME]       # keep the Employees sheet meaningful

    wb = Workbook(write_only=True)
    ws = _start_sheet(wb, 'Employees', main_fields)
    exp_rows = []
    for user in users:
        ws.append([_cell(ws, field, field.get(user)) for field in main_fields])
        if exp_fields:
            for number, record in enumerate(experience_records(user), start=1):
                exp_rows.append((user, number, record))

    if exp_fields:
        ws_exp = _start_sheet(wb, 'Previous Experience', [_LINK_ID, _LINK_NAME, _RECORD_NO, *exp_fields])
        for user, number, record in exp_rows:
            ws_exp.append(
                [_cell(ws_exp, _LINK_ID, user.employee_id), _cell(ws_exp, _LINK_NAME, user.full_name),
                 _cell(ws_exp, _RECORD_NO, number)]
                + [_cell(ws_exp, field, field.get(record)) for field in exp_fields]
            )

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
