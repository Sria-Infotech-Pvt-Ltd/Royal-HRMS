"""
Attendance locked by finalized payroll — one rule for every writer.

A date is locked for an employee when a payroll cycle covering it has its
payslips published (query window open), is Paid or is Closed, and belongs to
the employee's branch (or is company-wide); another branch's payroll never
locks it. Every attendance writer enforces the same rule: HR manual edit /
create, Excel import, correction (regularization) requests and approvals,
invalid-punch conversion, reprocessing, leave approval and cancellation, WFH
approval and WFH daily reports. Payroll has no reopen workflow, so a locked
period stays locked; corrections go through payslip adjustments instead.
"""
from __future__ import annotations

from datetime import date
from typing import Iterable

from django.db.models import Q

LOCKED_CYCLE_STATUSES = ('query_window_open', 'paid', 'closed')


class AttendanceLockedError(ValueError):
    """Raised when a write would change attendance inside finalized payroll."""


def _locked_cycles(start: date, end: date):
    from apps.payroll.models import PayrollCycle
    return (PayrollCycle.objects
            .filter(cycle_start__lte=end, cycle_end__gte=start, status__in=LOCKED_CYCLE_STATUSES)
            .select_related('branch'))


def locking_cycle(employee, day: date):
    """The Paid / Closed cycle that locks `day` for `employee`, or None."""
    return _locked_cycles(day, day).filter(
        Q(branch__isnull=True) | Q(branch__branch_name=employee.branch),
    ).first()


def _status_label(cycle) -> str:
    return 'Payslips Published' if cycle.status == 'query_window_open' else cycle.get_status_display()


def lock_message(cycle) -> str:
    return f'This date is locked — payroll cycle is {_status_label(cycle)}.'


def assert_unlocked(employee, day: date) -> None:
    cycle = locking_cycle(employee, day)
    if cycle is not None:
        raise AttendanceLockedError(lock_message(cycle))


def range_locking_cycle(employee, start: date, end: date):
    """The first published / Paid / Closed cycle of the employee's branch (or
    company-wide) overlapping [start, end], or None."""
    return _locked_cycles(start, end).filter(
        Q(branch__isnull=True) | Q(branch__branch_name=employee.branch),
    ).order_by('cycle_start').first()


def assert_range_unlocked(employee, start: date, end: date, what: str = 'This request') -> None:
    cycle = range_locking_cycle(employee, start, end)
    if cycle is not None:
        raise AttendanceLockedError(
            f'{what} covers {cycle.cycle_start:%d %b %Y} – {cycle.cycle_end:%d %b %Y}, which is locked — '
            f'payroll cycle is {_status_label(cycle)}.')


def lock_checker(start: date, end: date):
    """A function (employee, day) -> lock message or None for days in [start, end];
    one query up front, for loops over many employees."""
    cycles = list(_locked_cycles(start, end))

    def check(employee, day):
        for c in cycles:
            if c.cycle_start <= day <= c.cycle_end and (c.branch_id is None or c.branch.branch_name == employee.branch):
                return lock_message(c)
        return None
    return check


def locked_pairs(pairs: Iterable[tuple]) -> dict:
    """{(employee, date): message} for the (employee, date) pairs that are locked.
    One query for all pairs (used by bulk import)."""
    pairs = list(pairs)
    if not pairs:
        return {}
    dates = [d for _, d in pairs]
    check = lock_checker(min(dates), max(dates))
    out = {}
    for emp, d in pairs:
        message = check(emp, d)
        if message:
            out[(emp, d)] = message
    return out
