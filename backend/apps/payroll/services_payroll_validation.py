"""Backend validation of a calculated cycle before payslips are dispatched.

Blocking (dispatch refused): a payslip outdated by a configuration change, a calculation error recorded by the engine
(CTC over-allocated, negative balancing, circular formula, negative component), stored figures that do not reconcile
(EPF + EPS = employer PF; gross - deductions + adjustments = net pay), negative net pay, a draft payslip for a month
before the employee's salary starts (it must never reach them; recomputing removes it).
Warnings (shown, not blocking): unallocated CTC, ESI switched off for low earners, missing state configuration, an
excluded employee newly due PF, a configuration the statutory rules no longer allow.
"""
from collections import OrderedDict
from decimal import Decimal

from core.employee_order import employee_id_order
from apps.payroll.models import EmployeePayslip
from apps.payroll.services_salary_timeline import salary_starts_after

TOLERANCE = Decimal('0.01')


def _group(groups: OrderedDict, code: str, severity: str, message: str, employee: str) -> None:
    entry = groups.setdefault((severity, code), {
        'code': code, 'severity': severity, 'message': message, 'employees': [],
    })
    if employee not in entry['employees']:
        entry['employees'].append(employee)


def _stored_reconciliation(slip: EmployeePayslip, groups, name) -> None:
    if not slip.calculation_version:
        _group(groups, 'previous_calculation', 'error',
               'Calculated by the previous payroll calculation (monthly CTC was paid as gross). Recompute payroll.',
               name)
    net = slip.gross_earnings + slip.adjustments_earning - slip.total_deductions
    if slip.calculation_version and abs(net - slip.net_pay) > TOLERANCE:
        _group(groups, 'net_not_reconciled', 'error',
               'Net pay does not equal gross earnings minus deductions plus adjustments. Recompute payroll.', name)
    if slip.calculation_version and slip.pf_eps_employer + slip.pf_epf_employer != slip.pf_employer:
        _group(groups, 'pf_split_not_reconciled', 'error',
               'Employer EPF plus EPS does not equal the employer PF total. Recompute payroll.', name)
    if slip.net_pay < 0:
        _group(groups, 'negative_net_pay', 'error',
               'Deductions exceed earnings: net pay is negative. Review deductions and recoveries.', name)


def cycle_calculation_issues(cycle) -> dict:
    groups: OrderedDict = OrderedDict()
    payslips = list(cycle.payslips.select_related('employee').order_by(*employee_id_order('employee')))
    starts_later = salary_starts_after([slip.employee_id for slip in payslips], cycle.cycle_end)
    for slip in payslips:
        name = slip.employee.full_name
        if slip.status == EmployeePayslip.STATUS_DRAFT and slip.employee_id in starts_later:
            _group(groups, 'salary_starts_later', 'error',
                   'No salary for this month: their salary starts later, so they must not get this payslip. '
                   'Recompute payroll to remove it.', name)
        if slip.is_outdated:
            _group(groups, 'outdated', 'error',
                   'Calculated before a change to its configuration (CTC, PF, structure or statutory settings). '
                   'Recompute payroll.', name)
        for issue in (slip.calculation_details or {}).get('issues', []):
            if issue.get('severity') in ('error', 'warning'):
                _group(groups, issue['code'], issue['severity'], issue['message'], name)
        if slip.status == EmployeePayslip.STATUS_DRAFT:
            _stored_reconciliation(slip, groups, name)
    issues = list(groups.values())
    blocking = [issue for issue in issues if issue['severity'] == 'error']
    return {
        'payslip_count': len(payslips),
        'blocking_count': len(blocking),
        'outdated_count': sum(1 for slip in payslips if slip.is_outdated),
        'issues': sorted(issues, key=lambda issue: (issue['severity'] != 'error', issue['code'])),
    }


def blocking_message(cycle) -> str | None:
    report = cycle_calculation_issues(cycle)
    if not report['blocking_count']:
        return None
    first = next(issue for issue in report['issues'] if issue['severity'] == 'error')
    return (
        f'Payslips cannot be dispatched: {report["blocking_count"]} calculation problem(s) need fixing first '
        f'(for example: {first["message"]}). See the Validation step.'
    )
