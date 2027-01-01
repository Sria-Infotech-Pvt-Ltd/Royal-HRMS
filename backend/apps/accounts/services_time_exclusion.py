"""
Employees who are left out of Time Management: no attendance, no Face ID or biometric punches, no leave balances, no work from home, and
none of the reminders and alerts that go with them. Everything else (payroll, records, approvals for their own team) stays as it is, and
what was recorded before stays on record.

Lists filter with time_tracked_q(day), a single person is asked with is_time_excluded(user, day). The usual checks already do both:
services_lifecycle_status.attendance_eligible_q, blocked_stage and block_message. While the table is missing, nobody is left out.
"""
from __future__ import annotations

import datetime
import logging

from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from apps.accounts.models import AuditLog, TimeManagementExclusion, User
from core.optional_tables import has_table
from core.permissions import has_perm

logger = logging.getLogger(__name__)

EXCLUDED_MESSAGE = 'You are not part of Time Management, so attendance, leave and work from home are not recorded here. Contact HR if this is wrong.'
EXCLUDED_EMPLOYEE_MESSAGE = 'This employee is excluded from Time Management on that date.'
_MIN_REASON_LENGTH = 5


class ExclusionRefused(Exception):
    """The setting cannot be saved; the message is safe to show."""


def _periods_on(day: datetime.date):
    return TimeManagementExclusion.objects.filter(starts_on__lte=day).filter(Q(ends_on__isnull=True) | Q(ends_on__gte=day))


def time_excluded_q(day: datetime.date | None = None) -> Q:
    """Employees left out on `day` (default: today), for a query over User."""
    if not has_table(TimeManagementExclusion):
        return Q(pk__in=[])
    return Q(Exists(_periods_on(day or timezone.localdate()).filter(employee=OuterRef('pk'))))


def time_tracked_q(day: datetime.date | None = None) -> Q:
    return ~time_excluded_q(day)


def is_time_excluded(user: User, day: datetime.date | None = None) -> bool:
    return has_table(TimeManagementExclusion) and _periods_on(day or timezone.localdate()).filter(employee=user).exists()


def excluded_periods(employee_ids, start: datetime.date, end: datetime.date) -> dict:
    """{employee pk: [(first day, last day or None)]} for the periods that touch start..end, for many people with one query."""
    periods: dict = {}
    if has_table(TimeManagementExclusion):
        rows = TimeManagementExclusion.objects.filter(employee_id__in=employee_ids, starts_on__lte=end).filter(Q(ends_on__isnull=True) | Q(ends_on__gte=start))
        for employee_id, first, last in rows.values_list('employee_id', 'starts_on', 'ends_on'):
            periods.setdefault(employee_id, []).append((first, last))
    return periods


def is_within(periods: list, day: datetime.date) -> bool:
    return any(first <= day and (last is None or day <= last) for first, last in periods)


# ── The setting ────────────────────────────────────────────────────────────────

def open_period(employee: User) -> TimeManagementExclusion | None:
    if not has_table(TimeManagementExclusion):
        return None
    return TimeManagementExclusion.objects.filter(employee=employee, ends_on__isnull=True).select_related('started_by').first()


def may_change(actor: User, employee: User) -> bool:
    """An administrator, or HR who both edits employees and records attendance; never for oneself. The scope is checked by the view."""
    if actor.pk == employee.pk:
        return False
    return has_perm(actor, 'settings.edit') or (has_perm(actor, 'employees.edit') and has_perm(actor, 'attendance.create'))


def set_exclusion(actor: User, employee: User, is_excluded: bool, reason: str, ip_address: str | None) -> None:
    """Switch the setting on from today, or off so that today counts again. Saving the state it already has changes nothing."""
    reason = ' '.join((reason or '').split())
    if not _MIN_REASON_LENGTH <= len(reason) <= TimeManagementExclusion.MAX_REASON_LENGTH:
        raise ExclusionRefused(f'Enter a reason of {_MIN_REASON_LENGTH} to {TimeManagementExclusion.MAX_REASON_LENGTH} characters.')
    today = timezone.localdate()
    with transaction.atomic():
        User.objects.select_for_update().get(pk=employee.pk)
        period = open_period(employee)
        if is_excluded == (period is not None):
            return
        if is_excluded:
            if not employee.is_active:
                raise ExclusionRefused('This employee has left.')
            TimeManagementExclusion.objects.create(employee=employee, reason=reason, starts_on=today, started_by=actor)
        else:
            period.ends_on, period.ended_by = today - datetime.timedelta(days=1), actor
            period.save(update_fields=['ends_on', 'ended_by', 'updated_at'])
            transaction.on_commit(lambda: _give_missed_leave(employee, period.starts_on, today))
        AuditLog.objects.create(
            user=actor, action='time_exclusion_started' if is_excluded else 'time_exclusion_ended', module='employees', object_id=str(employee.pk),
            branch=employee.branch or '', ip_address=ip_address,
            changes={'employee_id': employee.employee_id, 'time_management': {'from': _state(not is_excluded), 'to': _state(is_excluded)},
                     'from_date': today.isoformat(), 'reason': reason},
        )


def _state(is_excluded: bool) -> str:
    return 'Excluded' if is_excluded else 'Included'


def _give_missed_leave(employee: User, excluded_since: datetime.date, today: datetime.date) -> None:
    """The yearly leave credit, when a 1 January passed while the employee was left out. A failure never undoes the switch."""
    from apps.hrms.services_annual_leave import restore_annual_leave

    try:
        with transaction.atomic():
            restore_annual_leave(employee, excluded_since, today)
    except Exception:
        logger.exception('The yearly leave credit of employee %s could not be restored', employee.pk)
