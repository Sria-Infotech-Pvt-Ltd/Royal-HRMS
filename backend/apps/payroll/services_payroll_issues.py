"""Calculation issues recorded with each payslip (calculation_details['issues']).

severity 'error' blocks dispatching payslips (services_payroll_validation); 'warning' needs a look; 'info' explains a
figure (for example why a statutory contribution is zero). Every message says what happened and how to fix it.
"""
from decimal import Decimal

from apps.payroll.services_pf_calculation import money

ERROR = 'error'
WARNING = 'warning'
INFO = 'info'


def _issue(code: str, severity: str, message: str) -> dict:
    return {'code': code, 'severity': severity, 'message': message}


def collect_issues(inputs, resolved, costs, ctc_check, limited, extras) -> list[dict]:
    issues = list(resolved.issues)
    issues += _ctc_issues(inputs, ctc_check)
    issues += _pf_issues(inputs, costs)
    issues += _state_issues(inputs, costs, limited)
    issues += _negative_line_issues(resolved)
    for note in extras.pf_meta.get('configuration_notes', []):
        issues.append(_issue('invalid_company_code_override', WARNING, note))
    if not extras.has_tax_declaration:
        issues.append(_issue(
            'tds_estimated', INFO,
            f'No tax declaration for this financial year: TDS is estimated on the {extras.tax_regime} regime with no '
            'declared investments. Net pay is an estimate until the declaration is submitted.',
        ))
    return issues


def _ctc_issues(inputs, ctc_check) -> list[dict]:
    if ctc_check['reconciled']:
        return []
    difference = Decimal(ctc_check['difference'])
    if difference < 0:
        return [_issue(
            'ctc_over_allocated', ERROR,
            f'Earnings plus the employer contributions included in CTC exceed the monthly CTC by {money(-difference)}. '
            'Lower a component, make one component "Balances earnings to CTC", or stop including that contribution '
            'in CTC.',
        )]
    return [_issue(
        'ctc_not_allocated', WARNING,
        f'{money(difference)} of the monthly CTC is not paid as any earning. The structure\'s percentages do not add up '
        'to 100%: add a component that "Balances earnings to CTC".',
    )]


def _pf_issues(inputs, costs) -> list[dict]:
    pf, settings = costs.pf, inputs.pf
    issues = []
    if pf.zero_reason:
        issues.append(_issue(f'pf_zero_{pf.zero_reason}', INFO, f'No PF: {pf.zero_message}'))
    if settings.membership == 'excluded' and pf.contribution_base > 0:
        issues.append(_issue(
            'pf_newly_covered', WARNING,
            'This excluded employee\'s PF wages are within the revised wage ceiling, so PF is due. Mark them as a PF '
            'member in their PF settings.',
        ))
    for note in pf.notes:
        issues.append(_issue('pf_note', INFO, note))
    return issues


def _state_issues(inputs, costs, limited) -> list[dict]:
    statutory = inputs.statutory
    if statutory is None:
        return [_issue(
            'no_statutory_config', WARNING,
            'This company code\'s state has no statutory configuration: ESI, PT and LWF were not calculated. Add it '
            'under Settings > Payroll Configuration > Statutory Config.',
        )]
    issues = []
    if costs.esi_note and not statutory.esi_applicable:
        full_month_gross = costs.wages.total_remuneration / inputs.proration if inputs.proration else Decimal('0')
        if full_month_gross <= statutory.esi_wage_ceiling:
            issues.append(_issue(
                'esi_switched_off', WARNING,
                f'ESI is switched off for {statutory.state.name} although gross pay {money(full_month_gross)} is within '
                f'the {statutory.esi_wage_ceiling} ESI ceiling. Confirm the establishment is not covered by ESI.',
            ))
    if limited:
        issues.append(_issue(
            'company_salary_limit', INFO,
            f'Company salary limit of {statutory.deduction_free_gross_limit} in {statutory.state.name}: no PT or LWF. '
            'PF and ESI are statutory and are still calculated.',
        ))
    return issues


def _negative_line_issues(resolved) -> list[dict]:
    return [
        _issue('negative_component', ERROR, f'"{line.name}" is negative ({money(line.amount)}). Correct the component.')
        for line in resolved.earnings + resolved.deductions if line.amount < 0
    ]
