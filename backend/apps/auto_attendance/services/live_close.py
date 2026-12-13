"""LIVE bridge, phase 2: day-close OUT punch, drift detection and the periodic pass (LIVE_MODE_DESIGN.md sections 4.3 and 6).

Same rules as live_bridge: only `geo` punches are written, never edited or deleted; manual-side input always wins; any doubt is a skip.
"""
import logging
from datetime import date, datetime, time, timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.attendance.models import AttendanceAuditLog, AttendancePunch
from apps.auto_attendance.models import AutoAttendanceSettings, AutoDailyAuthorization, AutoDailySummary, AutoOfficialLink, EmployeeAutoEligibility
from apps.auto_attendance.services import live_bridge
from apps.auto_attendance.services.live_bridge import ALREADY_WRITTEN, BRIDGE_VERSION, WRITTEN, BridgeResult, _skip

logger = logging.getLogger(__name__)

IN, OUT = AttendancePunch.PUNCH_IN, AttendancePunch.PUNCH_OUT


def shift_end() -> time | None:
    from apps.attendance.services_attendance import _get_settings

    cfg = _get_settings()
    hours = getattr(cfg, 'working_hours', None) if cfg else None
    return getattr(hours, 'shift_end', None)


def _day_closed(working_date: date, now: datetime) -> bool:
    """A past day is closed. Today closes at the shift end (local); with no shift end configured today never closes."""
    today = timezone.localtime(now).date()
    if working_date < today:
        return True
    end = shift_end()
    if working_date > today or end is None:
        return False
    return now >= timezone.make_aware(datetime.combine(working_date, end), timezone.get_current_timezone())


def _link(employee, working_date: date, punch_type: str):
    return AutoOfficialLink.objects.filter(employee=employee, working_date=working_date, punch_type=punch_type).select_related('punch').first()


def _cap_allows_pair(employee, working_date: date) -> bool:
    from apps.attendance.services_attendance import PunchService

    cap = PunchService.daily_punch_cap()
    if cap is None:
        return True
    used = AttendancePunch.objects.filter(employee=employee, punched_at__date=working_date).count()
    return cap >= 2 and used + 1 <= cap


def close_day(employee, working_date: date, now: datetime | None = None) -> BridgeResult:
    """Write (once) the official OUT at the last confirmed exit, after the shift has ended. Idempotent."""
    now = now or timezone.now()
    done = _link(employee, working_date, OUT)
    if done:
        return BridgeResult(ALREADY_WRITTEN, punch_id=str(done.punch_id))
    in_link = _link(employee, working_date, IN)
    if in_link is None:
        return _skip('NO_IN_LINK')
    stopped = live_bridge._gate(employee, working_date)
    if stopped:
        return stopped
    if not _day_closed(working_date, now):
        return _skip('DAY_NOT_CLOSED')
    summary = AutoDailySummary.objects.filter(employee=employee, working_date=working_date).first()
    if summary is None or summary.review_required:
        return _skip('REVIEW_REQUIRED' if summary else 'NO_SUMMARY')
    if (summary.result.get('presence') or {}).get('state') == 'INSIDE' or summary.latest_out_at is None:
        return _skip('NO_EXIT')   # still inside or never exited: the existing missing clock-out flow handles it
    at = summary.latest_out_at
    if at <= in_link.punch.punched_at or timezone.localtime(at).date() != working_date:
        return _skip('OUT_NOT_AFTER_IN')
    if not _cap_allows_pair(employee, working_date):
        return _skip('PUNCH_CAP')
    return _write_out(employee, working_date, summary, at, in_link)


def _write_out(employee, working_date, summary, at, in_link) -> BridgeResult:
    branch_id = AutoDailyAuthorization.objects.filter(employee=employee, working_date=working_date).values_list('branch_id', flat=True).first()
    try:
        with transaction.atomic():
            if live_bridge._manual_side_exists(employee, working_date):   # re-check inside the transaction
                return _skip('MANUAL_WINS')
            punch = AttendancePunch.objects.create(
                employee=employee, branch_id=branch_id, punch_type=OUT, punched_at=at, device_time=at,
                source=AttendancePunch.SOURCE_GEO, attendance_mode=AttendancePunch.MODE_OFFICE, device_id=in_link.punch.device_id,
                face_verified=False,   # covered by the day's verification on the IN punch, not a fresh match (design section 8)
            )
            AutoOfficialLink.objects.create(
                employee=employee, working_date=working_date, punch_type=OUT, punch=punch,
                summary_hash=summary.result_hash, bridge_version=BRIDGE_VERSION,
            )
            _process_and_audit(employee, working_date, punch)
    except IntegrityError:
        link = _link(employee, working_date, OUT)
        if link:
            return BridgeResult(ALREADY_WRITTEN, punch_id=str(link.punch_id))
        raise
    logger.info('Live bridge wrote OUT: employee=%s date=%s', employee.pk, working_date)
    return BridgeResult(WRITTEN, punch_id=str(punch.pk))


def _process_and_audit(employee, working_date, punch) -> None:
    from apps.attendance.services_attendance import AttendanceProcessorService
    from apps.attendance.services_audit_log import write_audit_log

    record = AttendanceProcessorService.process_day(employee, working_date)
    write_audit_log(
        employee=employee, date=working_date, event=AttendanceAuditLog.EVENT_CLOCK_OUT, performed_by=None, record=record,
        new_value=punch.punch_time_display, action='Automatic clock out recorded by Smart Geo Attendance (day close)',
    )


def _drift_note(summary, authorization, link: AutoOfficialLink, working_date: date) -> str:
    """'' when the official punch still matches what the automatic summary says now."""
    if summary is None or authorization is None:
        return 'SUMMARY_MISSING'
    if link.punch_type == IN:
        expected = live_bridge._official_in_time(summary, authorization, working_date)
        return '' if expected == link.punch.punched_at else 'IN_TIME_CHANGED'
    if (summary.result.get('presence') or {}).get('state') == 'INSIDE':
        return 'RETURNED_AFTER_OUT'
    return '' if summary.latest_out_at == link.punch.punched_at else 'OUT_TIME_CHANGED'


def detect_drift(employee, working_date: date) -> int:
    """Flag (never rewrite) every written punch that no longer matches the automatic summary. Returns how many are flagged now."""
    summary = AutoDailySummary.objects.filter(employee=employee, working_date=working_date).first()
    authorization = AutoDailyAuthorization.objects.filter(employee=employee, working_date=working_date).first()
    flagged = 0
    for link in AutoOfficialLink.objects.filter(employee=employee, working_date=working_date).select_related('punch'):
        note = _drift_note(summary, authorization, link, working_date)
        if note and not link.drift_detected_at:
            link.drift_detected_at, link.drift_note = timezone.now(), note
            link.save(update_fields=['drift_detected_at', 'drift_note', 'updated_at'])
        elif not note and link.drift_detected_at:
            link.drift_detected_at, link.drift_note = None, ''
            link.save(update_fields=['drift_detected_at', 'drift_note', 'updated_at'])
        elif note:
            link.drift_note = note
            link.save(update_fields=['drift_note', 'updated_at'])
        flagged += 1 if note else 0
    return flagged


def drift_rows(limit: int = 200) -> list[dict]:
    """The HR work list: written punches that now differ from the automatic summary (newest first)."""
    rows = AutoOfficialLink.objects.filter(drift_detected_at__isnull=False).select_related('punch').order_by('-drift_detected_at')[:limit]
    return [
        {'employeeId': str(r.employee_id), 'date': r.working_date.isoformat(), 'punchType': r.punch_type, 'note': r.drift_note,
         'officialTime': r.punch.punched_at.isoformat(), 'detectedAt': r.drift_detected_at.isoformat()}
        for r in rows
    ]


def run_pass(now: datetime | None = None) -> dict:
    """The periodic job: for every live employee, catch up IN, close the day, then check drift (today and yesterday)."""
    config = AutoAttendanceSettings.load()
    if not (config.is_enabled and config.live_enabled):
        return {'skipped': 'LIVE_OFF'}
    now = now or timezone.now()
    today = timezone.localtime(now).date()
    counts = {'written_in': 0, 'written_out': 0, 'drift': 0, 'errors': 0}
    rows = EmployeeAutoEligibility.objects.filter(
        effective_to__isnull=True, is_enabled=True, mode=EmployeeAutoEligibility.MODE_LIVE,
    ).select_related('employee')
    for row in rows:
        for day in (today - timedelta(days=1), today):
            try:
                counts['written_in'] += live_bridge.write_in_punch(row.employee, day).outcome == WRITTEN
                counts['written_out'] += close_day(row.employee, day, now).outcome == WRITTEN
                counts['drift'] += detect_drift(row.employee, day)
            except Exception:  # noqa: BLE001 - one employee must not stop the pass; no personal data in the log
                counts['errors'] += 1
                logger.exception('Live bridge pass failed for employee %s on %s', row.employee_id, day)
    return counts
