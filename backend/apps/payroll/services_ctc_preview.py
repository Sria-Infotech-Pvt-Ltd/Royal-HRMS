"""CTC breakdown preview (Update CTC modal, Hire wizard): the payroll engine itself (services_engine_inputs and
services_payroll_engine) run for one full month of the effective date, so a preview and the payroll run cannot disagree.
Nothing is saved.

Monthly amounts are the engine's. An earning's annual amount comes straight from its rule, so 50% of a 1,00,000 CTC is
50,000.00 and not twelve times the rounded 4,166.67; contributions and deductions are monthly x 12, as they are paid. Variable
pay is shown only as an annual figure (it is never spread into monthly pay)."""
from datetime import date
from decimal import Decimal
from types import SimpleNamespace

from apps.payroll.services_ctc_breakdown import to_paise, unrounded_earnings
from apps.payroll.services_engine_inputs import build_engine_inputs, month_bounds
from apps.payroll.services_payroll_engine import PeriodExtras, calculate_payslip
from apps.payroll.services_salary_structure import (
    effective_components, incomplete_structure_reason, leaves_ctc_unpaid,
)

ZERO = Decimal('0')
TWELVE = Decimal('12')
# The most a year of rounding to paise can add up to. A larger difference is real, and monthly x 12 is then shown.
YEARLY_ROUNDING = Decimal('0.50')


class PreviewRefused(Exception):
    """The preview cannot be calculated; the message says what to fix."""


def _structure_for(structure, branch_config):
    from apps.payroll.models import SalaryStructure

    if structure is not None:
        return structure, 'selected'
    if branch_config is not None and branch_config.salary_structure_id:
        return branch_config.salary_structure, 'company_code'
    default = SalaryStructure.objects.filter(is_default=True, is_active=True).first()
    if default is None:
        raise PreviewRefused('No salary structure: choose one, or set a default structure in Payroll Configuration.')
    return default, 'default'


def _tax_declaration(employee, period_start):
    if employee is None:
        return None
    from apps.payroll.models import EmployeeTaxDeclaration

    fy_start = period_start.year if period_start.month >= 4 else period_start.year - 1
    return EmployeeTaxDeclaration.objects.filter(employee=employee, financial_year_start=fy_start).first()


def _configuration(branch, employee):
    from apps.payroll.models import BranchPayrollConfig, EmployeePFSettings, PayrollSettings, StatutoryConfig

    branch_config = (
        BranchPayrollConfig.objects.select_related('salary_structure').prefetch_related('revisions')
        .filter(branch=branch).first() if branch is not None else None
    )
    statutory = (
        StatutoryConfig.objects.select_related('state').filter(state_id=branch.state_id).first()
        if branch is not None and branch.state_id else None
    )
    employee_pf = EmployeePFSettings.objects.filter(employee=employee).first() if employee is not None else None
    return branch_config, statutory, PayrollSettings.objects.first(), employee_pf


def preview_ctc(*, annual_ctc, annual_variable_pay=ZERO, structure=None, branch=None, employee=None,
                as_of: date | None = None, overrides=None) -> dict:
    annual_ctc = Decimal(str(annual_ctc))
    annual_variable_pay = Decimal(str(annual_variable_pay or 0))
    if annual_ctc <= 0:
        raise PreviewRefused('Annual CTC must be greater than zero.')
    if annual_variable_pay < 0 or annual_variable_pay > annual_ctc:
        raise PreviewRefused('Annual variable pay must be between zero and the annual CTC.')
    period_start, period_end = month_bounds(as_of or date.today())
    branch_config, statutory, payroll_settings, employee_pf = _configuration(branch, employee)
    structure, structure_source = _structure_for(structure, branch_config)
    components = effective_components(structure, period_start)
    if not components:
        raise PreviewRefused(f'{structure.name} has no salary components in effect on {period_start.isoformat()}.')
    salary = SimpleNamespace(
        annual_ctc=annual_ctc, annual_variable_pay=annual_variable_pay, earnings_override=overrides or {},
        effective_from=period_start,
    )
    inputs, meta = build_engine_inputs(
        salary_config=salary, components=components, branch_config=branch_config, statutory=statutory,
        payroll_settings=payroll_settings, period_start=period_start, period_end=period_end,
        employed_start=period_start, employed_end=period_end, employee=employee, employee_pf_settings=employee_pf,
        is_metro=bool(branch is not None and branch.is_metro),
        total_working_days=getattr(payroll_settings, 'default_working_days_per_month', 26) or 26,
    )
    declaration = _tax_declaration(employee, period_start)
    extras = PeriodExtras(
        cycle_month=period_start.month, tax_regime=declaration.tax_regime if declaration else 'new',
        declared_investments=declaration.declared_investments if declaration else None,
        has_tax_declaration=declaration is not None, pf_meta=meta,
    )
    slip = calculate_payslip(inputs, extras, structure=structure, annual_ctc=annual_ctc)
    incomplete = incomplete_structure_reason(structure, period_start)
    if incomplete and leaves_ctc_unpaid(slip):
        raise PreviewRefused(f'{incomplete}.')
    return _response(slip, inputs, components, structure, structure_source, declaration is not None)


def _row(key, label, monthly, **extra) -> dict:
    monthly = to_paise(Decimal(str(monthly)))
    return {'key': key, 'label': label, 'monthly': monthly, 'annual': to_paise(monthly * TWELVE), **extra}


def _annual_earning(unrounded: Decimal | None, monthly: Decimal) -> Decimal:
    by_month = to_paise(Decimal(str(monthly))) * TWELVE
    if unrounded is None or abs(unrounded * TWELVE - by_month) > YEARLY_ROUNDING:
        return to_paise(by_month)
    return to_paise(unrounded * TWELVE)


def _earnings(slip, components, unrounded) -> list[dict]:
    named = {'basic': slip['basic'], 'hra': slip['hra'], 'special allowance': slip['special_allowance']}
    rows = []
    for component in sorted(components, key=lambda c: c.order):
        if component.component_type == 'deduction':
            continue
        key = component.name.strip().casefold()
        amount = named.get(key, slip['other_earnings'].get(component.name, 0))
        rows.append(_row(str(component.id), component.name, amount, taxable=component.is_taxable,
                         annual=_annual_earning(unrounded.get(component.name), amount),
                         calculation_type=component.calculation_type, code=getattr(component, 'code', '') or ''))
    return rows


def _employer_rows(slip, policy) -> list[dict]:
    return [
        _row('pf_eps', 'Employer pension (EPS)', slip['pf_eps_employer'], included_in_ctc=policy.employer_pf),
        _row('pf_epf', 'Employer PF (EPF)', slip['pf_epf_employer'], included_in_ctc=policy.employer_pf),
        _row('edli', 'EDLI', slip['edli_employer'], included_in_ctc=policy.edli_admin),
        _row('pf_admin', 'PF admin charges', slip['pf_admin_employer'], included_in_ctc=policy.edli_admin),
        _row('esi', 'Employer ESI', slip['esi_employer'], included_in_ctc=policy.employer_esi),
        _row('lwf', 'Employer LWF', slip['lwf_employer'], included_in_ctc=False),
        _row('gratuity', 'Gratuity provision', slip['gratuity_provision'], included_in_ctc=policy.gratuity),
    ]


def _deduction_rows(slip) -> list[dict]:
    rows = [
        _row('pf', 'Employee PF', slip['pf_employee']),
        _row('vpf', 'Voluntary PF (VPF)', slip['vpf_employee']),
        _row('esi', 'Employee ESI', slip['esi_employee']),
        _row('pt', 'Professional tax', slip['pt_deduction']),
        _row('lwf', 'Employee LWF', slip['lwf_employee']),
        _row('tds', 'Income tax (TDS, estimated)', slip['income_tax'], estimated=True),
    ]
    rows += [_row(f'structure:{name}', name, amount) for name, amount in slip['other_deductions'].items()]
    return rows


def _summary(slip, inputs, included, has_declaration, earnings=()) -> dict:
    monthly_fixed = to_paise(inputs.monthly_fixed_ctc)
    deductions = slip['total_deductions']
    rounding = sum((row['annual'] - row['monthly'] * TWELVE for row in earnings), ZERO)   # so the totals add up to the rows
    return {
        'annual_ctc': to_paise(inputs.annual_ctc), 'annual_variable_pay': to_paise(inputs.annual_variable_pay),
        'monthly_ctc': to_paise(inputs.monthly_ctc), 'monthly_fixed_ctc': monthly_fixed,
        'annual_fixed_ctc': to_paise(inputs.annual_ctc - inputs.annual_variable_pay),
        'gross_monthly': slip['gross_earnings'], 'gross_annual': to_paise(slip['gross_earnings'] * TWELVE + rounding),
        'employee_deductions_monthly': deductions, 'employee_deductions_annual': to_paise(deductions * TWELVE),
        'employer_contributions_monthly': slip['employer_contributions_total'],
        'employer_contributions_annual': to_paise(slip['employer_contributions_total'] * TWELVE),
        'included_employer_contributions_monthly': to_paise(included),
        'net_monthly': slip['net_pay'], 'net_annual': to_paise(slip['net_pay'] * TWELVE + rounding),
        'net_is_estimated': not has_declaration,
    }


def _response(slip, inputs, components, structure, structure_source, has_declaration) -> dict:
    details = slip['calculation_details']
    included = Decimal(details['ctc']['included_employer_contributions'])
    earnings = _earnings(slip, components, unrounded_earnings(inputs))
    return {
        'calculation_version': slip['calculation_version'],
        'period': details['period'],
        'structure': {'id': str(structure.id), 'name': structure.name, 'source': structure_source},
        'summary': _summary(slip, inputs, included, has_declaration, earnings),
        'earnings': earnings,
        'employer_contributions': _employer_rows(slip, inputs.policy),
        'employee_deductions': _deduction_rows(slip),
        'calculation_details': details,
        'issues': details['issues'],
        **_legacy_fields(slip, earnings),
    }


def _legacy_fields(slip, earnings) -> dict:
    """The flat fields the Hire wizard (BasicPayStep.tsx) reads: unchanged names and meanings. employer_pf is the EPF
    part; total_deductions and net_pay are before income tax, as that screen labels them."""
    employer = slip['pf_epf_employer'] + slip['pf_eps_employer'] + slip['gratuity_provision'] + slip['esi_employer']
    before_tax = slip['total_deductions'] - slip['income_tax']
    monthly_cost = slip['gross_earnings'] + employer
    return {
        'basic': float(slip['basic']), 'hra': float(slip['hra']), 'special_allowance': float(slip['special_allowance']),
        'other_earnings': slip['other_earnings'], 'gross_earnings': float(slip['gross_earnings']),
        'employer_pf': float(slip['pf_epf_employer']), 'employer_eps': float(slip['pf_eps_employer']),
        'gratuity_provision': float(slip['gratuity_provision']), 'employer_esi': float(slip['esi_employer']),
        'total_employer_contributions': float(employer), 'employee_pf': float(slip['pf_employee']),
        'employee_esi': float(slip['esi_employee']), 'pt_deduction': float(slip['pt_deduction']),
        'total_deductions': float(before_tax), 'monthly_cost_to_company': float(monthly_cost),
        'annual_cost_to_company': float(monthly_cost * TWELVE),
        'net_pay': float(slip['gross_earnings'] - before_tax),
        'component_breakdown': [
            {'id': row['key'], 'name': row['label'], 'type': 'earning', 'taxable': row['taxable'],
             'calc_type': row['calculation_type'], 'amount': float(row['monthly'])}
            for row in earnings
        ],
    }
