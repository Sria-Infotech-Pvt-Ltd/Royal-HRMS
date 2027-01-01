"""
Working days and payment days for one employee and one period (spec C.2 and C.3).

  * Working days = the days of the period, minus the employee's holidays (company-wide + their branch's, optional holidays
    excluded) unless "include holidays in total working days" is on (or the divisor is calendar days).
  * The DIVISOR (Payroll Settings > Payment days divisor) is what a month's pay is divided into: fixed 26, fixed 30, the calendar
    days of the month, or the calendar days minus holidays. total_working_days IS the divisor, so a prorated component pays
    payment_days / divisor of its amount. With a fixed divisor, each employed working day is worth divisor / working days of
    the period (so a joiner on the 16th of a 30-day month gets half of 26) while each unpaid day (leave without pay, absence) takes
    a whole day of the divisor off: that is how today's payroll counts loss of pay (salary / 26 per day).
  * Payment days = the employed days' share of the divisor (employed window = joining date .. approved last working day) minus
    unpaid time, never below 0:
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
from apps.accounts.services_time_exclusion import excluded_periods, is_within
from apps.attendance.models import AttendanceRecord
from apps.hrms.models import DURATION_FULL, REQ_APPROVED, Holiday, LeaveRequest

ONE, ZERO = Decimal('1'), Decimal('0')
PAYMENT_DAYS_STEP = Decimal('0.0001')
FIXED_DIVISORS = {'fixed_26': Decimal('26'), 'fixed_30': Decimal('30')}


@dataclass
class DayBook:
    """Per working day, how much of it is unpaid (0, 0.5, 1 ...), and which part came from LWP vs absence."""
    working_days: list = field(default_factory=list)       # every working day of the period, in order
    employed: set = field(default_factory=set)              # working days inside the employed window
    unpaid: dict = field(default_factory=dict)              # day -> unpaid share (0..1)
    lwp: dict = field(default_factory=dict)                 # day -> unpaid share caused by leave without pay
    absent: dict = field(default_factory=dict)              # day -> unpaid share caused by attendance
    divisor: Decimal = ZERO                                 # what a month's pay is divided into (see the module docstring)

    @property
    def total_working_days(self) -> Decimal:
        """The divisor. Kept under this name because the slip stores it, and formulas read it, as total_working_days."""
        return self.divisor

    def payment_days(self, start: date, end: date) -> Decimal:
        """Paid days of [start, end] on the divisor's scale: the employed days' share, less unpaid days, never below 0."""
        days = [day for day in self.working_days if start <= day <= end and day in self.employed]
        if not days:
            return ZERO
        share = self.divisor * Decimal(len(days)) / Decimal(len(self.working_days))
        unpaid = sum((self.unpaid.get(day, ZERO) for day in days), ZERO)
        return max(ZERO, share - unpaid).quantize(PAYMENT_DAYS_STEP)

    def totals(self) -> tuple:
        return sum(self.lwp.values(), ZERO), sum(self.absent.values(), ZERO)


def _days(start: date, end: date):
    day = start
    while day <= end:
        yield day
        day += timedelta(days=1)


class HolidayIndex:
    """Every holiday of a period, loaded once: company-wide ones plus each branch's. A bulk run builds this once instead of
    asking the database per employee; for_employee gives the same set holidays_for would."""

    def __init__(self, start: date, end: date):
        self.company: set = set()
        self.by_branch: dict = {}
        rows = Holiday.objects.filter(date__range=(start, end), is_active=True, is_optional=False).values_list('date', 'branch_id')
        for day, branch_id in rows:
            if branch_id is None:
                self.company.add(day)
            else:
                self.by_branch.setdefault(branch_id, set()).add(day)

    def for_employee(self, employee) -> set:
        return self.company | self.by_branch.get(employee.branch_fk_id, set()) if employee.branch_fk_id else set(self.company)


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
    left_out = excluded_periods([employee.pk], days[0], days[-1]).get(employee.pk, []) if days else []
    shares = {}
    for day in days:
        if is_within(left_out, day):
            continue   # excluded from Time Management: no attendance is expected, so the day is paid
        status = records.get(day)
        if status == AttendanceRecord.STATUS_ABSENT:
            shares[day] = ONE
        elif status == AttendanceRecord.STATUS_HALF_DAY:
            shares[day] = half_unpaid
        elif status is None and day <= today and settings.unmarked_day_rule == 'absent':
            shares[day] = ONE
    return shares


def build_day_book(employee, start: date, end: date, settings, holiday_index: HolidayIndex | None = None) -> DayBook:
    """`holiday_index` (bulk runs) saves the per-employee holiday query; the result is the same either way."""
    mode = getattr(settings, 'payment_days_divisor', 'calendar_minus_holidays')
    keep_holidays = settings.include_holidays_in_total_working_days or mode == 'calendar_days'
    if keep_holidays:
        holidays = set()
    else:
        holidays = holiday_index.for_employee(employee) if holiday_index is not None else holidays_for(employee, start, end)
    book = DayBook(working_days=[day for day in _days(start, end) if day not in holidays])
    book.divisor = FIXED_DIVISORS.get(mode) or Decimal(len(book.working_days))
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
