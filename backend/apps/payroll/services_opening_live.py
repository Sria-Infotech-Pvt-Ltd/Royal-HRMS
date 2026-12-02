"""
Opening balances built from LIVE payroll: for a financial year and a cut-over month, add up each employee's live payslips for the months
before the cut-over (gross earnings as taxable earnings, income tax as tax deducted). Live payslips are only READ. Exemptions come from the
employee's declaration (declared amounts capped per section) and previous employer figures from what is already recorded.

The validation report lists, by employee code, anyone whose live payslips do not cover every month they were employed before the cut-over
(a month's payslip is missing), so a gap is seen before the balances are approved.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from apps.accounts.models import User
from apps.payroll.models import EmployeePayslip
from apps.payroll.models_opening_balance import OpeningBalanceBatch
from apps.payroll.models_tax_previous import PreviousEmployerIncome
from apps.payroll.services_opening_balance import _fy_start_date, check_cutover, create_batch
from apps.payroll.services_slip_tax import exemptions_for, regime_for

ZERO = Decimal('0')


def _months(start: date, stop: date) -> list:
    months, year, month = [], start.year, start.month
    while (year, month) < (stop.year, stop.month):
        months.append((year, month))
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return months


def _expected_months(employee, first: date, cutover: date) -> int:
    joined = employee.date_of_joining
    begin = max(first, date(joined.year, joined.month, 1)) if joined else first
    return len(_months(begin, cutover))


def opening_from_live(user, fy_start: int, cutover: date) -> OpeningBalanceBatch:
    check_cutover(fy_start, cutover)
    first = _fy_start_date(fy_start)
    totals: dict = {}
    for payslip in EmployeePayslip.objects.filter(cycle__cycle_start__gte=first, cycle__cycle_start__lt=cutover).select_related('employee'):
        entry = totals.setdefault(payslip.employee_id, {'employee': payslip.employee, 'taxable_earnings': ZERO, 'tds_deducted': ZERO, 'months': set()})
        entry['taxable_earnings'] += payslip.gross_earnings
        entry['tds_deducted'] += payslip.income_tax
        entry['months'].add((payslip.cycle.cycle_start.year, payslip.cycle.cycle_start.month))
    errors, warnings, clean = [], [], []
    for entry in sorted(totals.values(), key=lambda item: item['employee'].employee_id or ''):
        employee = entry['employee']
        code = employee.employee_id or str(employee.pk)
        expected, found = _expected_months(employee, first, cutover), len(entry['months'])
        if found < expected:
            warnings.append({'employee_code': code, 'problem': f'Live payslips found for {found} of {expected} months before the cut-over.'})
        if entry['tds_deducted'] > entry['taxable_earnings']:
            errors.append({'employee_code': code, 'problem': 'Tax deducted is more than the taxable earnings.'})
        exemptions, _basis = exemptions_for(employee, fy_start, regime_for(employee, fy_start), cutover)
        previous = PreviousEmployerIncome.objects.filter(employee=employee, financial_year_start=fy_start).first()
        clean.append({'employee': employee, 'taxable_earnings': entry['taxable_earnings'], 'tds_deducted': entry['tds_deducted'],
                      'exemptions': sum(exemptions.values(), ZERO), 'previous_employer_income': previous.income if previous else ZERO,
                      'previous_employer_tax': previous.tax_deducted if previous else ZERO})
    listed = {row['employee'].pk for row in clean}
    for employee in User.objects.filter(is_active=True, date_of_joining__lt=cutover).exclude(employee_id='').order_by('employee_id'):
        if employee.pk not in listed:
            warnings.append({'employee_code': employee.employee_id, 'problem': 'Active employee with no live payslip before the cut-over.'})
    if not clean:
        errors.append({'employee_code': '-', 'problem': 'No live payslips were found for the months before the cut-over.'})
    return create_batch(user, fy_start, cutover, OpeningBalanceBatch.SOURCE_LIVE, clean, {'errors': errors, 'warnings': warnings}, 'live payroll')
