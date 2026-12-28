"""Which salary record is in force on a date: the ONE rule the payroll run, payroll readiness, the salary history and the
impact preview all use, so a month is always paid on the salary that was in effect in it.

A record is in force from its effective_from until the day before the next record starts. The end date is worked out, never
stored, so records can never overlap and adding one between two others splits the period by itself. A record that was
replaced (is_superseded: another one was saved over the same start date) is history only and is never in force.
`is_active` is something else: it marks the employee's latest record, the one the salary screens open.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from typing import NamedTuple

from django.db.models import Min

from apps.payroll.models import EmployeeSalaryConfig

ONE_DAY = timedelta(days=1)


class SalarySegment(NamedTuple):
    """Part of a payroll period paid on one salary record (both days included)."""
    record: object
    start: date
    end: date

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1


def timeline_records(employee_ids):
    """Every record that is, was or will be in force for these employees, oldest first."""
    return (
        EmployeeSalaryConfig.objects.filter(employee_id__in=employee_ids, is_superseded=False)
        .order_by('employee_id', 'effective_from', 'created_at')
    )


def timelines(employee_ids, *, until: date | None = None) -> dict:
    """employee id -> their records, oldest first (only those starting by `until`, when given)."""
    records = timeline_records(employee_ids).select_related('salary_structure')
    if until is not None:
        records = records.filter(effective_from__lte=until)
    by_employee: dict = defaultdict(list)
    for record in records:
        by_employee[record.employee_id].append(record)
    return dict(by_employee)


def record_in_force(records, day: date):
    """The record of `records` (oldest first) in force on `day`, or None before the first one starts."""
    found = None
    for record in records:
        if record.effective_from > day:
            break
        found = record
    return found


def salary_starts_after(employee_ids, day: date) -> dict:
    """employee id -> the day their first salary starts, only for those whose first salary starts after `day`.

    They have a salary, just none yet on `day`, so a payroll month ending on `day` owes them nothing: they are left out of
    it without an error, get no payslip and hold nothing up. Someone with no salary record at all is not in the answer:
    that is a gap HR must fill."""
    first_starts = (
        timeline_records(employee_ids).filter(annual_ctc__gt=0).order_by()
        .values('employee_id').annotate(starts_on=Min('effective_from')).values_list('employee_id', 'starts_on')
    )
    return {employee_id: starts_on for employee_id, starts_on in first_starts if starts_on > day}


def end_dates(records) -> dict:
    """record pk -> last day it is in force (None: no later record, so still open)."""
    ends = {}
    for record, following in zip(records, [*records[1:], None]):
        ends[record.pk] = following.effective_from - ONE_DAY if following is not None else None
    return ends


def salary_segments(records, start: date, end: date) -> list[SalarySegment]:
    """The salary records in force between `start` and `end` (both included), each with the days it covers.

    Days before the employee's first record are paid on that first record when it starts inside the period: there is no
    earlier salary to pay them on, and it is what payroll has always done."""
    if end < start:
        return []
    segments = []
    for index, record in enumerate(records):
        following = records[index + 1] if index + 1 < len(records) else None
        first_day = max(start, record.effective_from) if segments or index else start
        last_day = min(end, following.effective_from - ONE_DAY) if following is not None else end
        if record.effective_from <= end and first_day <= last_day:
            segments.append(SalarySegment(record, first_day, last_day))
    return segments
