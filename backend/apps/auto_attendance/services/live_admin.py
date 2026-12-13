"""Administration of LIVE mode (LIVE_MODE_DESIGN.md section 14, phase 3): the switches, who is live, the drift list and the parity report."""
from datetime import date, timedelta
from statistics import median

from django.db import transaction
from django.utils import timezone

from apps.attendance.models import AttendanceFaceVerificationRules, AttendanceRecord, AttendanceSettings
from apps.auto_attendance.models import AutoAttendanceSettings, AutoDailySummary, AutoOfficialLink, EmployeeAutoEligibility
from apps.auto_attendance.services import audit, eligibility, live_guards
from apps.auto_attendance.services.errors import AutoApiError
from apps.auto_attendance.services.scope import covers_employee

MAX_PARITY_DAYS = 92
_PRESENT = (AttendanceRecord.STATUS_PRESENT, AttendanceRecord.STATUS_LATE, AttendanceRecord.STATUS_HALF_DAY, AttendanceRecord.STATUS_INCOMPLETE)
_NOT_COMPARABLE = (AttendanceRecord.STATUS_WEEKLY_OFF, AttendanceRecord.STATUS_HOLIDAY, AttendanceRecord.STATUS_ON_LEAVE, AttendanceRecord.STATUS_NOT_EMPLOYED)


def settings_view() -> dict:
    config = AutoAttendanceSettings.load()
    face = live_guards.daily_verification_covers_auto()
    return {'featureEnabled': config.is_enabled, 'liveEnabled': config.live_enabled, 'faceCoversAuto': face,
            'readyForLive': bool(config.is_enabled and config.live_enabled and face)}


@transaction.atomic
def update_settings(admin, values: dict, ip_address=None) -> dict:
    changed = {}
    if 'liveEnabled' in values:
        config = AutoAttendanceSettings.objects.select_for_update().get_or_create(pk=1)[0]
        if config.live_enabled != values['liveEnabled']:
            changed['live_enabled'] = [config.live_enabled, values['liveEnabled']]
            config.live_enabled, config.updated_by = values['liveEnabled'], admin
            config.save()
    if 'faceCoversAuto' in values and live_guards.daily_verification_covers_auto() != values['faceCoversAuto']:
        base = AttendanceSettings.objects.filter(is_active=True).order_by('-created_at').first()
        if base is None:
            raise AutoApiError('ATTENDANCE_SETTINGS_MISSING', 'Attendance settings must be configured first.', 409)
        changed['face_covers_auto'] = [not values['faceCoversAuto'], values['faceCoversAuto']]
        AttendanceFaceVerificationRules.objects.update_or_create(settings=base, defaults={'daily_verification_covers_auto': values['faceCoversAuto']})
    if changed:
        audit.record(admin, 'auto_attendance_live_settings_changed', object_id='1', changes=changed, ip_address=ip_address)
    return settings_view()


def set_live_mode(admin, employee, *, mode: str, reason: str, ip_address=None) -> EmployeeAutoEligibility:
    """Switch one already-enrolled employee between shadow and live. The employee's branch and enabled state are kept."""
    if not covers_employee(admin, employee):
        raise AutoApiError('NOT_AUTHORIZED', 'This employee is outside your scope.', 403)
    row = eligibility.current_row(employee.pk)
    if row is None or not row.is_enabled:
        raise AutoApiError('NOT_ENROLLED', 'Enrol the employee in Smart Geo Attendance first.', 409)
    new_row = eligibility.set_eligibility(employee, is_enabled=True, branch=row.monitoring_branch, changed_by=admin, reason=reason, mode=mode)
    audit.record(admin, 'auto_attendance_live_mode_set', object_id=employee.pk, changes={'mode': mode, 'reason': reason}, ip_address=ip_address)
    return new_row


def pilot_queryset(branch_id=None):
    queryset = EmployeeAutoEligibility.objects.filter(effective_to__isnull=True, is_enabled=True, mode=EmployeeAutoEligibility.MODE_LIVE)
    queryset = queryset.select_related('employee').order_by('employee__full_name')
    return queryset.filter(monitoring_branch_id=branch_id) if branch_id is not None else queryset


def drift_queryset(branch_id=None):
    queryset = AutoOfficialLink.objects.filter(drift_detected_at__isnull=False).select_related('punch', 'employee').order_by('-drift_detected_at')
    return queryset.filter(punch__branch_id=branch_id) if branch_id is not None else queryset


def drift_row(link) -> dict:
    return {'employeeId': str(link.employee_id), 'name': link.employee.full_name, 'date': link.working_date.isoformat(),
            'punchType': link.punch_type, 'note': link.drift_note, 'officialTime': link.punch.punched_at,
            'detectedAt': link.drift_detected_at}


def _minutes(auto_dt, official_time):
    """Absolute difference in minutes between an automatic instant (local clock) and an official time of day; None if either is missing."""
    if auto_dt is None or official_time is None:
        return None
    local = timezone.localtime(auto_dt).time()
    return abs((local.hour * 60 + local.minute) - (official_time.hour * 60 + official_time.minute))


def parity_report(start: date, end: date, branch_id=None) -> dict:
    """Compare each automatic daily summary with the official record of the same day (read-only). Days that are off, holiday or leave are not compared."""
    if end < start or (end - start) > timedelta(days=MAX_PARITY_DAYS):
        raise AutoApiError('INVALID_RANGE', f'Choose a range of at most {MAX_PARITY_DAYS} days.', 400)
    summaries = AutoDailySummary.objects.filter(working_date__gte=start, working_date__lte=end).select_related('employee')
    if branch_id is not None:
        summaries = summaries.filter(branch_id=branch_id)
    records = {(r.employee_id, r.date): r for r in AttendanceRecord.objects.filter(date__gte=start, date__lte=end)}
    rows, in_diffs, out_diffs = [], [], []
    for summary in summaries.order_by('working_date', 'employee__full_name'):
        record = records.get((summary.employee_id, summary.working_date))
        if record is not None and record.status in _NOT_COMPARABLE:
            continue
        auto_present = summary.first_verified_in_at is not None
        official_present = record is not None and record.status in _PRESENT
        in_diff = _minutes(summary.first_verified_in_at, record.first_punch_in) if record else None
        out_diff = _minutes(summary.latest_out_at, record.last_punch_out) if record else None
        in_diffs.extend([in_diff] if in_diff is not None else [])
        out_diffs.extend([out_diff] if out_diff is not None else [])
        rows.append({'employeeId': str(summary.employee_id), 'date': summary.working_date.isoformat(), 'autoPresent': auto_present,
                     'officialPresent': official_present, 'officialStatus': record.status if record else None,
                     'statusMatch': auto_present == official_present, 'reviewRequired': summary.review_required,
                     'inDiffMinutes': in_diff, 'outDiffMinutes': out_diff})
    matched = sum(1 for row in rows if row['statusMatch'])
    return {'from': start.isoformat(), 'to': end.isoformat(), 'days': len(rows), 'statusMatchDays': matched,
            'statusMatchPercent': round(100 * matched / len(rows), 1) if rows else None,
            'reviewDays': sum(1 for row in rows if row['reviewRequired']),
            'inDiffMedianMinutes': median(in_diffs) if in_diffs else None, 'inDiffMaxMinutes': max(in_diffs, default=None),
            'outDiffMedianMinutes': median(out_diffs) if out_diffs else None, 'outDiffMaxMinutes': max(out_diffs, default=None),
            'rows': rows, 'note': 'Late-mark, LOP and overtime parity are not compared yet.'}
