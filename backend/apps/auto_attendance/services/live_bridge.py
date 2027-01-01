"""LIVE bridge, phase 1: write the official IN punch from a face-verified automatic day (LIVE_MODE_DESIGN.md sections 4-6).

Nothing calls this module yet. It writes only `AttendancePunch` (source 'geo') and a link row, then lets the normal
`process_day` build the record; it never writes AttendanceRecord itself and never edits or deletes an existing punch.
The OUT punch, day close and drift handling are later phases.
"""
import logging
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.services_lifecycle_status import ACTION_PUNCH, blocked_stage
from apps.attendance.models import AttendanceAuditLog, AttendanceCorrection, AttendancePunch
from apps.auto_attendance.models import (
    AutoAttendanceSettings, AutoDailyAuthorization, AutoDailySummary, AutoOfficialLink, EmployeeAutoEligibility,
)
from apps.auto_attendance.services import attendance_notices, live_guards, rules
from apps.auto_attendance.services.eligibility import current_row
from apps.auto_attendance.services.work_day import not_applicable_reason

logger = logging.getLogger(__name__)

BRIDGE_VERSION = 1

WRITTEN = 'WRITTEN'
ALREADY_WRITTEN = 'ALREADY_WRITTEN'


@dataclass(frozen=True)
class BridgeResult:
    outcome: str          # WRITTEN, ALREADY_WRITTEN, or SKIPPED
    reason: str = ''      # why it was skipped (a stable code); empty when written
    punch_id: str = ''


def _skip(reason: str) -> BridgeResult:
    return BridgeResult('SKIPPED', reason)


def _manual_side_exists(employee, working_date: date) -> bool:
    """A punch from any non-geo source, an approved attendance correction, or an HR edit/import of that day."""
    if AttendancePunch.objects.filter(employee=employee, punched_at__date=working_date).exclude(source=AttendancePunch.SOURCE_GEO).exists():
        return True
    if AttendanceCorrection.objects.filter(employee=employee, date=working_date, status=AttendanceCorrection.STATUS_APPROVED).exists():
        return True
    return AttendanceAuditLog.objects.filter(
        employee=employee, date=working_date, event__in=[AttendanceAuditLog.EVENT_MANUALLY_EDITED, AttendanceAuditLog.EVENT_IMPORTED],
    ).exists()


def _official_in_time(summary: AutoDailySummary, authorization: AutoDailyAuthorization, working_date: date) -> datetime:
    """Decision D1 (owner, 2026-12-14): the day counts from the arrival at the premises. Rule `live_in_time_mode`
    can restore the window behaviour: arrival only when the face check followed within the window, else the verification time."""
    verified_at = authorization.verified_at
    arrival = summary.first_observed_at
    always = rules.get('live_in_time_mode') == 'arrival'
    window = timedelta(minutes=rules.get('live_arrival_window_minutes'))
    if arrival and arrival <= verified_at and (always or verified_at - arrival <= window):
        if timezone.localtime(arrival).date() == working_date:
            return arrival
    return verified_at


def _gate(employee, working_date: date) -> BridgeResult | None:
    """The stop rules of design section 5, in order. Returns a skip result, or None when the day may be written."""
    if not (AutoAttendanceSettings.load().is_enabled and AutoAttendanceSettings.load().live_enabled):
        return _skip('LIVE_OFF')
    row = current_row(employee.pk)
    if not (employee.is_available and row and row.is_enabled and row.mode == EmployeeAutoEligibility.MODE_LIVE):
        return _skip('NOT_LIVE_EMPLOYEE')
    if not live_guards.daily_verification_covers_auto():
        return _skip('FACE_POLICY_OFF')
    if live_guards.working_hours_cross_midnight():
        return _skip('OVERNIGHT_NOT_SUPPORTED')
    if blocked_stage(employee, ACTION_PUNCH):
        return _skip('STAGE_BLOCKED')
    if not_applicable_reason(employee, working_date):
        return _skip('DAY_NOT_APPLICABLE')
    if _manual_side_exists(employee, working_date):
        return _skip('MANUAL_WINS')
    if live_guards.payroll_period_locked(working_date):
        return _skip('PAYROLL_LOCKED')
    return None


def write_in_punch(employee, working_date: date) -> BridgeResult:
    """Write (once) the official IN for `working_date`. Idempotent; every doubt is a skip, never a partial write."""
    existing = AutoOfficialLink.objects.filter(employee=employee, working_date=working_date, punch_type=AttendancePunch.PUNCH_IN).first()
    if existing:
        return BridgeResult(ALREADY_WRITTEN, punch_id=str(existing.punch_id))
    stopped = _gate(employee, working_date)
    if stopped:
        return stopped
    authorization = AutoDailyAuthorization.objects.filter(employee=employee, working_date=working_date, face_verified=True).first()
    summary = AutoDailySummary.objects.filter(employee=employee, working_date=working_date).first()
    if authorization is None:
        return _skip('NO_FACE_VERIFICATION')
    if summary is None or summary.review_required:
        return _skip('REVIEW_REQUIRED' if summary else 'NO_SUMMARY')
    if summary.result.get('carried_over_presence'):   # presence that started the day before: this is the end of an overnight stay, not an arrival
        return _skip('OVERNIGHT_NOT_SUPPORTED')
    at = _official_in_time(summary, authorization, working_date)
    try:
        with transaction.atomic():
            if _manual_side_exists(employee, working_date):   # re-check inside the transaction
                return _skip('MANUAL_WINS')
            punch = AttendancePunch.objects.create(
                employee=employee, branch=authorization.branch, punch_type=AttendancePunch.PUNCH_IN, punched_at=at, device_time=at,
                source=AttendancePunch.SOURCE_GEO, attendance_mode=AttendancePunch.MODE_OFFICE, is_inside_geofence=True,
                device_id=str(authorization.device_id), face_verified=True,
            )
            AutoOfficialLink.objects.create(
                employee=employee, working_date=working_date, punch_type=AttendancePunch.PUNCH_IN, punch=punch,
                summary_hash=summary.result_hash, bridge_version=BRIDGE_VERSION,
            )
            _process_and_audit(employee, working_date, punch)
            transaction.on_commit(lambda punch_id=punch.pk: attendance_notices.notice_for_punch(punch_id, is_check_in=True))
    except IntegrityError:
        link = AutoOfficialLink.objects.filter(employee=employee, working_date=working_date, punch_type=AttendancePunch.PUNCH_IN).first()
        if link:
            return BridgeResult(ALREADY_WRITTEN, punch_id=str(link.punch_id))
        raise
    logger.info('Live bridge wrote IN: employee=%s date=%s', employee.pk, working_date)
    return BridgeResult(WRITTEN, punch_id=str(punch.pk))


def _process_and_audit(employee, working_date: date, punch: AttendancePunch) -> None:
    from apps.attendance.services_attendance import AttendanceProcessorService
    from apps.attendance.services_audit_log import write_audit_log

    record = AttendanceProcessorService.process_day(employee, working_date)
    write_audit_log(
        employee=employee, date=working_date, event=AttendanceAuditLog.EVENT_CLOCK_IN, performed_by=None, record=record,
        new_value=punch.punch_time_display, action='Automatic clock in recorded by Smart Geo Attendance (face-verified day)',
    )
