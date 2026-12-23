"""
Payroll reports over the new engine's (shadow) salary slips. Every report takes the same filters (period, branch, department, designation, status) and
returns {'title', 'columns': [{key, label}], 'rows': [dict], 'totals': dict} so the screen and the CSV / Excel export share one shape. Cancelled slips
never count. Reports are read only with payroll.view (the view checks); bank account numbers appear only masked.

  payroll_register          employee x component, with gross, deductions and net
  component_summary         per component: how many people and the total
  bank_remittance           who is paid by bank, the masked account and the amount, and who is left out and why
  tax_deduction_summary     monthly income tax per employee
  attendance_vs_payment     payment days against the attendance and leave records as they are NOW (flags slips made before a later change)
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal

from core.employee_order import employee_id_order
from apps.accounts.models import EmployeeProfile, User
from apps.accounts.services_approval import filter_queryset_by_department_name
from apps.attendance.models import AttendanceRecord
from apps.hrms.models import REQ_APPROVED, LeaveRequest
from apps.payroll.models_salary_slip import SalarySlip
from apps.payroll.services_salary_slip import payroll_settings
from core.masking import mask_account

ZERO = Decimal('0')
FILTER_KEYS = ('branch', 'department', 'designation')


def _parse(value):
    return date.fromisoformat(value) if value else None


def filtered_slips(params: dict):
    """Live slips matching the filters (strings). Raises ValueError for a bad date."""
    slips = SalarySlip.objects.exclude(status=SalarySlip.STATUS_CANCELLED).select_related('employee').prefetch_related('lines')
    start, end = _parse(params.get('period_start')), _parse(params.get('period_end'))
    if start:
        slips = slips.filter(period_start__gte=start)
    if end:
        slips = slips.filter(period_end__lte=end)
    if params.get('status'):
        slips = slips.filter(status=params['status'])
    people = User.objects.all()
    if params.get('branch'):
        people = people.filter(branch__iexact=params['branch'].strip())
    if params.get('designation'):
        people = people.filter(designation__iexact=params['designation'].strip())
    if params.get('department'):
        people = filter_queryset_by_department_name(people, params['department'].strip())
    if any(params.get(key) for key in FILTER_KEYS):
        slips = slips.filter(employee_id__in=people.values('pk'))
    return slips.order_by(*employee_id_order('employee'), 'period_start')


def _who(slip) -> dict:
    return {'employee_code': slip.employee.employee_id, 'employee_name': slip.employee.full_name, 'period': f'{slip.period_start:%Y-%m}'}


def _money(value) -> str:
    return f'{Decimal(value):.2f}'


def payroll_register(params: dict) -> dict:
    slips = list(filtered_slips(params))
    codes = {'earning': {}, 'deduction': {}}
    for slip in slips:
        for line in slip.lines.all():
            codes[line.group].setdefault(line.component_code, line.label)
    columns = [{'key': 'employee_code', 'label': 'Employee'}, {'key': 'employee_name', 'label': 'Name'}, {'key': 'period', 'label': 'Period'}]
    columns += [{'key': f'c_{code}', 'label': f'{code} (earning)'} for code in sorted(codes['earning'])]
    columns += [{'key': f'c_{code}', 'label': f'{code} (deduction)'} for code in sorted(codes['deduction'])]
    columns += [{'key': 'gross', 'label': 'Gross'}, {'key': 'deductions', 'label': 'Deductions'}, {'key': 'net', 'label': 'Net pay'}]
    rows, totals = [], defaultdict(Decimal)
    for slip in slips:
        row = _who(slip)
        for line in slip.lines.all():
            row[f'c_{line.component_code}'] = _money(line.amount)
            totals[f'c_{line.component_code}'] += line.amount
        row.update({'gross': _money(slip.gross_pay), 'deductions': _money(slip.total_deduction), 'net': _money(slip.rounded_total)})
        totals['gross'] += slip.gross_pay
        totals['deductions'] += slip.total_deduction
        totals['net'] += slip.rounded_total
        rows.append(row)
    return {'title': 'Payroll Register', 'columns': columns, 'rows': rows, 'totals': {key: _money(value) for key, value in totals.items()}}


def component_summary(params: dict) -> dict:
    sums, people = defaultdict(Decimal), defaultdict(set)
    labels = {}
    for slip in filtered_slips(params):
        for line in slip.lines.all():
            key = (line.group, line.component_code)
            labels[key] = line.label
            sums[key] += line.amount
            if line.amount != 0:
                people[key].add(slip.employee_id)
    rows = [{'component': code, 'label': labels[(group, code)], 'group': group, 'employees': len(people[(group, code)]), 'total': _money(total)}
            for (group, code), total in sorted(sums.items(), key=lambda item: (item[0][0] != 'earning', item[0][1]))]
    earnings = sum((total for (group, _c), total in sums.items() if group == 'earning'), ZERO)
    deductions = sum((total for (group, _c), total in sums.items() if group == 'deduction'), ZERO)
    columns = [{'key': 'component', 'label': 'Component'}, {'key': 'label', 'label': 'Name'}, {'key': 'group', 'label': 'Type'},
               {'key': 'employees', 'label': 'Employees'}, {'key': 'total', 'label': 'Total'}]
    return {'title': 'Salary Component Summary', 'columns': columns, 'rows': rows, 'totals': {'label': 'Earnings less deductions', 'total': _money(earnings - deductions), 'earnings': _money(earnings), 'deductions': _money(deductions)}}


def bank_remittance(params: dict) -> dict:
    slips = list(filtered_slips(params))
    profiles = {profile.user_id: profile for profile in EmployeeProfile.objects.filter(user_id__in=[slip.employee_id for slip in slips])}
    rows, total = [], ZERO
    for slip in slips:
        profile = profiles.get(slip.employee_id)
        reason = ('withheld' if slip.status == SalarySlip.STATUS_WITHHELD else 'no net pay' if slip.rounded_total <= 0
                  else 'no bank details' if profile is None or not profile.account_number or not profile.ifsc_code else '')
        if not reason:
            total += slip.rounded_total
        rows.append({**_who(slip), 'bank': profile.bank_name if profile else '', 'account': mask_account(profile.account_number) if profile else '',
                     'amount': _money(slip.rounded_total), 'paid': 'No' if reason else 'Yes', 'left_out_because': reason})
    columns = [{'key': 'employee_code', 'label': 'Employee'}, {'key': 'employee_name', 'label': 'Name'}, {'key': 'period', 'label': 'Period'},
               {'key': 'bank', 'label': 'Bank'}, {'key': 'account', 'label': 'Account (masked)'}, {'key': 'amount', 'label': 'Net pay'},
               {'key': 'paid', 'label': 'In bank file'}, {'key': 'left_out_because', 'label': 'Left out because'}]
    return {'title': 'Bank Remittance', 'columns': columns, 'rows': rows, 'totals': {'amount': _money(total), 'payable_by_bank': _money(total)}}


def tax_deduction_summary(params: dict) -> dict:
    slips = list(filtered_slips(params))
    months = sorted({f'{slip.period_start:%Y-%m}' for slip in slips})
    table, totals = defaultdict(dict), defaultdict(Decimal)
    names = {}
    for slip in slips:
        tax = sum((line.amount for line in slip.lines.all() if line.component_code == 'TDS' or line.component_code.startswith('TDS')), ZERO)
        key, month = slip.employee.employee_id, f'{slip.period_start:%Y-%m}'
        names[key] = slip.employee.full_name
        table[key][month] = table[key].get(month, ZERO) + tax
        totals[month] += tax
    rows = []
    for code in sorted(table):
        row = {'employee_code': code, 'employee_name': names[code], **{f'm_{month}': _money(table[code].get(month, ZERO)) for month in months}}
        row['total'] = _money(sum(table[code].values(), ZERO))
        rows.append(row)
    columns = [{'key': 'employee_code', 'label': 'Employee'}, {'key': 'employee_name', 'label': 'Name'}]
    columns += [{'key': f'm_{month}', 'label': month} for month in months] + [{'key': 'total', 'label': 'Total'}]
    return {'title': 'Tax Deduction Summary', 'columns': columns, 'rows': rows,
            'totals': {**{f'm_{month}': _money(value) for month, value in totals.items()}, 'total': _money(sum(totals.values(), ZERO))}}


def attendance_vs_payment(params: dict) -> dict:
    settings, slips = payroll_settings(), list(filtered_slips(params))
    unpaid_half = Decimal('1') - settings.daily_wages_fraction_for_half_day
    rows = []
    for slip in slips:
        records = list(AttendanceRecord.objects.filter(employee_id=slip.employee_id, date__range=(slip.period_start, slip.period_end)).values_list('status', flat=True))
        absent = Decimal(records.count(AttendanceRecord.STATUS_ABSENT)) + unpaid_half * Decimal(records.count(AttendanceRecord.STATUS_HALF_DAY))
        lwp = sum((leave.total_days for leave in LeaveRequest.objects.filter(
            employee_id=slip.employee_id, status=REQ_APPROVED, is_lwp=True, start_date__lte=slip.period_end, end_date__gte=slip.period_start)), ZERO)
        notes = []
        if settings.payroll_based_on == 'attendance' and slip.absent_days != absent:
            notes.append('absent days changed since the slip was made')
        if slip.leave_without_pay != lwp:
            notes.append('leave without pay changed since the slip was made')
        rows.append({**_who(slip), 'working_days': str(slip.total_working_days), 'payment_days': str(slip.payment_days), 'slip_lwp': str(slip.leave_without_pay),
                     'current_lwp': str(lwp), 'slip_absent': str(slip.absent_days), 'current_absent': str(absent), 'check': '; '.join(notes) or 'agrees'})
    columns = [{'key': 'employee_code', 'label': 'Employee'}, {'key': 'employee_name', 'label': 'Name'}, {'key': 'period', 'label': 'Period'},
               {'key': 'working_days', 'label': 'Working days'}, {'key': 'payment_days', 'label': 'Payment days'}, {'key': 'slip_lwp', 'label': 'LWP on slip'},
               {'key': 'current_lwp', 'label': 'LWP now'}, {'key': 'slip_absent', 'label': 'Absent on slip'}, {'key': 'current_absent', 'label': 'Absent now'},
               {'key': 'check', 'label': 'Check'}]
    return {'title': 'Attendance vs Payment Days', 'columns': columns, 'rows': rows, 'totals': {'check': f"{sum(1 for row in rows if row['check'] != 'agrees')} to check", 'to_check': str(sum(1 for row in rows if row['check'] != 'agrees'))}}


REPORTS = {'register': payroll_register, 'components': component_summary, 'bank': bank_remittance, 'tax': tax_deduction_summary, 'attendance': attendance_vs_payment}
