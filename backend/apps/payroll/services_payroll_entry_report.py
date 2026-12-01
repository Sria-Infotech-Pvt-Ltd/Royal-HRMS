"""
The pre-run report for a Payroll Entry: what to look at BEFORE slips are created. Everything is set-based (a few queries for the
whole group, not per employee) and shows employee CODES and counts only: payment details are counted, never shown, and no amount
appears anywhere.

Sections
  no_assignment      employees with no submitted salary structure assignment covering the period (their slip would fail)
  unmarked_attendance  employees with past days of the period that have no attendance record, and how many (employee code, days)
  pending_leave      employees with a leave application still waiting for a decision inside the period (code, count)
  joiners / leavers  employees who joined, or whose last working day falls, inside the period (their pay is part-period)
  missing_payment_details  how many employees have no bank account on record (a number only)

The unmarked count uses the same rule as the slip: an employed working day (not a holiday, inside the joining date .. last working
day window) up to today with no attendance record. How such a day is paid is the "A day with no attendance marked" setting.
"""
from __future__ import annotations

from datetime import date

from django.utils import timezone

from apps.accounts.models import EmployeeProfile
from apps.attendance.models import AttendanceRecord
from apps.hrms.models import REQ_L2_PENDING, REQ_PENDING, LeaveRequest
from apps.payroll.models_compensation import EmployeeCompensation
from apps.payroll.services_slip_days import HolidayIndex, employed_window, _days
from apps.accounts.services_lifecycle_status import approved_last_working_days, latest_last_working_day


def _code(employee) -> str:
    return employee.employee_id or str(employee.pk)


def unmarked_attendance(employees: list, start: date, end: date, holiday_index: HolidayIndex | None = None) -> list:
    """[{'employee_code', 'days'}] for every employee with past, employed, non-holiday days of [start, end] and no attendance record."""
    last_day = min(end, timezone.localdate())
    if last_day < start or not employees:
        return []
    index = holiday_index or HolidayIndex(start, end)
    marked: dict = {}
    for employee_id, day in AttendanceRecord.objects.filter(
        employee_id__in=[e.pk for e in employees], date__range=(start, last_day),
    ).values_list('employee_id', 'date'):
        marked.setdefault(employee_id, set()).add(day)
    rows = []
    for employee in employees:
        first, last = employed_window(employee, start, last_day)
        holidays, seen = index.for_employee(employee), marked.get(employee.pk, set())
        missing = sum(1 for day in _days(first, last) if day not in holidays and day not in seen)
        if missing:
            rows.append({'employee_code': _code(employee), 'days': missing})
    return rows


def _without_assignment(employees: list, end: date) -> list:
    covered = set(EmployeeCompensation.objects.filter(
        employee_id__in=[e.pk for e in employees], status=EmployeeCompensation.STATUS_SUBMITTED,
        effective_from__lte=end, pay_structure__isnull=False,
    ).values_list('employee_id', flat=True))
    return [_code(e) for e in employees if e.pk not in covered]


def _pending_leave(employees: list, start: date, end: date) -> list:
    counts: dict = {}
    for employee_id in LeaveRequest.objects.filter(
        employee_id__in=[e.pk for e in employees], status__in=(REQ_PENDING, REQ_L2_PENDING), start_date__lte=end, end_date__gte=start,
    ).values_list('employee_id', flat=True):
        counts[employee_id] = counts.get(employee_id, 0) + 1
    return [{'employee_code': _code(e), 'count': counts[e.pk]} for e in employees if e.pk in counts]


def _joiners_and_leavers(employees: list, start: date, end: date) -> tuple:
    joiners = [_code(e) for e in employees if e.date_of_joining and start <= e.date_of_joining <= end]
    leavers = []
    for employee in employees:
        last = latest_last_working_day(employee.date_of_joining, approved_last_working_days(employee))
        if last and start <= last <= end:
            leavers.append(_code(employee))
    return joiners, leavers


def _missing_payment_details(employees: list) -> int:
    paid = set(EmployeeProfile.objects.filter(user_id__in=[e.pk for e in employees]).exclude(account_number='').exclude(ifsc_code='')
               .values_list('user_id', flat=True))
    return sum(1 for e in employees if e.pk not in paid)


def validation_report(employees: list, start: date, end: date) -> dict:
    """The whole pre-run report. `employees` should carry the prefetched approved separations (entry_employees does)."""
    joiners, leavers = _joiners_and_leavers(employees, start, end)
    no_assignment = _without_assignment(employees, end)
    unmarked = unmarked_attendance(employees, start, end)
    pending = _pending_leave(employees, start, end)
    return {
        'period': {'start': start, 'end': end},
        'employees': len(employees),
        'no_assignment': {'count': len(no_assignment), 'employee_codes': no_assignment, 'blocks_slip': True},
        'unmarked_attendance': {'count': len(unmarked), 'items': unmarked, 'blocks_slip': False},
        'pending_leave': {'count': len(pending), 'items': pending, 'blocks_slip': False},
        'joiners': {'count': len(joiners), 'employee_codes': joiners, 'blocks_slip': False},
        'leavers': {'count': len(leavers), 'employee_codes': leavers, 'blocks_slip': False},
        'missing_payment_details': {'count': _missing_payment_details(employees), 'blocks_slip': False},
    }
