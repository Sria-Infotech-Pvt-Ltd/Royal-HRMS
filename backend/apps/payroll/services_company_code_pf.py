"""Company code PF override: what is in force, with each value's source; saving a dated revision; resetting.

A save never edits history: it records a revision dated `effective_from` (replacing only a revision with that same date)
and audits the before / after values with the reason. Payroll already released is never recalculated, so a date on or
before the last released payroll is refused. Unreleased draft payslips of the company code are marked outdated.
"""
from datetime import date

from django.db import transaction

from apps.accounts.models import AuditLog
from apps.payroll.models import BranchPayrollConfig, BranchPayrollConfigRevision, PayrollSettings
from apps.payroll.services_payroll_outdated import mark_branch_payslips_outdated
from apps.payroll.services_pf_config import (
    APPLICABILITY_EXEMPT, APPLICABILITY_INHERIT, OVERRIDE_KEYS, SOURCE_COMPANY, SOURCE_SYSTEM, override_in_force,
    override_is_exceptional, resolve_pf_settings, validate_override,
)
from apps.payroll.services_pf_rules import rule_on
from apps.payroll.services_salary_structure import last_released_payroll_end

EMPTY_OVERRIDE = {
    'pf_applicability': APPLICABILITY_INHERIT, 'pf_employee_rate': None, 'pf_employer_rate': None,
    'pf_contribution_basis': '', 'pf_wage_ceiling': None, 'employer_pf_in_ctc': None,
}


class OverrideRefused(Exception):
    def __init__(self, message: str, errors: dict | None = None, http_status: int = 400):
        super().__init__(message)
        self.errors = errors or {}
        self.http_status = http_status


def clean_override(data: dict) -> dict:
    """The six override fields from a request body; '' / missing -> inherit."""
    cleaned = dict(EMPTY_OVERRIDE)
    for key in OVERRIDE_KEYS:
        if key not in data:
            continue
        value = data.get(key)
        if key == 'employer_pf_in_ctc':
            cleaned[key] = value if isinstance(value, bool) else None
        elif key in ('pf_applicability', 'pf_contribution_basis'):
            cleaned[key] = value if isinstance(value, str) and value else EMPTY_OVERRIDE[key]
        else:
            cleaned[key] = None if value in (None, '') else str(value).strip()
    if cleaned['pf_applicability'] == APPLICABILITY_EXEMPT:
        for key in ('pf_employee_rate', 'pf_employer_rate', 'pf_contribution_basis', 'pf_wage_ceiling'):
            cleaned[key] = EMPTY_OVERRIDE[key]
    return cleaned


def effective_configuration(branch, as_of: date | None = None) -> dict:
    """What the company code's payroll uses on `as_of` (today by default), field by field with its source."""
    as_of = as_of or date.today()
    config = BranchPayrollConfig.objects.filter(branch=branch).prefetch_related('revisions').first()
    payroll_settings = PayrollSettings.objects.first()
    settings, in_ctc, meta = resolve_pf_settings(branch_config=config, payroll_settings=payroll_settings, as_of=as_of)
    rule = rule_on(as_of)
    sources = settings.sources
    override, revision = override_in_force(config, as_of)
    return {
        'branch': {'id': str(branch.pk), 'name': branch.branch_name, 'state': getattr(branch.state, 'name', '')},
        'config_id': str(config.pk) if config else None,
        'salary_structure': str(config.salary_structure_id) if config and config.salary_structure_id else None,
        'as_of': as_of.isoformat(),
        'override': {**EMPTY_OVERRIDE, **override},
        'override_effective_from': _iso(_in_force_since(config, revision)),
        'override_reason': revision.reason if revision else (config.override_reason if config else ''),
        'effective': {
            'applicable': _field(settings.applicable, sources['applicable']),
            'employee_rate': _field(str(settings.employee_rate), sources['employee_rate']),
            'employer_rate': _field(str(settings.employer_rate), sources['employer_rate']),
            'contribution_basis': _field(settings.contribution_basis, sources['contribution_basis']),
            'higher_wage_ceiling': _field(_text(settings.higher_wage_ceiling), sources['contribution_basis']),
            'wage_ceiling': _field(str(rule.wage_ceiling), SOURCE_SYSTEM),
            'pension_wage_ceiling': _field(str(rule.pension_wage_ceiling), SOURCE_SYSTEM),
            'eps_rate': _field(str(settings.eps_rate), sources['eps_rate']),
            'edli_rate': _field(str(settings.edli_rate), sources['edli_rate']),
            'admin_rate': _field(str(settings.admin_rate), sources['admin_rate']),
            'employer_pf_in_ctc': _field(in_ctc, sources['employer_pf_in_ctc']),
        },
        'statutory_rule': meta['statutory_rule'],
        'scheduled': _revisions(config, after=as_of),
        'history': _revisions(config),
        'last_released_payroll_end': _iso(last_released_payroll_end()),
    }


def _in_force_since(config, revision):
    """When the values in force started. An override moved to an earlier date is saved as an earlier revision with the
    same values, so the run of identical revisions ending with the one in force starts at the moved date."""
    if revision is None:
        return None
    start = revision
    earlier = sorted((row for row in config.revisions.all() if row.effective_from < revision.effective_from),
                     key=lambda row: (row.effective_from, row.created_at), reverse=True)
    for row in earlier:
        if {**EMPTY_OVERRIDE, **(row.pf_settings or {})} != {**EMPTY_OVERRIDE, **(start.pf_settings or {})}:
            break
        start = row
    return start.effective_from


def _field(value, source):
    return {'value': value, 'source': source}


def _text(value):
    return None if value is None else str(value)


def _iso(day):
    return day.isoformat() if day else None


def _revisions(config, after: date | None = None) -> list:
    if config is None:
        return []
    rows = sorted(config.revisions.all(), key=lambda item: (item.effective_from, item.created_at))
    if after is not None:
        rows = [row for row in rows if row.effective_from > after]
    return [
        {'id': str(row.pk), 'effective_from': row.effective_from.isoformat(), 'settings': row.pf_settings,
         'reason': row.reason, 'created_by': getattr(row.created_by, 'full_name', None),
         'created_at': row.created_at.isoformat()}
        for row in rows
    ]


def save_override(branch, data: dict, *, user, ip_address, can_approve_exceptions: bool):
    """Validates and records a dated override. Raises OverrideRefused with field errors."""
    values = clean_override(data)
    effective_from = _parse_date(data.get('effective_from'))
    reason = (data.get('override_reason') or '').strip()
    errors = validate_override(values, effective_from, reason)
    released = last_released_payroll_end()
    if effective_from and released and effective_from <= released:
        errors['effective_from'] = (
            f'Payroll up to {released.isoformat()} has been released and is never recalculated. '
            'Choose a date after it.'
        )
    if errors:
        raise OverrideRefused('Correct the highlighted fields.', errors)
    if override_is_exceptional(values) and not can_approve_exceptions:
        raise OverrideRefused(
            'A non-standard PF configuration must be saved by a settings administrator (compliance approval).',
            http_status=403,
        )
    return _record(branch, values, effective_from, reason, user, ip_address)


def reset_override(branch, data: dict, *, user, ip_address):
    payload = {**EMPTY_OVERRIDE, 'effective_from': data.get('effective_from'),
               'override_reason': data.get('override_reason') or 'Reset to system defaults.'}
    return save_override(branch, payload, user=user, ip_address=ip_address, can_approve_exceptions=True)


def _parse_date(raw):
    if isinstance(raw, date):
        return raw
    try:
        return date.fromisoformat(str(raw)) if raw else None
    except ValueError:
        return None


@transaction.atomic
def _record(branch, values, effective_from, reason, user, ip_address):
    config, _ = BranchPayrollConfig.objects.select_for_update().get_or_create(branch=branch)
    before, _revision = override_in_force(config, effective_from)
    BranchPayrollConfigRevision.objects.update_or_create(
        branch_config=config, effective_from=effective_from,
        defaults={'pf_settings': values, 'reason': reason, 'created_by': user},
    )
    _sync_row(config)
    AuditLog.objects.create(
        user=user, action='company_code_pf_override_saved', module='payroll', object_id=str(config.pk),
        changes={'branch': branch.branch_name, 'effective_from': effective_from.isoformat(), 'reason': reason,
                 'from': {**EMPTY_OVERRIDE, **before}, 'to': values},
        ip_address=ip_address or None, branch=branch.branch_name,
    )
    mark_branch_payslips_outdated(branch.branch_name, 'The company code PF configuration changed.')
    return config


def _sync_row(config) -> None:
    """The row mirrors the revision in force today (older readers and the admin list read it)."""
    override, revision = override_in_force(config, date.today())
    override = {**EMPTY_OVERRIDE, **override}
    config.pf_applicability = override['pf_applicability'] or APPLICABILITY_INHERIT
    config.pf_applicable = config.pf_applicability != APPLICABILITY_EXEMPT
    config.pf_employee_rate = override['pf_employee_rate']
    config.pf_employer_rate = override['pf_employer_rate']
    config.pf_contribution_basis = override['pf_contribution_basis'] or ''
    config.pf_wage_ceiling = override['pf_wage_ceiling']
    config.employer_pf_in_ctc = override['employer_pf_in_ctc']
    config.pf_effective_from = revision.effective_from if revision else None
    config.override_reason = revision.reason if revision else ''
    config.save()


__all__ = ['OverrideRefused', 'effective_configuration', 'save_override', 'reset_override', 'SOURCE_COMPANY']
