"""
Shadow mode: run the new engine beside live payroll and compare, per employee and per component.

  * shadow_run_cycle(cycle): makes (or recalculates) a draft new-engine slip for every employee on a live payroll cycle.
    The live cycle and its payslips are only READ, never changed. One employee failing never stops the others.
  * compare_cycle(cycle): for each live payslip, the matching new slip (same employee, same period), each mapped component
    live vs new, plus gross / deductions / net. Differences above the tolerance (Payroll Settings, default 1 rupee) are flagged.
Live payslips store fixed columns (basic, hra, pf_employee ...); the new engine stores lines by component code. The mapping
between them is PayrollSettings.shadow_component_map (defaults below), so a company whose codes differ can adjust it.
Rows carry the employee CODE only (no names or other personal data).
"""
from __future__ import annotations

import csv
import io
from decimal import Decimal

from apps.payroll.models import EmployeePayslip
from apps.payroll.models_salary_slip import SalarySlip
from apps.payroll.services_salary_masters import MastersError
from apps.payroll.services_salary_slip import create_slip, payroll_settings

DEFAULT_COMPONENT_MAP = {
    'basic': 'BASIC', 'hra': 'HRA', 'special_allowance': 'SPECIAL', 'pf_employee': 'PF_EE', 'esi_employee': 'ESI_EE',
    'pt_deduction': 'PT', 'lwf_employee': 'LWF_EE', 'income_tax': 'TDS',
}
TOTALS = (('gross_earnings', 'gross_pay', 'GROSS'), ('total_deductions', 'total_deduction', 'TOTAL DEDUCTIONS'), ('net_pay', 'net_pay', 'NET PAY'))
ZERO = Decimal('0')


def component_map() -> dict:
    """Live column -> new component code. A column mapped to "" in the settings is not compared at all."""
    custom = getattr(payroll_settings(), 'shadow_component_map', None) or {}
    merged = {**DEFAULT_COMPONENT_MAP, **{key: value.strip() for key, value in custom.items() if isinstance(value, str)}}
    return {key: value for key, value in merged.items() if value}


def compare_amounts(employee_code: str, live: dict, new: dict, mapping: dict, tolerance: Decimal) -> list:
    """Pure comparison of one employee. `live` = {live field: amount}, `new` = {component code or total name: amount}."""
    rows = []
    pairs = [(code, live_field, code) for live_field, code in mapping.items() if code] + [(label, live_field, new_field) for live_field, new_field, label in TOTALS]
    for label, live_field, new_key in pairs:
        live_amount, new_amount = live.get(live_field), new.get(new_key)
        if live_amount is None and new_amount is None:
            continue
        live_amount, new_amount = Decimal(live_amount or 0), Decimal(new_amount or 0)
        difference = new_amount - live_amount
        rows.append({'employee_code': employee_code, 'component': label, 'live': live_amount, 'new': new_amount,
                     'difference': difference, 'flagged': abs(difference) > tolerance, 'is_tax': live_field == 'income_tax', 'explained_by_tax': False})
    _explain_totals_by_tax(rows, tolerance)
    return rows


def _explain_totals_by_tax(rows: list, tolerance: Decimal) -> None:
    """Total deductions and net pay move with income tax. When the tax difference alone accounts for a totals difference, that row is not
    flagged (it is marked explained_by_tax), so only differences from something else stand out in the main list."""
    tax_difference = sum((row['difference'] for row in rows if row['is_tax']), ZERO)
    if tax_difference == 0:
        return
    for row in rows:
        sign = {'TOTAL DEDUCTIONS': 1, 'NET PAY': -1}.get(row['component'])
        if sign and row['flagged'] and abs(row['difference'] - sign * tax_difference) <= tolerance:
            row['flagged'], row['explained_by_tax'] = False, True


def _live_amounts(payslip: EmployeePayslip, mapping: dict) -> dict:
    fields = set(mapping) | {live for live, _new, _label in TOTALS}
    return {name: getattr(payslip, name) for name in fields if hasattr(payslip, name)}


def _new_amounts(slip: SalarySlip) -> dict:
    amounts = {line.component_code: line.amount for line in slip.lines.all()}
    amounts.update({new: getattr(slip, new) for _live, new, _label in TOTALS})
    return amounts


def _live_payslips(cycle):
    return EmployeePayslip.objects.filter(cycle=cycle).select_related('employee').order_by('employee__employee_id')


def shadow_run_cycle(cycle, user) -> dict:
    created, errors = 0, []
    for payslip in _live_payslips(cycle):
        try:
            create_slip(payslip.employee, cycle.cycle_start, cycle.cycle_end, user)
            created += 1
        except MastersError as exc:
            errors.extend(exc.problems)
    return {'created': created, 'errors': errors}


def compare_cycle(cycle) -> dict:
    mapping, tolerance = component_map(), payroll_settings().shadow_tolerance
    rows, missing = [], []
    for payslip in _live_payslips(cycle):
        code = payslip.employee.employee_id or str(payslip.employee_id)
        slip = SalarySlip.objects.filter(employee=payslip.employee, period_start=cycle.cycle_start, period_end=cycle.cycle_end).exclude(
            status=SalarySlip.STATUS_CANCELLED).prefetch_related('lines').first()
        if slip is None:
            missing.append(code)
            continue
        rows += compare_amounts(code, _live_amounts(payslip, mapping), _new_amounts(slip), mapping, tolerance)
    # Income tax differs by design (live payroll uses a flat estimate), so it is counted apart and never hides the other differences.
    flagged = [row for row in rows if row['flagged'] and not row['is_tax']]
    tax_flagged = [row for row in rows if row['flagged'] and row['is_tax']]
    return {
        'period': {'start': cycle.cycle_start, 'end': cycle.cycle_end}, 'tolerance': tolerance, 'rows': rows,
        'summary': {'employees_compared': len({row['employee_code'] for row in rows}), 'without_new_slip': missing,
                    'differences_flagged': len(flagged), 'employees_with_differences': len({row['employee_code'] for row in flagged}),
                    'tax_differences_flagged': len(tax_flagged), 'employees_with_tax_differences': len({row['employee_code'] for row in tax_flagged})},
    }


def report_csv(report: dict) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(['employee_code', 'component', 'live', 'new', 'difference', 'flagged', 'section'])
    for row in report['rows']:
        writer.writerow([row['employee_code'], row['component'], row['live'], row['new'], row['difference'], 'YES' if row['flagged'] else '',
                         'income tax (expected: live uses a flat estimate)' if row['is_tax'] else 'pay'])
    return out.getvalue()
