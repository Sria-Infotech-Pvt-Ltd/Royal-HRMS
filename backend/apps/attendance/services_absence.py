"""
Absence Alert service.

Reads the AttendanceAbsenceAlert config (embedded in AttendanceSettings) and
creates notifications for managers / HR when an employee accumulates N+
consecutive absent working days without an approved leave.

Called daily by the `check_absence_alerts` Celery task.

Exclusions from the streak:
  - Configured weekly-off days (skipped, do not break streak)
  - Company holidays recorded in AttendanceRecord (skipped, do not break streak)
  - Days covered by an approved LeaveRequest (break the streak)

De-duplication: if a notification with title='Absence Alert' and
reference_id=<employee.id> was already created today, the alert is suppressed
so re-running the task never double-fires.
"""
from __future__ import annotations

import logging
from datetime import date, timedelta

from django.utils import timezone

logger = logging.getLogger(__name__)


# ─── Config reader ─────────────────────────────────────────────────────────────

def _get_config():
    """Return the active AttendanceAbsenceAlert record, or None."""
    from apps.attendance.models import AttendanceSettings
    cfg = (
        AttendanceSettings.objects
        .select_related('absence_alert')
        .filter(is_active=True)
        .order_by('-created_at')
        .first()
    )
    if cfg is None:
        return None
    try:
        return cfg.absence_alert
    except Exception:
        return None


def _get_weekly_off_days(employee, start: date, end: date) -> dict:
    """
    Per-employee, per-day weekly-off resolution for [start, end] — via the
    same centralized WeeklyOffCacheService.get_effective_range() resolver
    AttendanceProcessorService/AttendanceDashboardService/leave.py all use, so
    an employee's assigned pattern (not just the org default) is respected
    when deciding which days to skip in their absence streak.
    """
    from core.cache_service import WeeklyOffCacheService
    return WeeklyOffCacheService.get_effective_range(employee, start, end)


# ─── Smart Geo LIVE guard ──────────────────────────────────────────────────────
# For employees on Smart Geo LIVE mode, a day can be present by automatic attendance before the bridge has written it.
# These two helpers ask that app; they never raise and do nothing for anyone who is not a LIVE employee.

def _live_day_outcome(employee, day: date):
    try:
        from apps.auto_attendance.services import live_catch_up
        return live_catch_up.resolve_before_absent(employee, day)
    except Exception:  # noqa: BLE001 - the absence jobs must never fail because of an optional feature
        logger.exception('Smart Geo live guard failed for employee %s', employee.pk)
        return None


def _live_presence_days(employee, start: date, end: date) -> set:
    try:
        from apps.auto_attendance.services import live_catch_up
        return live_catch_up.automatic_presence_days(employee, start, end)
    except Exception:  # noqa: BLE001
        logger.exception('Smart Geo live guard failed for employee %s', employee.pk)
        return set()


# ─── Per-employee helpers ──────────────────────────────────────────────────────

def _get_approved_leave_dates(employee, start: date, today: date) -> set:
    """Return the set of dates (start <= d < today) covered by approved leaves."""
    from apps.hrms.models import LeaveRequest, REQ_APPROVED
    leave_dates: set = set()
    for lr in LeaveRequest.objects.filter(
        employee=employee,
        status=REQ_APPROVED,
        start_date__lt=today,
        end_date__gte=start,
    ):
        cursor = max(lr.start_date, start)
        while cursor <= lr.end_date and cursor < today:
            leave_dates.add(cursor)
            cursor += timedelta(days=1)
    return leave_dates


def _count_consecutive_absent_days(
    employee, today: date, threshold: int, expected_from: date | None = None,
) -> int:
    """
    Walk backwards from yesterday counting consecutive absent working days.
    Days before the joining date, or before `expected_from`, are not absences.
    Stops as soon as a non-absent, non-skip day is found or threshold is reached.
    """
    from apps.attendance.models import AttendanceRecord
    look_back = threshold + 14          # buffer for week-offs / holidays
    start = today - timedelta(days=look_back)

    records = {
        r.date: r.status
        for r in AttendanceRecord.objects.filter(
            employee=employee, date__gte=start, date__lt=today,
        )
    }
    leave_dates = _get_approved_leave_dates(employee, start, today)
    off_days_by_date = _get_weekly_off_days(employee, start, today - timedelta(days=1))
    live_presence = _live_presence_days(employee, start, today - timedelta(days=1))

    consecutive = 0
    current = today - timedelta(days=1)
    first_day = max(filter(None, (getattr(employee, 'date_of_joining', None), expected_from)), default=None)

    while current >= start:
        if first_day is not None and current < first_day:
            break
        if current.strftime('%A').lower() in off_days_by_date[current]:
            current -= timedelta(days=1)
            continue
        if current in leave_dates:
            break
        status = records.get(current)
        if status == AttendanceRecord.STATUS_HOLIDAY:
            current -= timedelta(days=1)
            continue
        if status is None and current in live_presence:
            break   # verified automatic presence that is not an official record yet: not an absence
        if status in (AttendanceRecord.STATUS_ABSENT, None):
            consecutive += 1
        else:
            break
        if consecutive >= threshold:
            break
        current -= timedelta(days=1)

    return consecutive


def _alert_sent_today(employee, today: date) -> bool:
    """True if an absence alert notification was already created for this employee today."""
    from apps.notifications.models import Notification
    return Notification.objects.filter(
        notification_type='attendance',
        reference_id=str(employee.id),
        title='Absence Alert',
        created_at__date=today,
    ).exists()


def _fire_alert(employee, consecutive_days: int, notify_whom: str) -> None:
    """Create one Notification per configured recipient (manager, HR, or both)."""
    from apps.notifications.models import Notification
    from apps.notifications.signals import _category_enabled
    message = (
        f'{employee.full_name} has been absent for {consecutive_days} consecutive '
        'working day(s) without an approved leave.'
    )
    recipients = []
    if notify_whom in ('manager_only', 'manager_and_hr'):
        from apps.accounts.services_manager_line import managers_to_inform
        recipients.extend(managers_to_inform(employee))   # reporting manager and dotted-line manager
    if notify_whom in ('hr_only', 'manager_and_hr'):
        hr = getattr(employee, 'hr', None)
        if hr and hr.is_available and hr not in recipients:
            recipients.append(hr)

    for recipient in recipients:
        if not _category_enabled(recipient, 'attendance'):
            continue
        Notification.objects.create(
            user=recipient,
            title='Absence Alert',
            message=message,
            notification_type='attendance',
            module='attendance',
            reference_id=str(employee.id),
            is_for_approver=True,   # sent to the manager / HR, who open the Attendance screen
        )
    logger.info(
        'Absence alert fired: employee=%s consecutive_days=%d recipients=%d',
        employee.id, consecutive_days, len(recipients),
    )


# ─── Main entry point ─────────────────────────────────────────────────────────

def detect_absence_alerts() -> dict:
    """
    Scan all active employees and fire absence alerts where the configured
    threshold is met. Called by the `check_absence_alerts` Celery task.
    Returns a summary dict used for task logging.
    """
    config = _get_config()
    if config is None or not config.is_enabled:
        return {'skipped': True, 'reason': 'no config or disabled'}

    threshold   = config.alert_after_days
    notify_whom = config.notify_whom
    today       = timezone.localdate()

    from apps.accounts.models import User
    from apps.accounts.services_account_access import last_enabled_on
    from apps.accounts.services_lifecycle_status import attendance_eligible_q

    # Expected to attend today: account active, not disabled, joining date arrived, not past an approved last working day. Pre-Joining,
    # Unknown (no joining date) and Terminated employees never raise an absence alert.
    employees = (
        User.objects
        .filter(attendance_eligible_q(as_of=today))
        .exclude(employee_id='')
        .select_related('reporting_manager', 'dotted_line_manager', 'hr')
    )

    checked     = 0
    alerts_sent = 0

    for employee in employees:
        checked += 1
        consecutive = _count_consecutive_absent_days(employee, today, threshold)
        if consecutive < threshold:
            continue
        enabled_on = last_enabled_on(employee)   # the days an account was disabled have no attendance and are no absence
        if enabled_on is not None and _count_consecutive_absent_days(employee, today, threshold, enabled_on) < threshold:
            continue
        if _alert_sent_today(employee, today):
            continue
        _fire_alert(employee, consecutive, notify_whom)
        alerts_sent += 1

    logger.info(
        'detect_absence_alerts complete: checked=%d threshold=%d alerts_sent=%d',
        checked, threshold, alerts_sent,
    )
    return {'checked': checked, 'threshold': threshold, 'alerts_sent': alerts_sent}


def finalize_missing_attendance(target_date: date) -> dict:
    """Create a daily attendance result for eligible employees with no record.

    Existing records are left untouched so incomplete punches, corrections,
    and manually reviewed attendance are not overwritten. Approved leave is
    excluded; the attendance processor handles holidays and weekly offs.
    """
    from apps.accounts.models import User
    from apps.attendance.models import AttendanceRecord
    from apps.attendance.services_attendance import AttendanceProcessorService
    from apps.hrms.models import LeaveRequest, REQ_APPROVED

    today = timezone.localdate()
    if target_date >= today:
        return {'created': 0, 'skipped': 0, 'reason': 'target_date_not_closed'}

    # Expected to attend that day: joined, account active, not past an approved last day. Onboarding state no longer matters.
    from apps.accounts.services_lifecycle_status import attendance_eligible_q

    employees = list(
        User.objects.filter(attendance_eligible_q(as_of=target_date))
        .exclude(employee_id='')
        .only('id', 'branch', 'employee_id', 'date_of_joining')
    )
    if not employees:
        return {'created': 0, 'skipped': 0, 'reason': 'no_eligible_employees'}

    employee_ids = [employee.pk for employee in employees]
    existing_ids = set(
        AttendanceRecord.objects.filter(
            employee_id__in=employee_ids, date=target_date,
        ).values_list('employee_id', flat=True)
    )
    approved_leave_ids = set(
        LeaveRequest.objects.filter(
            employee_id__in=employee_ids,
            status=REQ_APPROVED,
            start_date__lte=target_date,
            end_date__gte=target_date,
        ).values_list('employee_id', flat=True)
    )

    created = skipped = held = 0
    for employee in employees:
        if employee.pk in existing_ids:
            skipped += 1
            continue
        if employee.pk in approved_leave_ids:
            _, was_created = AttendanceRecord.objects.get_or_create(
                employee=employee,
                date=target_date,
                defaults={
                    'status': AttendanceRecord.STATUS_ON_LEAVE,
                    'first_punch_in': None,
                    'last_punch_out': None,
                    'total_working_minutes': 0,
                },
            )
            if was_created:
                created += 1
            else:
                skipped += 1
            continue
        outcome = _live_day_outcome(employee, target_date)
        if outcome == 'RECORDED':
            skipped += 1   # Smart Geo wrote the day just now
            continue
        if outcome == 'HELD':
            held += 1      # verified automatic presence that cannot be written yet: never turn it into an absence
            continue
        AttendanceProcessorService.process_day(employee, target_date)
        created += 1

    result = {'created': created, 'skipped': skipped, 'reason': 'ok'}
    if held:
        result['held_for_review'] = held
    logger.info('Daily attendance closeout for %s: %s', target_date, result)
    return result
