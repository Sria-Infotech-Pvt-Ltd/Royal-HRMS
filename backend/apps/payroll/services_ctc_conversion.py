"""
CTC conversion: turn each employee's current CTC configuration (today's salary setup) into a DRAFT salary structure assignment
on a chosen new-engine structure, with a review report. Nothing is submitted: payroll admins review the report and submit the
assignments they agree with (Payroll setup > Assignments).

For each active employee whose latest CTC config is in force:
  * a draft assignment: same from-date, annual CTC, base = annual CTC / 12 (variable 0). Employees who already have a draft or
    submitted assignment made in Payroll setup are skipped, so running it again does not duplicate anything.
  * old breakdown: the current engine's monthly breakdown for that CTC (estimate_salary_breakdown, the same numbers the
    salary preview shows);
  * new breakdown: the new engine's full-month calculation of the chosen structure with that base;
  * per mapped component and for gross / deductions / net: old, new, difference, flagged above the shadow tolerance.
"""
from __future__ import annotations

from dataclasses import replace
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.payroll.models import EmployeeSalaryConfig, StatutoryConfig
from apps.payroll.models_compensation import EmployeeCompensation
from apps.payroll.services_estimate import estimate_salary_breakdown
from apps.payroll.services_salary_masters import MastersError, audit
from apps.payroll.services_salary_slip import structure_specs, employee_fields, payroll_settings
from apps.payroll.services_shadow_compare import compare_amounts, component_map
from apps.payroll.slip_engine import Segment, SlipCalculationError, SlipInput, calculate

FULL_MONTH = Decimal('30')
ESTIMATE_TO_LIVE = {'basic': 'basic', 'hra': 'hra', 'special_allowance': 'special_allowance', 'pf_employee': 'pf_employee',
                    'esi_employee': 'esi_employee', 'pt': 'pt_deduction', 'gross': 'gross_earnings',
                    'total_deductions': 'total_deductions', 'net_pay': 'net_pay'}


def _old_breakdown(config: EmployeeSalaryConfig) -> dict:
    branch = config.employee.branch_fk
    statutory = StatutoryConfig.objects.filter(state=branch.state).first() if branch is not None else None
    estimate = estimate_salary_breakdown(config.annual_ctc, config.salary_structure, branch, statutory,
                                         overrides=getattr(config, 'earnings_override', None) or None,
                                         basic_percent=getattr(config, 'basic_percent', None))
    return {live: estimate[key] for key, live in ESTIMATE_TO_LIVE.items() if key in estimate}


def live_style_specs(structure) -> tuple:
    """The structure's rows with "No rounding" on every prorated component, so the comparison matches live payroll, which keeps paise."""
    return tuple(replace(spec, rounding_mode='none') if spec.depends_on_payment_days else spec for spec in structure_specs(structure))


def rounding_warnings(structure) -> list:
    """Prorated components of the structure that round to the whole rupee in real slips (so real slips will differ from live by paise)."""
    return [f'{spec.abbreviation}: rounds to {spec.rounding_step} but is prorated; live payroll keeps paise. Set its rounding to "No rounding".'
            for spec in structure_specs(structure) if spec.depends_on_payment_days and spec.rounding_mode != 'none']


def _new_breakdown(employee: User, structure, base: Decimal, on_date) -> dict:
    settings = payroll_settings()
    slip_input = SlipInput(
        employee_code=employee.employee_id, total_working_days=FULL_MONTH, employee_fields=employee_fields(employee, on_date),
        segments=(Segment(start=on_date, end=on_date, base=base, variable=Decimal('0'), payment_days=FULL_MONTH, rows=live_style_specs(structure)),),
        rounding=settings.formula_rounding, net_pay_rounding='none',
    )
    result = calculate(slip_input)
    amounts = {line.abbreviation: line.amount for line in result.lines}
    amounts.update({'gross_pay': result.gross_pay, 'total_deduction': result.total_deduction, 'net_pay': result.net_pay})
    return amounts


def _latest_configs(on_date):
    latest = {}
    for config in EmployeeSalaryConfig.objects.filter(effective_from__lte=on_date, employee__is_active=True).select_related(
            'employee', 'employee__branch_fk', 'salary_structure').order_by('employee_id', 'effective_from', 'created_at'):
        latest[config.employee_id] = config
    return list(latest.values())


@transaction.atomic
def convert_ctc_configs(structure, user, on_date=None) -> dict:
    if structure.status != structure.STATUS_PUBLISHED:
        raise MastersError('Choose a submitted salary structure.')
    on_date = on_date or timezone.localdate()
    mapping, tolerance = component_map(), payroll_settings().shadow_tolerance
    already = set(EmployeeCompensation.objects.filter(submitted_at__isnull=False).values_list('employee_id', flat=True)) | set(
        EmployeeCompensation.objects.filter(status=EmployeeCompensation.STATUS_DRAFT).values_list('employee_id', flat=True))
    report = {'structure': structure.code, 'tolerance': tolerance, 'employees': [], 'skipped': [], 'rounding_warnings': rounding_warnings(structure)}
    for config in sorted(_latest_configs(on_date), key=lambda c: c.employee.employee_id or ''):
        code = config.employee.employee_id or str(config.employee_id)
        if config.employee_id in already:
            report['skipped'].append({'employee_code': code, 'reason': 'Already has an assignment made in Payroll setup.'})
            continue
        base = (config.annual_ctc / 12).quantize(Decimal('0.01'))
        entry = {'employee_code': code, 'annual_ctc': config.annual_ctc, 'from_date': config.effective_from, 'base': base, 'rows': [], 'error': ''}
        try:
            entry['rows'] = compare_amounts(code, _old_breakdown(config), _new_breakdown(config.employee, structure, base, on_date), mapping, tolerance)
        except SlipCalculationError as exc:
            entry['error'] = '; '.join(exc.problems)
        assignment = EmployeeCompensation.objects.create(
            employee=config.employee, pay_structure=structure, annual_ctc=config.annual_ctc, base=base, effective_from=config.effective_from,
            status=EmployeeCompensation.STATUS_DRAFT, reason='ctc_conversion', reason_note=f'Converted from CTC config {config.pk}',
        )
        entry['assignment_id'], entry['mismatches'] = str(assignment.pk), sum(1 for row in entry['rows'] if row['flagged'])
        report['employees'].append(entry)
    audit(user, 'ctc_configs_converted', structure, {'drafts': len(report['employees']), 'skipped': len(report['skipped'])})
    return report
