"""
Performance Allowance (PA) withholding balances.

A branch with BranchPayrollConfig.withhold_performance_allowance withholds the
earned amount of the components whose role is Performance Allowance from Final
Payable (Net Pay is unchanged). Releases are PayrollAdjustment rows of type
PA_RELEASE for a payroll month, added to that month's Final Payable — entered
by HR and paid through the normal payroll run (its approvals, review, dispatch
and bank transfer).

The ledger is the payslips themselves: each payslip keeps the amount it withheld
and released. Balances count FINALISED payslips only (cycle dispatched / paid /
closed — the same statuses that lock salary revisions), so recomputing a draft
run never counts a withholding or a release twice, and a release can only be
paid from an amount already withheld in a finalised month.
"""
from __future__ import annotations

from decimal import Decimal

from django.db.models import Sum

from apps.payroll.models import EmployeePayslip, PayrollAdjustment
from apps.payroll.services_salary_components import _LOCKED_CYCLE_STATUSES

ZERO = Decimal('0.00')


def _finalised(employee_ids, exclude_cycle=None):
    qs = EmployeePayslip.objects.filter(employee_id__in=list(employee_ids), cycle__status__in=_LOCKED_CYCLE_STATUSES)
    return qs.exclude(cycle=exclude_cycle) if exclude_cycle is not None else qs


def balances(employee_ids, exclude_cycle=None) -> dict:
    """{employee_id: {'withheld', 'released', 'outstanding'}} from finalised payslips
    (employees with none are absent: treat as zero)."""
    out = {}
    for r in (_finalised(employee_ids, exclude_cycle).values('employee_id')
              .annotate(w=Sum('pa_withheld'), r=Sum('pa_released'))):
        w, rel = r['w'] or ZERO, r['r'] or ZERO
        out[r['employee_id']] = {'withheld': w, 'released': rel, 'outstanding': w - rel}
    return out


def outstanding(employee_id, exclude_cycle=None) -> Decimal:
    return balances([employee_id], exclude_cycle).get(employee_id, {}).get('outstanding', ZERO)


def pending_releases(employee_id, exclude_pk=None) -> Decimal:
    """PA releases entered but not yet paid: no finalised payslip of the employee
    covers their payroll month."""
    paid_months = {d.replace(day=1) for d in _finalised([employee_id])
                   .values_list('cycle__cycle_start', flat=True)}
    qs = PayrollAdjustment.objects.filter(employee_id=employee_id, type=PayrollAdjustment.PA_RELEASE)
    if exclude_pk is not None:
        qs = qs.exclude(pk=exclude_pk)
    return sum((a.amount for a in qs if a.month not in paid_months), ZERO)


def release_problem(employee_id, amount, month) -> str | None:
    """Why a PA release of `amount` for `month` can't be entered, or None. Releases
    not yet paid count against the balance, so one amount is never released twice."""
    if amount is None or amount <= 0:
        return 'A Performance Allowance release must be more than 0.'
    if month in {d.replace(day=1) for d in _finalised([employee_id]).values_list('cycle__cycle_start', flat=True)}:
        return 'Payroll for that month is already finalised for this employee.'
    available = outstanding(employee_id) - pending_releases(employee_id)
    if amount > available:
        return (f'The release ₹{amount} is more than the Performance Allowance available to release '
                f'(₹{max(available, ZERO)}: outstanding less releases already entered).')
    return None
