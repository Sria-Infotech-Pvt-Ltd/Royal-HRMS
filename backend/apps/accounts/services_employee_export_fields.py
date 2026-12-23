"""The fields the Employee Directory's Excel export offers, by category.

One ExportField per column: a key, its header, and how to read it from an ExportRow. Rows are built on the directory's own
employee payload (views.shared._employee_dict), so a column always matches what the directory and the record show. Company-
defined onboarding fields and document types are added from their configuration, so a new one appears without a code change.

Locked fields follow the rules of the screens: full PAN, Aadhaar, bank and passport numbers need employees.view_sensitive (as
EmployeeRevealSensitiveView does), pay needs payroll.view. Disability details are locked too: they are health data.
Family, nominee and full education/employment records need onboarding.edit, the permission that opens another person's records.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from apps.accounts.models import DocumentTypeConfig, EmployeeProfile, OnboardingFieldConfig, User
from core.permissions import has_perm

SENSITIVE = 'employees.view_sensitive'
PAYROLL = 'payroll.view'
RECORDS = 'onboarding.edit'

PERSONAL = 'personal'
EMPLOYMENT = 'employment'
EDUCATION = 'education'
EXPERIENCE = 'experience'
IDENTIFICATION = 'identification'
BANK = 'bank'
EMERGENCY = 'emergency'
DOCUMENTS = 'documents'
SALARY = 'salary'
STATUS = 'status'
CATEGORIES = (
    (PERSONAL, 'Personal Information'), (EMPLOYMENT, 'Employment Details'), (EDUCATION, 'Education Details'),
    (EXPERIENCE, 'Previous Employment'), (IDENTIFICATION, 'Identification Details'), (BANK, 'Bank Details'),
    (EMERGENCY, 'Emergency Contacts'), (DOCUMENTS, 'Documents'), (SALARY, 'Salary Details'), (STATUS, 'Employee Status'),
)

# Ticked when the dialog opens.
DEFAULT_KEYS = frozenset({
    'employee_id', 'full_name', 'work_email', 'phone', 'department', 'designation', 'branch', 'date_of_joining', 'employment_stage',
})


@dataclass
class ExportRow:
    user: User
    data: dict                         # _employee_dict(user)
    profile: EmployeeProfile | None
    salary: Any = None                 # the current EmployeeSalaryConfig
    skills: dict = field(default_factory=dict)


@dataclass(frozen=True)
class ExportField:
    key: str
    label: str
    category: str
    read: Callable[[ExportRow], Any]
    permission: str | None = None


# ── Readers ────────────────────────────────────────────────────────────────────

def _user(name: str):
    return lambda row: getattr(row.user, name)


def _user_choice(name: str):
    return lambda row: getattr(row.user, f'get_{name}_display')()


def _data(name: str):
    return lambda row: row.data.get(name)


def _profile(name: str):
    return lambda row: getattr(row.profile, name) if row.profile else None


def _profile_choice(name: str):
    return lambda row: getattr(row.profile, f'get_{name}_display')() if row.profile else None


def _person(name: str, part: str = 'name'):
    return lambda row: (row.data.get(name) or {}).get(part)


def _joined(values: Iterable) -> str:
    """Several records in one cell, in the same order in every column ('-' keeps the place of a missing value)."""
    texts = [str(value).strip() if value not in (None, '') else '' for value in values]
    return ' | '.join(text or '-' for text in texts) if any(texts) else ''


def _records(relation: str, read: Callable[[Any], Any]):
    return lambda row: _joined(read(record) for record in getattr(row.user, relation).all())


def _day(value) -> str:
    return value.strftime('%d-%m-%Y') if value else ''


def _salary(name: str):
    return lambda row: getattr(row.salary, name) if row.salary else None


def _monthly_ctc(row: ExportRow):
    return (row.salary.annual_ctc / 12).quantize(Decimal('0.01')) if row.salary else None


def _document_status(type_key: str):
    def read(row: ExportRow) -> str:
        found = [document for document in row.user.employee_documents.all() if document.document_type == type_key]
        return ', '.join(dict.fromkeys(f'Uploaded ({document.get_verification_status_display()})' for document in found)) or 'Not uploaded'
    return read


def _missing_documents(required: list[tuple[str, str]]):
    def read(row: ExportRow) -> str:
        uploaded = {document.document_type for document in row.user.employee_documents.all()}
        return ', '.join(label for key, label in required if key not in uploaded)
    return read


def _custom_value(config: OnboardingFieldConfig):
    if config.field_type == OnboardingFieldConfig.TYPE_FILE:
        return lambda row: ', '.join(f.file_name for f in row.user.custom_field_files.all() if f.field_key == config.field_key)

    def read(row: ExportRow):
        value = (row.profile.custom_field_values or {}).get(config.field_key) if row.profile else None
        return ', '.join(map(str, value)) if isinstance(value, list) else value
    return read


# ── Built-in fields ────────────────────────────────────────────────────────────

def _personal() -> list[ExportField]:
    rows = [
        ('full_name', 'Full Name', _user('full_name')), ('salutation', 'Salutation', _profile('salutation')),
        ('display_name', 'Display Name', _profile('display_name')), ('date_of_birth', 'Date of Birth', _profile('date_of_birth')),
        ('gender', 'Gender', _profile_choice('gender')), ('marital_status', 'Marital Status', _profile_choice('marital_status')),
        ('blood_group', 'Blood Group', _profile('blood_group')), ('nationality', 'Nationality', _profile('nationality')),
        ('place_of_birth', 'Place of Birth', _profile('place_of_birth')), ('father_name', "Father's Name", _profile('father_name')),
        ('mother_name', "Mother's Name", _profile('mother_name')), ('languages_known', 'Languages Known', _profile('languages_known')),
        ('phone', 'Mobile Number', _user('phone')), ('personal_email', 'Personal Email', _profile('personal_email')),
    ]
    for prefix, name in (('current', 'Current'), ('permanent', 'Permanent')):
        rows += [
            (f'{prefix}_address', f'{name} Address', _profile(f'{prefix}_address')),
            (f'{prefix}_address_line2', f'{name} Address Line 2', _profile(f'{prefix}_address_line2')),
            (f'{prefix}_village', f'{name} Village / Town', _profile(f'{prefix}_village')),
            (f'{prefix}_district', f'{name} District', _profile(f'{prefix}_district')),
            (f'{prefix}_state', f'{name} State', _profile(f'{prefix}_state')),
            (f'{prefix}_pin_code', f'{name} PIN Code', _profile(f'{prefix}_pin_code')),
        ]
    rows += [
        ('family_members', 'Family Members', _records('family_members', lambda m: f'{m.name} ({m.get_relationship_display()})')),
        ('family_dates_of_birth', 'Family Dates of Birth', _records('family_members', lambda m: _day(m.date_of_birth))),
        ('nominees', 'Nominees', _records(
            'epf_nominees', lambda n: f'{n.family_member.name} ({n.get_scheme_display()}, {n.share_percentage}%)')),
    ]
    records = {'family_members', 'family_dates_of_birth', 'nominees'}
    return [ExportField(key, label, PERSONAL, read, RECORDS if key in records else None) for key, label, read in rows]


def _employment() -> list[ExportField]:
    rows = [
        ('employee_id', 'Employee ID', _user('employee_id')), ('legacy_employee_code', 'Old Employee ID', _user('legacy_employee_code')),
        ('work_email', 'Work Email', _user('email')), ('department', 'Department', _data('department')),
        ('parent_department', 'Parent Department', _data('org_unit_parent_name')), ('designation', 'Designation', _user('designation')),
        ('grade', 'Grade', _data('position_grade')), ('employee_type', 'Employment Type', _user('employee_type')),
        ('branch', 'Branch', _user('branch')), ('work_location', 'Work Location', _user('work_location')),
        ('work_mode', 'Work Mode', _user_choice('work_mode')), ('date_of_joining', 'Date of Joining', _user('date_of_joining')),
        ('probation_period_months', 'Probation Period (Months)', _user('probation_period_months')),
        ('notice_period_days', 'Notice Period (Days)', _user('notice_period_days')),
        ('reporting_manager', 'Reporting Manager', _person('reporting_manager')),
        ('reporting_manager_id', 'Reporting Manager ID', _person('reporting_manager', 'id')),
        ('hr_partner', 'HR Partner', _person('hr')), ('dotted_line_manager', 'Dotted-line Manager', _person('dotted_line_manager')),
        ('attendance_scheme', 'Attendance Scheme', _user_choice('attendance_scheme')),
        ('leave_plan', 'Leave Plan', lambda row: row.user.leave_plan.name if row.user.leave_plan_id else None),
        ('primary_skills', 'Primary Skills', lambda row: ', '.join(row.skills.get('primary', []))),
        ('secondary_skills', 'Secondary Skills', lambda row: ', '.join(row.skills.get('secondary', []))),
        ('core_skills', 'Core Skills Summary', _profile('core_skills')), ('certifications', 'Certifications', _profile('certifications')),
    ]
    return [ExportField(key, label, EMPLOYMENT, read) for key, label, read in rows]


def _education_and_experience() -> list[ExportField]:
    education = [
        ('highest_qualification', 'Highest Qualification', _profile('highest_qualification')),
        ('institution', 'Institution', _profile('institution')), ('specialization', 'Specialization', _profile('specialization')),
        ('year_of_passing', 'Year of Passing', _profile('year_of_passing')),
        ('all_qualifications', 'All Qualifications', _records('education_records', lambda r: r.display_label())),
        ('all_institutions', 'All Institutions', _records('education_records', lambda r: r.institution)),
        ('all_specializations', 'All Specializations', _records('education_records', lambda r: r.specialization)),
        ('all_scores', 'All Marks / Grades', _records('education_records', lambda r: r.percentage)),
        ('all_education_start_dates', 'All Education Start Dates', _records('education_records', lambda r: _day(r.start_date))),
        ('all_education_end_dates', 'All Education End Dates', _records('education_records', lambda r: _day(r.end_date))),
    ]
    experience = [
        ('total_experience_years', 'Total Experience (Years)', _profile('total_experience_years')),
        ('previous_employer', 'Previous Employer', _profile('previous_employer')),
        ('previous_designation', 'Previous Designation', _profile('previous_designation')),
        ('leaving_reason', 'Reason for Leaving', _profile('leaving_reason')),
        ('all_employers', 'All Previous Employers', _records('experience_records', lambda r: r.employer_name)),
        ('all_previous_designations', 'All Previous Designations', _records('experience_records', lambda r: r.designation)),
        ('all_previous_types', 'All Previous Employment Types', _records('experience_records', lambda r: r.get_employment_type_display())),
        ('all_experience_start_dates', 'All Employment Start Dates', _records('experience_records', lambda r: _day(r.start_date))),
        ('all_experience_end_dates', 'All Employment End Dates', _records('experience_records', lambda r: _day(r.end_date))),
        ('all_responsibilities', 'All Responsibilities', _records('experience_records', lambda r: r.responsibilities)),
        ('all_leaving_reasons', 'All Reasons for Leaving', _records('experience_records', lambda r: r.reason_for_leaving)),
    ]
    # The all_* columns read the person's record lists; the others are the summaries the directory already shows.
    return [
        ExportField(key, label, category, read, RECORDS if key.startswith('all_') else None)
        for category, rows in ((EDUCATION, education), (EXPERIENCE, experience)) for key, label, read in rows
    ]


def _identification_and_bank() -> list[ExportField]:
    identification = [
        ('pan_number', 'PAN Number', _profile('pan_number'), SENSITIVE), ('aadhaar_number', 'Aadhaar Number', _profile('aadhaar_number'), SENSITIVE),
        ('name_as_per_aadhar', 'Name as per Aadhaar', _profile('name_as_per_aadhar'), SENSITIVE),
        ('uan_number', 'UAN', _profile('uan_number'), SENSITIVE), ('pf_covered', 'PF Covered', _profile('pf_covered'), None),
        ('pf_number', 'PF Number', _profile('pf_number'), SENSITIVE), ('esi_covered', 'ESI Covered', _profile('esi_covered'), None),
        ('esi_number', 'ESI Number', _profile('esi_number'), SENSITIVE),
        ('passport_number', 'Passport Number', _profile('passport_number'), SENSITIVE),
        ('passport_issue_date', 'Passport Issue Date', _profile('passport_issue_date'), SENSITIVE),
        ('passport_expiry', 'Passport Expiry Date', _profile('passport_expiry'), SENSITIVE),
        ('passport_place_of_issue', 'Passport Place of Issue', _profile('passport_place_of_issue'), SENSITIVE),
        ('passport_country_of_issue', 'Passport Country of Issue', _profile('passport_country_of_issue'), SENSITIVE),
        ('is_international_worker', 'International Worker', _profile('is_international_worker'), None),
        ('international_worker_country', 'International Worker Country', _profile('international_worker_country'), None),
        ('is_disabled', 'Specially Abled', _profile('is_disabled'), SENSITIVE),
        ('disability_type', 'Disability Type', _profile_choice('disability_type'), SENSITIVE),
        ('disability_percentage', 'Disability Percentage', _profile('disability_percentage'), SENSITIVE),
        ('disability_certificate_number', 'Disability Certificate Number', _profile('disability_certificate_number'), SENSITIVE),
    ]
    bank = [
        ('account_holder_name', 'Account Holder Name', _profile('account_holder_name'), None),
        ('account_number', 'Bank Account Number', _profile('account_number'), SENSITIVE),
        ('ifsc_code', 'IFSC Code', _profile('ifsc_code'), SENSITIVE), ('bank_name', 'Bank Name', _profile('bank_name'), None),
        ('bank_branch_name', 'Bank Branch', _profile('bank_branch_name'), None),
        ('account_type', 'Account Type', _profile_choice('account_type'), None),
    ]
    return ([ExportField(key, label, IDENTIFICATION, read, permission) for key, label, read, permission in identification]
            + [ExportField(key, label, BANK, read, permission) for key, label, read, permission in bank])


def _emergency_salary_status() -> list[ExportField]:
    emergency = [
        ('emergency_name', 'Emergency Contact Name', _profile('emergency_name')),
        ('emergency_relationship', 'Emergency Contact Relationship', _profile('emergency_relationship')),
        ('emergency_phone', 'Emergency Contact Phone', _profile('emergency_phone')),
        ('emergency_email', 'Emergency Contact Email', _profile('emergency_email')),
    ]
    salary = [
        ('annual_ctc', 'Annual CTC', _salary('annual_ctc')), ('monthly_ctc', 'Monthly CTC', _monthly_ctc),
        ('annual_variable_pay', 'Annual Variable Pay', _salary('annual_variable_pay')),
        ('salary_structure', 'Salary Structure', lambda r: r.salary.salary_structure.name if r.salary and r.salary.salary_structure_id else None),
        ('salary_effective_from', 'Salary Effective From', _salary('effective_from')),
        ('pay_scale_group', 'Pay Scale Group', _salary('pay_scale_group')), ('pay_scale_level', 'Pay Scale Level', _salary('pay_scale_level')),
        ('pay_group', 'Pay Group', _user_choice('pay_group')), ('payment_method', 'Payment Method', _user_choice('payment_method')),
    ]
    status = [
        ('employment_stage', 'Employment Stage', _data('employment_stage_label')),
        ('confirmation_status', 'Probation / Confirmed', _user_choice('employment_status')),
        ('confirmation_date', 'Confirmation Date', _user('confirmation_date')),
        ('onboarding_status', 'Onboarding Status', _onboarding_label), ('account_status', 'Account Status', _account_label),
        ('on_notice', 'On Notice Period', lambda row: bool(row.data.get('last_working_day'))),
        ('last_working_day', 'Last Working Day', _last_working_day),
    ]
    return ([ExportField(key, label, EMERGENCY, read) for key, label, read in emergency]
            + [ExportField(key, label, SALARY, read, PAYROLL) for key, label, read in salary]
            + [ExportField(key, label, STATUS, read) for key, label, read in status])


def _onboarding_label(row: ExportRow) -> str:
    from apps.accounts.services_lifecycle_status import ONBOARDING_STAGE_LABELS
    return ONBOARDING_STAGE_LABELS.get(row.data.get('onboarding_stage'), '')


def _account_label(row: ExportRow) -> str:
    from apps.accounts.services_lifecycle_status import ACCOUNT_LABELS
    return ACCOUNT_LABELS.get(row.data.get('account_status'), '')


def _last_working_day(row: ExportRow):
    """The last working day of the current employment, past or upcoming (approved separations only)."""
    from apps.accounts.services_lifecycle_status import approved_last_working_days, latest_last_working_day
    return latest_last_working_day(row.user.date_of_joining, approved_last_working_days(row.user))


# ── Configured fields and the full list ────────────────────────────────────────

_CATEGORY_BY_STEP = {
    OnboardingFieldConfig.STEP_PERSONAL: PERSONAL, OnboardingFieldConfig.STEP_EDUCATION: EDUCATION,
    OnboardingFieldConfig.STEP_BANK: BANK, OnboardingFieldConfig.STEP_EMERGENCY: EMERGENCY,
}


def _configured() -> list[ExportField]:
    types = list(DocumentTypeConfig.objects.filter(visible=True).values_list('type_key', 'label', 'required'))
    fields = [ExportField(f'document:{key}', f'{label} (Document)', DOCUMENTS, _document_status(key)) for key, label, _ in types]
    fields.append(ExportField(
        'missing_documents', 'Missing Required Documents', DOCUMENTS, _missing_documents([(k, name) for k, name, required in types if required]),
    ))
    for config in OnboardingFieldConfig.objects.filter(is_custom=True, visible=True):
        is_file = config.field_type == OnboardingFieldConfig.TYPE_FILE
        category = DOCUMENTS if is_file else _CATEGORY_BY_STEP.get(config.step, PERSONAL)
        # A company's own bank-step field may hold an account number, so it is locked like the built-in ones.
        fields.append(ExportField(
            f'custom:{config.field_key}', config.label, category, _custom_value(config), SENSITIVE if category == BANK else None,
        ))
    return fields


def export_fields() -> list[ExportField]:
    """Every field, in category order: the order of the Excel columns."""
    fields = (_personal() + _employment() + _education_and_experience() + _identification_and_bank()
              + _emergency_salary_status() + _configured())
    order = {key: index for index, (key, _) in enumerate(CATEGORIES)}
    return sorted(fields, key=lambda item: order[item.category])


def catalogue_for(viewer: User) -> list[dict]:
    """The categories and fields for the dialog; is_locked marks what this viewer may not export."""
    allowed = {code: has_perm(viewer, code) for code in (SENSITIVE, PAYROLL, RECORDS)}
    fields = export_fields()
    return [{
        'key': category, 'label': label,
        'fields': [{
            'key': item.key, 'label': item.label, 'is_default': item.key in DEFAULT_KEYS,
            'is_sensitive': item.permission is not None, 'is_locked': item.permission is not None and not allowed[item.permission],
        } for item in fields if item.category == category],
    } for category, label in CATEGORIES]
