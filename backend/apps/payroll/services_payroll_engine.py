"""Assembles one payslip from the calculation engine (services_ctc_breakdown): earnings, statutory contributions, PT,
LWF, TDS, adjustments, net pay, and the calculation record kept with the payslip (calculation_details).

When the salary changes inside the period, each salary record's full-month earnings are prorated by the calendar days it
was in force (the same proration joiners and leavers get) and added up; the statutory contributions, PT and TDS are then
worked out once, on the month's combined earnings.

Pay does not depend on attendance: there is no loss of pay; the only date-based figure is proration for a mid-period
joiner or leaver (the employed window), which is not attendance.
"""
from dataclasses import dataclass, field, replace
from decimal import Decimal

from apps.payroll.services_ctc_breakdown import (
    CALCULATION_VERSION, EngineInputs, employer_costs, reconciliation, solve_earnings_pool, to_paise,
)
from apps.payroll.services_income_tax import estimate_monthly_tds
from apps.payroll.services_payroll_issues import collect_issues
from apps.payroll.services_pf_calculation import money

ZERO = Decimal('0')


@dataclass
class PeriodExtras:
    """What the payslip needs beyond the CTC calculation."""

    cycle_month: int | None = None
    adjustments: list = field(default_factory=list)
    tax_regime: str = 'new'
    declared_investments: dict | None = None
    has_tax_declaration: bool = False
    pf_meta: dict = field(default_factory=dict)


def _prorate(resolved, factor: Decimal) -> None:
    if factor == 1:
        return
    for line in resolved.earnings + resolved.deductions:
        line.amount = to_paise(line.amount * factor)


def _named_amounts(resolved):
    basic = hra = special = ZERO
    other = {}
    for line in resolved.earnings:
        if line.key == 'basic':
            basic = line.amount
        elif line.key == 'hra':
            hra = line.amount
        elif line.key == 'special allowance':
            special = line.amount
        else:
            other[line.name] = float(line.amount)
    deductions = {line.name: float(line.amount) for line in resolved.deductions}
    return basic, hra, special, other, deductions


def _pt_and_lwf(gross, full_month_gross, statutory, cycle_month):
    """PT and LWF, which the state's company salary limit may still switch off (PF and ESI it cannot)."""
    from apps.payroll.engine.legacy import _lwf_due_this_cycle

    if statutory is None:
        return ZERO, ZERO, ZERO, False
    limited = statutory.is_deduction_free(full_month_gross)
    if limited:
        return ZERO, ZERO, ZERO, True
    pt = Decimal(str(statutory.compute_pt(gross)))
    if _lwf_due_this_cycle(statutory, cycle_month):
        return pt, statutory.lwf_employee_amount, statutory.lwf_employer_amount, False
    return pt, ZERO, ZERO, False


def _merge_lines(target: list, lines: list) -> None:
    by_key = {line.key: line for line in target}
    for line in lines:
        if line.key in by_key:
            by_key[line.key].amount += line.amount
        else:
            target.append(replace(line))


def _blend_segments(segments: list[EngineInputs]):
    """(pool, combined earnings, CTC check, one row per salary) for a period paid on more than one salary record. Each
    segment's employed window is the days its record was in force. The CTC check is that of the first salary that does not
    reconcile, else of the last one, so a structure problem in either is reported."""
    combined, checks, rows = None, [], []
    for segment in segments:
        pool, resolved, costs = solve_earnings_pool(segment)
        checks.append(reconciliation(segment, resolved, costs))
        monthly_gross = resolved.gross
        _prorate(resolved, segment.proration)
        rows.append({
            'from': segment.employed_start.isoformat(), 'to': segment.employed_end.isoformat(),
            'days': (segment.employed_end - segment.employed_start).days + 1, 'period_days': segment.period_days,
            'annual_ctc': money(segment.annual_ctc), 'monthly_ctc': money(segment.monthly_ctc),
            'monthly_gross': money(monthly_gross), 'gross': money(resolved.gross),
        })
        if combined is None:
            combined = resolved
            continue
        _merge_lines(combined.earnings, resolved.earnings)
        _merge_lines(combined.deductions, resolved.deductions)
        combined.issues += [issue for issue in resolved.issues if issue not in combined.issues]
        combined.has_balance = combined.has_balance or resolved.has_balance
    check = next((item for item in checks if not item['reconciled']), checks[-1])
    return pool, combined, check, rows


def calculate_payslip(inputs: EngineInputs, extras: PeriodExtras, *, structure, annual_ctc, segments=None) -> dict:
    """`segments`: one EngineInputs per salary record in force, when the salary changed inside the period; `inputs` is then
    the last of those salaries over the whole employed window."""
    factor = inputs.proration
    salary_rows = []
    if segments and len(segments) > 1:
        pool, resolved, ctc_check, salary_rows = _blend_segments(segments)
        full_month_gross = resolved.gross / factor
        costs = employer_costs(resolved, inputs, full_month=False)
    else:
        pool, resolved, full_costs = solve_earnings_pool(inputs)
        ctc_check = reconciliation(inputs, resolved, full_costs)
        full_month_gross = resolved.gross
        _prorate(resolved, factor)
        costs = employer_costs(resolved, inputs, full_month=False) if factor != 1 else full_costs
    gross = resolved.gross
    basic, hra, special, other, other_deductions = _named_amounts(resolved)
    structure_deductions = sum((line.amount for line in resolved.deductions), ZERO)
    pt, lwf_employee, lwf_employer, limited = _pt_and_lwf(gross, full_month_gross, inputs.statutory, extras.cycle_month)
    income_tax = estimate_monthly_tds(gross, extras.tax_regime, extras.declared_investments)
    adj_earning, adj_deduction = _adjustments(extras.adjustments)
    pf = costs.pf
    total_deductions = (
        pf.employee_pf + pf.vpf + costs.esi_employee + pt + lwf_employee + income_tax + structure_deductions
        + adj_deduction
    )
    # EDLI and PF admin charges are an establishment cost the company pays with the monthly PF challan, which EPFO works
    # out from the ECR wages (still reported: pf.edli_wages), so they are not calculated per employee.
    edli = admin = ZERO
    employer_total = pf.employer_total + costs.esi_employer + lwf_employer + costs.gratuity + edli + admin
    issues = collect_issues(inputs, resolved, costs, ctc_check, limited, extras)
    details = _details(inputs, extras, pool, ctc_check, costs, factor, issues, limited, pt, income_tax)
    if salary_rows:
        details['salary_segments'] = salary_rows
    return {
        'salary_structure': structure, 'annual_ctc': annual_ctc, 'monthly_ctc': to_paise(inputs.monthly_ctc),
        'basic': basic, 'hra': hra, 'special_allowance': special, 'other_earnings': other,
        'other_deductions': other_deductions, 'reimbursements': ZERO, 'bonus': ZERO, 'gross_earnings': gross,
        'total_working_days': inputs.total_working_days, 'lop_days': ZERO, 'lop_deduction': ZERO,
        'pf_wage_base': to_paise(pf.contribution_base), 'pf_employee': pf.employee_pf, 'pf_employer': pf.employer_total,
        'esi_employee': costs.esi_employee, 'esi_employer': costs.esi_employer, 'pt_deduction': pt,
        'lwf_employee': lwf_employee, 'lwf_employer': lwf_employer, 'income_tax': income_tax,
        'adjustments_earning': adj_earning, 'adjustments_deduction': adj_deduction,
        'total_deductions': total_deductions, 'net_pay': gross + adj_earning - total_deductions,
        'vpf_employee': pf.vpf, 'pf_eps_employer': pf.employer_eps, 'pf_epf_employer': pf.employer_epf,
        'edli_employer': edli, 'pf_admin_employer': admin, 'gratuity_provision': costs.gratuity,
        'employer_contributions_total': employer_total, 'statutory_wages': to_paise(costs.wages.wages),
        'calculation_details': details, 'calculation_version': CALCULATION_VERSION,
        'is_outdated': False, 'outdated_reason': '',
        'status': 'draft',
    }


def _adjustments(adjustments):
    from apps.payroll.models import PayrollAdjustment

    earning = sum(
        (a.amount for a in adjustments if a.type in (PayrollAdjustment.ADDITION, PayrollAdjustment.ARREAR)), ZERO,
    )
    deduction = sum((a.amount for a in adjustments if a.type == PayrollAdjustment.DEDUCTION), ZERO)
    return earning, deduction


def _details(inputs, extras, pool, ctc_check, costs, factor, issues, limited, pt, income_tax) -> dict:
    statutory = inputs.statutory
    return {
        'version': CALCULATION_VERSION,
        'period': {'start': inputs.period_start.isoformat(), 'end': inputs.period_end.isoformat()},
        'employment': {
            'from': inputs.employed_start.isoformat(), 'to': inputs.employed_end.isoformat(),
            'proration': str(factor.quantize(Decimal('0.000001'))),
        },
        'ctc': {
            'annual_ctc': money(inputs.annual_ctc), 'annual_variable_pay': money(inputs.annual_variable_pay or 0),
            'monthly_ctc': money(inputs.monthly_ctc), 'earnings_pool': money(pool),
            'policy': inputs.policy.as_dict(), **ctc_check,
        },
        'statutory_wages': costs.wages.as_dict(),
        'pf': {**costs.pf.as_dict(inputs.pf, costs.wages.wages / factor if factor else ZERO), **extras.pf_meta},
        'esi': {
            'note': costs.esi_note, 'state': statutory.state.name if statutory is not None else None,
            'wage': money(costs.esi_wage),
        },
        'gratuity': {'rate': str(inputs.gratuity_rate), 'provision': money(costs.gratuity)},
        'pt': {
            'state': statutory.state.name if statutory is not None else None,
            'note': _pt_note(statutory, limited, pt),
        },
        'tds': {
            'regime': extras.tax_regime, 'declaration_submitted': extras.has_tax_declaration,
            'estimated': True, 'amount': money(income_tax),
        },
        'issues': issues,
    }


def _pt_note(statutory, limited, pt) -> str:
    if statutory is None:
        return 'No statutory configuration for this company code\'s state.'
    if limited:
        return f'Company salary limit of {statutory.deduction_free_gross_limit}: no PT or LWF at or below it.'
    if not statutory.pt_applicable:
        return f'PT is not applicable in {statutory.state.name}.'
    if pt == 0:
        return 'Gross pay falls in the nil PT slab.'
    return ''
