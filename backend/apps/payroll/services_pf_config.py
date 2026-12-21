"""The PF configuration in effect for an employee on a date, and where each value comes from.

Layers, lowest first: the system statutory default (12% / 12%, statutory capped wages, the ceiling in force on the date),
the company (PayrollSettings: EPS rate, EDLI and admin rates, whether employer PF is part of CTC), the company code
override in force on the date (BranchPayrollConfigRevision) and the authorized employee setting (EmployeePFSettings, or
the profile's "not covered under PF"). An empty override value inherits the layer below; it never means zero or no.
"""
from datetime import date
from decimal import Decimal, InvalidOperation

from apps.payroll.services_pf_calculation import (
    BASIS_HIGHER_WAGES, BASIS_STATUTORY, EPS_ELIGIBLE, EXCLUDED_EMPLOYEE, MEMBER, PfSettings,
)
from apps.payroll.services_pf_rules import ALLOWED_PF_RATES, STANDARD_PF_RATE, rule_on

SOURCE_SYSTEM = 'system_default'
SOURCE_COMPANY = 'company'
SOURCE_COMPANY_CODE = 'company_code'
SOURCE_EMPLOYEE = 'employee'

OVERRIDE_KEYS = (
    'pf_applicability', 'pf_employee_rate', 'pf_employer_rate', 'pf_contribution_basis', 'pf_wage_ceiling',
    'employer_pf_in_ctc',
)
APPLICABILITY_INHERIT = 'inherit'
APPLICABILITY_APPLICABLE = 'applicable'
APPLICABILITY_EXEMPT = 'exempt'


def _decimal(value):
    if value in (None, ''):
        return None
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def row_override(branch_config) -> dict:
    """The override stored on the company code row itself (a row saved before revisions existed)."""
    return {
        'pf_applicability': branch_config.pf_applicability or (
            APPLICABILITY_INHERIT if branch_config.pf_applicable else APPLICABILITY_EXEMPT
        ),
        'pf_employee_rate': _text(branch_config.pf_employee_rate),
        'pf_employer_rate': _text(branch_config.pf_employer_rate),
        'pf_contribution_basis': branch_config.pf_contribution_basis or '',
        'pf_wage_ceiling': _text(branch_config.pf_wage_ceiling),
        'employer_pf_in_ctc': branch_config.employer_pf_in_ctc,
    }


def _text(value):
    return None if value is None else str(value)


def override_in_force(branch_config, as_of: date):
    """(override dict, revision) in force on `as_of`; ({}, None) when the company code has no override then."""
    if branch_config is None:
        return {}, None
    revisions = list(branch_config.revisions.all())
    if not revisions:
        return row_override(branch_config), None
    in_force = [revision for revision in revisions if revision.effective_from <= as_of]
    if not in_force:
        return {}, None
    revision = max(in_force, key=lambda item: (item.effective_from, item.created_at))
    return dict(revision.pf_settings or {}), revision


def resolve_pf_settings(*, branch_config, payroll_settings, as_of: date, employee=None, employee_settings=None):
    """(PfSettings, employer_pf_in_ctc, meta) for one employee on `as_of` (the last day of the payroll period)."""
    override, revision = override_in_force(branch_config, as_of)
    sources = {}
    settings = PfSettings()

    applicability = override.get('pf_applicability') or APPLICABILITY_INHERIT
    settings.applicable = applicability != APPLICABILITY_EXEMPT
    sources['applicable'] = SOURCE_SYSTEM if applicability == APPLICABILITY_INHERIT else SOURCE_COMPANY_CODE
    if not settings.applicable:
        settings.exemption_reason = (
            'This company code is set as a legally exempt establishment'
            + (f': {revision.reason}' if revision is not None and revision.reason else '.')
        )

    for key, attr in (('pf_employee_rate', 'employee_rate'), ('pf_employer_rate', 'employer_rate')):
        value = _decimal(override.get(key))
        setattr(settings, attr, value if value is not None else STANDARD_PF_RATE)
        sources[attr] = SOURCE_COMPANY_CODE if value is not None else SOURCE_SYSTEM

    _apply_company(settings, sources, payroll_settings)
    _apply_basis(settings, sources, override, employee_settings)
    _apply_employee(settings, sources, employee, employee_settings)
    settings.sources = sources

    in_ctc = override.get('employer_pf_in_ctc')
    if in_ctc is None:
        in_ctc = payroll_settings.ctc_includes_employer_pf if payroll_settings is not None else True
        sources['employer_pf_in_ctc'] = SOURCE_COMPANY
    else:
        sources['employer_pf_in_ctc'] = SOURCE_COMPANY_CODE
    meta = {
        'revision_id': str(revision.pk) if revision is not None else None,
        'override_effective_from': revision.effective_from.isoformat() if revision is not None else None,
        'statutory_rule': rule_on(as_of).as_dict(),
    }
    return settings, bool(in_ctc), meta


def _apply_company(settings, sources, payroll_settings):
    if payroll_settings is None:
        for attr in ('eps_rate', 'edli_rate', 'admin_rate'):
            sources[attr] = SOURCE_SYSTEM
        return
    settings.eps_rate = Decimal(str(payroll_settings.eps_rate))
    settings.edli_rate = Decimal(str(payroll_settings.edli_rate))
    settings.admin_rate = Decimal(str(payroll_settings.epf_admin_rate))
    for attr in ('eps_rate', 'edli_rate', 'admin_rate'):
        sources[attr] = SOURCE_COMPANY


def _apply_basis(settings, sources, override, employee_settings):
    employee_basis = getattr(employee_settings, 'contribution_basis', '') or ''
    code_basis = override.get('pf_contribution_basis') or ''
    if employee_basis:
        settings.contribution_basis = employee_basis
        settings.higher_wage_ceiling = getattr(employee_settings, 'higher_wage_ceiling', None)
        sources['contribution_basis'] = SOURCE_EMPLOYEE
    elif code_basis:
        settings.contribution_basis = code_basis
        settings.higher_wage_ceiling = _decimal(override.get('pf_wage_ceiling'))
        sources['contribution_basis'] = SOURCE_COMPANY_CODE
    else:
        settings.contribution_basis = BASIS_STATUTORY
        sources['contribution_basis'] = SOURCE_SYSTEM
    if settings.contribution_basis != BASIS_HIGHER_WAGES:
        settings.higher_wage_ceiling = None


def _apply_employee(settings, sources, employee, employee_settings):
    if employee is not None:
        settings.date_of_joining = getattr(employee, 'date_of_joining', None)
        profile = getattr(employee, 'profile', None) if _has_profile(employee) else None
        settings.date_of_birth = getattr(profile, 'date_of_birth', None) if profile is not None else None
    else:
        profile = None
    if employee_settings is not None:
        settings.membership = employee_settings.pf_membership
        settings.eps_status = employee_settings.eps_status
        settings.eps_on_higher_wages = employee_settings.eps_on_higher_wages
        settings.vpf_rate = employee_settings.vpf_rate or Decimal('0')
        sources.update(membership=SOURCE_EMPLOYEE, eps_status=SOURCE_EMPLOYEE, vpf_rate=SOURCE_EMPLOYEE)
        return
    if profile is not None and getattr(profile, 'pf_covered', True) is False:
        settings.membership = EXCLUDED_EMPLOYEE
        sources['membership'] = SOURCE_EMPLOYEE
    else:
        settings.membership = MEMBER
        sources['membership'] = SOURCE_SYSTEM
    settings.eps_status = EPS_ELIGIBLE
    sources['eps_status'] = SOURCE_SYSTEM


def _has_profile(employee) -> bool:
    try:
        return employee.profile is not None
    except Exception:  # RelatedObjectDoesNotExist: an employee without a profile row
        return False


# ── Validating a company code override before it is saved ────────────────

def override_is_exceptional(values: dict) -> bool:
    """A configuration that departs from the statutory standard: it needs a reason and a settings administrator."""
    if values.get('pf_applicability') == APPLICABILITY_EXEMPT:
        return True
    for key in ('pf_employee_rate', 'pf_employer_rate'):
        rate = _decimal(values.get(key))
        if rate is not None and rate != STANDARD_PF_RATE:
            return True
    return values.get('pf_contribution_basis') == BASIS_HIGHER_WAGES or _decimal(values.get('pf_wage_ceiling')) is not None


def validate_override(values: dict, effective_from: date | None, reason: str) -> dict:
    """Field errors for a company code override (empty dict when valid). Values are the cleaned override fields."""
    errors = {}
    if effective_from is None:
        errors['effective_from'] = 'Choose the date this configuration takes effect.'
    if values.get('pf_applicability', APPLICABILITY_INHERIT) not in (
        APPLICABILITY_INHERIT, APPLICABILITY_APPLICABLE, APPLICABILITY_EXEMPT,
    ):
        errors['pf_applicability'] = 'Choose Use system default, Applicable or Legally exempt.'
    for key, label in (('pf_employee_rate', 'Employee PF rate'), ('pf_employer_rate', 'Employer PF rate')):
        raw = values.get(key)
        rate = _decimal(raw)
        if raw not in (None, '') and rate is None:
            errors[key] = f'{label} must be a number.'
        elif rate is not None and rate not in ALLOWED_PF_RATES:
            errors[key] = (
                f'{label} must be 12% (standard) or 10% (an establishment notified for the reduced rate). '
                'Use VPF for an employee contributing more.'
            )
    rates = [_decimal(values.get(key)) for key in ('pf_employee_rate', 'pf_employer_rate')]
    if all(rate is not None for rate in rates) and rates[0] != rates[1] and not errors:
        errors['pf_employer_rate'] = 'The employer rate must equal the employee rate.'
    errors.update(_validate_basis(values, effective_from))
    if override_is_exceptional(values) and not (reason or '').strip():
        errors['override_reason'] = 'Give the reason and the approval reference for this non-standard configuration.'
    return errors


def _validate_basis(values: dict, effective_from) -> dict:
    basis = values.get('pf_contribution_basis') or ''
    if basis not in ('', BASIS_STATUTORY, BASIS_HIGHER_WAGES):
        return {'pf_contribution_basis': 'Choose statutory capped wages or approved higher wages.'}
    raw = values.get('pf_wage_ceiling')
    ceiling = _decimal(raw)
    if raw in (None, ''):
        return {}
    if ceiling is None:
        return {'pf_wage_ceiling': 'Wage ceiling must be a number.'}
    if basis != BASIS_HIGHER_WAGES:
        return {'pf_wage_ceiling': (
            'The statutory wage ceiling cannot be overridden. Choose "Approved higher wages" to cap contributions '
            'on higher wages.'
        )}
    statutory = rule_on(effective_from or date.today()).wage_ceiling
    if ceiling < statutory:
        return {'pf_wage_ceiling': f'A higher-wage cap cannot be below the statutory ceiling of {statutory}.'}
    return {}
