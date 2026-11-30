"""
Working days and payment days for one employee and one period (spec C.2 and C.3).

  * Working days = the days of the period, minus the employee's holidays (company-wide + their branch's, optional holidays
    excluded) unless "include holidays in total working days" is on. total_working_days counts the WHOLE period.
  * Payment days = the working days inside the employee's employed window (joining date .. approved last working day) minus
    unpaid time:
      - Leave basis: approved leave without pay (a half-day leave = 0.5; a leave partly converted to LOP pays its share).
      - Attendance basis: days marked Absent (1), Half Day (1 - the paid half-day fraction), and past working days with no
        attendance when the "unmarked day" rule says absent; approved leave without pay is unpaid here too.
    A day is never counted unpaid twice.
Weekly offs are paid days (monthly salaries pay the whole month); only holidays can be taken out of the working days.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Q
from django.utils import timezone

from apps.accounts.services_lifecycle_status import approved_last_working_days, latest_last_working_day
from apps.attendance.models import AttendanceRecord
from apps.hrms.models import DURATION_FULL, REQ_APPROVED, Holiday, LeaveRequest

ONE, ZERO = Decimal('1'), Decimal('0')


@dataclass
class DayBook:
    """Per working day, how much of it is unpaid (0, 0.5, 1 ...), and which part came from LWP vs absence."""
    working_days: list = field(default_factory=list)       # every working day of the period, in order
    employed: set = field(default_factory=set)              # working days inside the employed window
    unpaid: dict = field(default_factory=dict)              # day -> unpaid share (0..1)
    lwp: dict = field(default_factory=dict)                 # day -> unpaid share caused by leave without pay
    absent: dict = field(default_factory=dict)              # day -> unpaid share caused by attendance

    @property
    def total_working_days(self) -> Decimal:
        return Decimal(len(self.working_days))

    def payment_days(self, start: date, end: date) -> Decimal:
        days = [day for day in self.working_days if start <= day <= end and day in self.employed]
        return sum((ONE - self.unpaid.get(day, ZERO) for day in days), ZERO)

    def totals(self) -> tuple:
        return sum(self.lwp.values(), ZERO), sum(self.absent.values(), ZERO)


def _days(start: date, end: date):
    day = start
    while day <= end:
        yield day
        day += timedelta(days=1)


def holidays_for(employee, start: date, end: date) -> set:
    branch_rule = Q(branch__isnull=True) | Q(branch_id=employee.branch_fk_id) if employee.branch_fk_id else Q(branch__isnull=True)
    return set(Holiday.objects.filter(branch_rule, date__range=(start, end), is_active=True, is_optional=False).values_list('date', flat=True))


def employed_window(employee, start: date, end: date) -> tuple:
    joined = employee.date_of_joining or start
    last_day = latest_last_working_day(employee.date_of_joining, approved_last_working_days(employee)) or end
    return max(start, joined), min(end, last_day)


def _lwp_shares(employee, start: date, end: date) -> dict:
    shares: dict = {}
    leaves = LeaveRequest.objects.filter(employee=employee, status=REQ_APPROVED, start_date__lte=end, end_date__gte=start).select_related('leave_type_ref')
    for leave in leaves:
        per_day = ONE if leave.duration == DURATION_FULL else Decimal('0.5')
        unpaid_type = leave.is_lwp or bool(leave.leave_type_ref and leave.leave_type_ref.is_unpaid_lwp)
        if not unpaid_type and not leave.lop_days:
            continue
        ratio = ONE if unpaid_type else min(ONE, Decimal(leave.lop_days) / Decimal(leave.total_days or 1))
        for day in _days(max(leave.start_date, start), min(leave.end_date, end)):
            shares[day] = min(ONE, shares.get(day, ZERO) + per_day * ratio)
    return shares


def _absence_shares(employee, days: list, settings) -> dict:
    records = dict(AttendanceRecord.objects.filter(employee=employee, date__in=days).values_list('date', 'status'))
    half_unpaid = ONE - Decimal(settings.daily_wages_fraction_for_half_day)
    today = timezone.localdate()
    shares = {}
    for day in days:
        status = records.get(day)
        if status == AttendanceRecord.STATUS_ABSENT:
            shares[day] = ONE
        elif status == AttendanceRecord.STATUS_HALF_DAY:
            shares[day] = half_unpaid
        elif status is None and day <= today and settings.unmarked_day_rule == 'absent':
            shares[day] = ONE
    return shares


def build_day_book(employee, start: date, end: date, settings) -> DayBook:
    holidays = set() if settings.include_holidays_in_total_working_days else holidays_for(employee, start, end)
    book = DayBook(working_days=[day for day in _days(start, end) if day not in holidays])
    first, last = employed_window(employee, start, end)
    book.employed = {day for day in book.working_days if first <= day <= last}
    book.lwp = {day: share for day, share in _lwp_shares(employee, start, end).items() if day in book.employed}
    if settings.payroll_based_on == 'attendance':
        book.absent = {day: share for day, share in _absence_shares(employee, sorted(book.employed), settings).items()}
    for day in book.employed:
        lwp, absent = book.lwp.get(day, ZERO), book.absent.get(day, ZERO)
        if lwp or absent:
            book.unpaid[day] = max(lwp, absent)           # never unpaid twice for the same day
            if absent and lwp >= absent:
                book.absent.pop(day)                     # counted as leave without pay, not as absence
            elif lwp and absent > lwp:
                book.lwp.pop(day)
    return book
