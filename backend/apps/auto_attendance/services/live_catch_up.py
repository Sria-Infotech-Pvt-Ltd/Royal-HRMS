"""What the official absence jobs ask Smart Geo before declaring someone absent (LIVE_MODE_DESIGN.md section 9).

Both functions are cheap no-ops for anyone who is not a LIVE employee, and they never raise into the caller's job.
"""
import logging
from datetime import date

from django.utils import timezone

from apps.attendance.models import AttendanceRecord
from apps.auto_attendance.models import AutoAttendanceSettings, AutoDailySummary, EmployeeAutoEligibility
from apps.auto_attendance.services import live_bridge, live_close

logger = logging.getLogger(__name__)

RECORDED = 'RECORDED'   # the bridge has just produced the official record: do not mark the day absent
HELD = 'HELD'           # verified automatic presence exists but the bridge may not write it (for example under review): do not declare absence


def is_live_employee(employee_id) -> bool:
    if not AutoAttendanceSettings.objects.filter(pk=1, is_enabled=True, live_enabled=True).exists():   # a read: never creates the row
        return False
    return EmployeeAutoEligibility.objects.filter(
        employee_id=employee_id, effective_to__isnull=True, is_enabled=True, mode=EmployeeAutoEligibility.MODE_LIVE,
    ).exists()


def _has_automatic_presence(employee_id, day: date) -> bool:
    return AutoDailySummary.objects.filter(employee_id=employee_id, working_date=day, first_verified_in_at__isnull=False).exists()


def resolve_before_absent(employee, day: date) -> str | None:
    """Called by the daily close-out for a day with no official record. Runs the bridge for that day first, then answers
    RECORDED (a record now exists), HELD (verified automatic presence, not written) or None (nothing automatic: absence stands)."""
    if not is_live_employee(employee.pk):
        return None
    try:
        live_bridge.write_in_punch(employee, day)
        live_close.close_day(employee, day, timezone.now())
    except Exception:  # noqa: BLE001 - the official job must continue; no personal data in the log
        logger.exception('Live catch-up failed for employee %s on %s', employee.pk, day)
    if AttendanceRecord.objects.filter(employee=employee, date=day).exists():
        return RECORDED
    return HELD if _has_automatic_presence(employee.pk, day) else None


def automatic_presence_days(employee, start: date, end: date) -> set:
    """Days in [start, end] on which a LIVE employee has verified automatic presence (empty for everyone else)."""
    if not is_live_employee(employee.pk):
        return set()
    return set(AutoDailySummary.objects.filter(
        employee=employee, working_date__gte=start, working_date__lte=end, first_verified_in_at__isnull=False,
    ).values_list('working_date', flat=True))
