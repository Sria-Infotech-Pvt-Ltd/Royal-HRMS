"""The Employee Directory's fields: the ONE list behind the table's columns, its filters, its sorting and the Excel export.

To add a field, add one line to its category below: a key, a label and a Source (services_directory_sources). The column, the
filter operators, the dropdown choices, the sort and the export all follow from it. Company-defined onboarding fields and
document types are added from their configuration, so a new one appears without a code change.

Who may use a field is its `permission`, on top of employees.view; it is enforced for display, filtering, sorting and export:
  * none                      basic, job and status fields, the Login ID, the work email and the mobile number;
  * onboarding.edit           personal, contact, education, documents: the permission that opens another person's records;
  * employees.view_sensitive  government and bank numbers, passport, disability (as EmployeeRevealSensitiveView does);
  * payroll.view              pay.
Encrypted and other ID numbers are masked in the table; the full value leaves only through the audited export or reveal action.
"""
from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
from typing import Any

from django.db.models import CharField, DateField, DecimalField, Q

from apps.accounts import services_directory_expressions as computed
from apps.accounts.models import ContactMethod, User
from apps.accounts.services_directory_base import (
    BANK, BASIC, CATEGORIES, CONTACT, DEFAULT_KEYS, EDUCATION, EXPERIENCE, JOB, PAYROLL, PERSONAL, RECORDS, SALARY, SENSITIVE, STATUS,
    STATUTORY, DirectoryField, fields_of,
)
from apps.accounts.services_directory_configured import configured_fields
from apps.accounts.services_directory_sources import (
    CHOICE, DATE, NUMBER, TEXT, YES_NO_CHOICES, DirectoryRow, Source, from_person, from_profile, from_profile_choice, from_records, from_user,
    from_user_choice,
)
from core.permissions import has_perm

# ── Readers for values that are worked out ─────────────────────────────────────

def _data(name: str) -> Callable[[DirectoryRow], Any]:
    return lambda row: row.data.get(name)


def _computed(read: Callable[[DirectoryRow], Any], expression, kind: str = TEXT, **options) -> Source:
    return Source(read, expression=expression, kind=kind, **options)


def _in_use(read: Callable[[DirectoryRow], Any], expression) -> Source:
    """A dropdown of the values in use, e.g. the departments people are in."""
    return Source(read, expression=expression, kind=CHOICE, has_dynamic_choices=True)


def _manager(part: str, expression) -> Source:
    return _computed(lambda row: (row.data.get('reporting_manager') or {}).get(part), expression)


def _skills(name: str, is_primary: bool) -> Source:
    return Source(
        lambda row: ', '.join((row.skills or {}).get(name, [])), ('skills__skill__name', 'skills__skill_text'),
        where=Q(skills__is_primary=is_primary), prefetch=('skills',),
    )


def _salary(column: str, output_field=None, kind: str = TEXT) -> Source:
    return _computed(
        lambda row: getattr(row.salary, column) if row.salary else None, computed.current_salary(column, output_field or CharField()), kind,
    )


def _money() -> DecimalField:
    return DecimalField(max_digits=16, decimal_places=2)


def _work_email() -> Source:
    work = ContactMethod.TYPE_WORK_EMAIL
    return Source(
        lambda row: next((method.value for method in row.user.contact_methods.all() if method.type == work), ''),
        ('contact_methods__value',), where=Q(contact_methods__type=work), prefetch=('contact_methods',),
    )


def _monthly_ctc(row: DirectoryRow):
    return (row.salary.annual_ctc / 12).quantize(Decimal('0.01')) if row.salary else None


def _onboarding_choices() -> tuple:
    from apps.accounts.services_lifecycle_status import ONBOARDING_STAGE_BY_STATUS, ONBOARDING_STAGE_LABELS

    return tuple((raw, ONBOARDING_STAGE_LABELS[stage]) for raw, stage in ONBOARDING_STAGE_BY_STATUS.items())


def _onboarding_label(row: DirectoryRow) -> str:
    return dict(_onboarding_choices()).get(row.user.onboarding_status, '')


def _account_label(row: DirectoryRow) -> str:
    from apps.accounts.services_lifecycle_status import ACCOUNT_LABELS

    return ACCOUNT_LABELS.get(row.data.get('account_status'), '')


def _last_working_day(row: DirectoryRow):
    """The last working day of the current employment, past or upcoming (approved separations only)."""
    from apps.accounts.services_lifecycle_status import approved_last_working_days, latest_last_working_day

    return latest_last_working_day(row.user.date_of_joining, approved_last_working_days(row.user))


# ── The fields ─────────────────────────────────────────────────────────────────

def _basic_and_job() -> list[DirectoryField]:
    basic = [
        ('employee_id', 'Employee ID', from_user('employee_id')), ('full_name', 'Full Name', from_user('full_name')),
        ('legacy_employee_code', 'Old Employee ID', from_user('legacy_employee_code')),
        ('display_name', 'Display Name', from_profile('display_name')), ('salutation', 'Salutation', from_profile('salutation')),
    ]
    job = [
        ('designation', 'Position', from_user('designation')), ('department', 'Department', _in_use(_data('department'), computed.department)),
        ('parent_department', 'Parent Department', _in_use(_data('org_unit_parent_name'), computed.parent_department)),
        ('grade', 'Grade', _in_use(_data('position_grade'), computed.grade)), ('employee_type', 'Employment Type', from_user('employee_type')),
        ('branch', 'Location', Source(lambda row: row.user.branch, ('branch',), kind=CHOICE, has_dynamic_choices=True)),
        ('work_location', 'Work Location', from_user('work_location')), ('work_mode', 'Work Mode', from_user_choice('work_mode')),
        ('date_of_joining', 'Joined', from_user('date_of_joining')),
        ('probation_period_months', 'Probation Period (Months)', from_user('probation_period_months')),
        ('notice_period_days', 'Notice Period (Days)', from_user('notice_period_days')),
        ('reporting_manager', 'Reporting Manager', _manager('name', computed.reporting_manager)),
        ('reporting_manager_id', 'Reporting Manager ID', _manager('id', computed.reporting_manager_id)),
        ('hr_partner', 'HR Partner', from_person('hr', 'hr')),
        ('dotted_line_manager', 'Dotted-line Manager', _computed(
            lambda row: (row.data.get('dotted_line_manager') or {}).get('name'), computed.dotted_line_manager)),
        ('attendance_scheme', 'Attendance Scheme', from_user_choice('attendance_scheme')),
        ('leave_plan', 'Leave Plan', Source(
            lambda row: computed.leave_plan_of(row.user), expression=computed.leave_plan, kind=CHOICE, has_dynamic_choices=True)),
        ('primary_skills', 'Primary Skills', _skills('primary', True)), ('secondary_skills', 'Secondary Skills', _skills('secondary', False)),
        ('core_skills', 'Core Skills Summary', from_profile('core_skills')), ('certifications', 'Certifications', from_profile('certifications')),
    ]
    return fields_of(BASIC, None, basic) + fields_of(JOB, None, job)


def _status() -> list[DirectoryField]:
    from apps.accounts.services_lifecycle_status import ACCOUNT_LABELS, STAGE_LABELS

    labels = computed.STATUS_LABELS
    return fields_of(STATUS, None, [
        ('status', 'Status', _computed(lambda row: labels[computed.status_of(row.data)], computed.status, CHOICE, choices=tuple(labels.items()))),
        ('employment_stage', 'Employment Stage', _computed(
            _data('employment_stage_label'), computed.employment_stage, CHOICE, choices=tuple(STAGE_LABELS.items()))),
        ('confirmation_status', 'Probation / Confirmed', from_user_choice('employment_status')),
        ('confirmation_date', 'Confirmation Date', from_user('confirmation_date')),
        ('onboarding_status', 'Onboarding Status', Source(_onboarding_label, ('onboarding_status',), choices=_onboarding_choices())),
        ('account_status', 'Account Status', _computed(
            _account_label, computed.account_status, CHOICE, choices=tuple(ACCOUNT_LABELS.items()))),
        ('on_notice', 'On Notice Period', _computed(
            lambda row: bool(row.data.get('last_working_day')), computed.on_notice, CHOICE, choices=YES_NO_CHOICES)),
        ('last_working_day', 'Last Working Day', _computed(_last_working_day, computed.last_working_day, DATE)),
    ])


def _contact_and_personal() -> list[DirectoryField]:
    contact = [('personal_email', 'Personal Email', from_profile('personal_email'))]
    for prefix, name in (('current', 'Current'), ('permanent', 'Permanent')):
        contact += [
            (f'{prefix}_{part}', f'{name} {label}', from_profile(f'{prefix}_{part}')) for part, label in (
                ('address', 'Address'), ('address_line2', 'Address Line 2'), ('village', 'Village / Town'),
                ('district', 'District'), ('state', 'State'), ('pin_code', 'PIN Code'))
        ]
    contact += [
        (f'emergency_{part}', f'Emergency Contact {label}', from_profile(f'emergency_{part}'))
        for part, label in (('name', 'Name'), ('relationship', 'Relationship'), ('phone', 'Phone'), ('email', 'Email'))
    ]
    personal = [
        ('date_of_birth', 'Date of Birth', from_profile('date_of_birth')), ('gender', 'Gender', from_profile_choice('gender')),
        ('marital_status', 'Marital Status', from_profile_choice('marital_status')), ('blood_group', 'Blood Group', from_profile('blood_group')),
        ('nationality', 'Nationality', from_profile('nationality')), ('place_of_birth', 'Place of Birth', from_profile('place_of_birth')),
        ('father_name', "Father's Name", from_profile('father_name')), ('mother_name', "Mother's Name", from_profile('mother_name')),
        ('languages_known', 'Languages Known', from_profile('languages_known')),
        ('family_members', 'Family Members', from_records('family_members', 'name', lambda m: f'{m.name} ({m.get_relationship_display()})')),
        ('family_dates_of_birth', 'Family Dates of Birth', from_records('family_members', 'date_of_birth', lambda m: _day(m.date_of_birth))),
        ('nominees', 'Nominees', from_records(
            'epf_nominees', 'family_member__name', lambda n: f'{n.family_member.name} ({n.get_scheme_display()}, {n.share_percentage}%)',
            prefetch='epf_nominees__family_member')),
    ]
    return (
        # The key of the Login ID stays `work_email`: people's saved views and exports hold it. The Work Email has a key of its own.
        fields_of(CONTACT, None, [
            ('work_email', 'Login ID', from_user('email')), ('work_email_address', 'Work Email', _work_email()),
            ('phone', 'Mobile Number', from_user('phone')),
        ])
        + fields_of(CONTACT, RECORDS, contact) + fields_of(PERSONAL, RECORDS, personal)
    )


def _day(value) -> str:
    return value.strftime('%d-%m-%Y') if value else ''


def _education_and_experience() -> list[DirectoryField]:
    studied, worked = 'education_records', 'experience_records'
    education = [
        ('highest_qualification', 'Highest Qualification', from_profile('highest_qualification')),
        ('institution', 'Institution', from_profile('institution')), ('specialization', 'Specialization', from_profile('specialization')),
        ('year_of_passing', 'Year of Passing', from_profile('year_of_passing')),
        ('all_qualifications', 'All Qualifications', from_records(studied, 'level', lambda r: r.display_label())),
        ('all_institutions', 'All Institutions', from_records(studied, 'institution', lambda r: r.institution)),
        ('all_specializations', 'All Specializations', from_records(studied, 'specialization', lambda r: r.specialization)),
        ('all_scores', 'All Marks / Grades', from_records(studied, 'percentage', lambda r: r.percentage)),
        ('all_education_start_dates', 'All Education Start Dates', from_records(studied, 'start_date', lambda r: _day(r.start_date))),
        ('all_education_end_dates', 'All Education End Dates', from_records(studied, 'end_date', lambda r: _day(r.end_date))),
    ]
    experience = [
        ('total_experience_years', 'Total Experience (Years)', from_profile('total_experience_years')),
        ('previous_employer', 'Previous Employer', from_profile('previous_employer')),
        ('previous_designation', 'Previous Designation', from_profile('previous_designation')),
        ('leaving_reason', 'Reason for Leaving', from_profile('leaving_reason')),
        ('all_employers', 'All Previous Employers', from_records(worked, 'employer_name', lambda r: r.employer_name)),
        ('all_previous_designations', 'All Previous Designations', from_records(worked, 'designation', lambda r: r.designation)),
        ('all_previous_types', 'All Previous Employment Types', from_records(worked, 'employment_type', lambda r: r.get_employment_type_display())),
        ('all_experience_start_dates', 'All Employment Start Dates', from_records(worked, 'start_date', lambda r: _day(r.start_date))),
        ('all_experience_end_dates', 'All Employment End Dates', from_records(worked, 'end_date', lambda r: _day(r.end_date))),
        ('all_responsibilities', 'All Responsibilities', from_records(worked, 'responsibilities', lambda r: r.responsibilities)),
        ('all_leaving_reasons', 'All Reasons for Leaving', from_records(worked, 'reason_for_leaving', lambda r: r.reason_for_leaving)),
    ]
    return fields_of(EDUCATION, RECORDS, education) + fields_of(EXPERIENCE, RECORDS, experience)


def _statutory_and_bank() -> list[DirectoryField]:
    covered = [
        ('pf_covered', 'PF Covered', from_profile('pf_covered')), ('esi_covered', 'ESI Covered', from_profile('esi_covered')),
        ('is_international_worker', 'International Worker', from_profile('is_international_worker')),
        ('international_worker_country', 'International Worker Country', from_profile('international_worker_country')),
    ]
    numbers = [
        ('pan_number', 'PAN Number', from_profile('pan_number')), ('aadhaar_number', 'Aadhaar Number', from_profile('aadhaar_number')),
        ('name_as_per_aadhar', 'Name as per Aadhaar', from_profile('name_as_per_aadhar')), ('uan_number', 'UAN', from_profile('uan_number')),
        ('pf_number', 'PF Number', from_profile('pf_number')), ('esi_number', 'ESI Number', from_profile('esi_number')),
        ('passport_number', 'Passport Number', from_profile('passport_number')),
        ('passport_issue_date', 'Passport Issue Date', from_profile('passport_issue_date')),
        ('passport_expiry', 'Passport Expiry Date', from_profile('passport_expiry')),
        ('passport_place_of_issue', 'Passport Place of Issue', from_profile('passport_place_of_issue')),
        ('passport_country_of_issue', 'Passport Country of Issue', from_profile('passport_country_of_issue')),
        ('is_disabled', 'Specially Abled', from_profile('is_disabled')), ('disability_type', 'Disability Type', from_profile_choice('disability_type')),
        ('disability_percentage', 'Disability Percentage', from_profile('disability_percentage')),
    ]
    certificate = DirectoryField(
        'disability_certificate_number', 'Disability Certificate Number', STATUTORY, from_profile('disability_certificate_number'), SENSITIVE, is_masked=True)
    bank = [
        ('account_holder_name', 'Account Holder Name', from_profile('account_holder_name')), ('bank_name', 'Bank Name', from_profile('bank_name')),
        ('bank_branch_name', 'Bank Branch', from_profile('bank_branch_name')), ('account_type', 'Account Type', from_profile_choice('account_type')),
    ]
    bank_numbers = [('account_number', 'Bank Account Number', from_profile('account_number')), ('ifsc_code', 'IFSC Code', from_profile('ifsc_code'))]
    return (
        fields_of(STATUTORY, RECORDS, covered) + fields_of(STATUTORY, SENSITIVE, numbers) + [certificate]
        + fields_of(BANK, RECORDS, bank) + fields_of(BANK, SENSITIVE, bank_numbers)
    )


def _pay() -> list[DirectoryField]:
    return fields_of(SALARY, PAYROLL, [
        ('annual_ctc', 'Annual CTC', _salary('annual_ctc', _money(), NUMBER)),
        ('monthly_ctc', 'Monthly CTC', _computed(_monthly_ctc, computed.current_salary('annual_ctc', _money(), divide_by=12), NUMBER)),
        ('annual_variable_pay', 'Annual Variable Pay', _salary('annual_variable_pay', _money(), NUMBER)),
        ('salary_structure', 'Salary Structure', _computed(
            lambda r: r.salary.salary_structure.name if r.salary and r.salary.salary_structure_id else None, _salary('salary_structure__name').expression)),
        ('salary_effective_from', 'Salary Effective From', _salary('effective_from', DateField(), DATE)),
        ('pay_scale_group', 'Pay Scale Group', _salary('pay_scale_group')), ('pay_scale_level', 'Pay Scale Level', _salary('pay_scale_level')),
        ('pay_group', 'Pay Group', from_user_choice('pay_group')), ('payment_method', 'Payment Method', from_user_choice('payment_method')),
    ])


# ── The full list, and what one viewer may use ─────────────────────────────────

def directory_fields() -> list[DirectoryField]:
    """Every field, in category order."""
    fields = (_basic_and_job() + _status() + _contact_and_personal() + _education_and_experience() + _statutory_and_bank()
              + _pay() + configured_fields())
    order = {key: index for index, (key, _) in enumerate(CATEGORIES)}
    return sorted(fields, key=lambda item: order[item.category])


def held_permissions(viewer: User) -> frozenset[str]:
    """Which of the field permissions the viewer holds."""
    return frozenset(code for code in (SENSITIVE, PAYROLL, RECORDS) if has_perm(viewer, code))


def permitted_fields(viewer: User) -> dict[str, DirectoryField]:
    """The fields the viewer may see, filter, sort by and export, by key."""
    held = held_permissions(viewer)
    return {item.key: item for item in directory_fields() if item.permission is None or item.permission in held}


def catalogue_for(viewer: User) -> list[dict]:
    """The categories and fields for the export dialog; is_locked marks what this viewer may not export."""
    held = held_permissions(viewer)
    fields = directory_fields()
    return [{
        'key': category, 'label': label,
        'fields': [{
            'key': item.key, 'label': item.label, 'is_default': item.key in DEFAULT_KEYS,
            'is_sensitive': item.permission is not None, 'is_locked': item.permission is not None and item.permission not in held,
        } for item in fields if item.category == category],
    } for category, label in CATEGORIES]
