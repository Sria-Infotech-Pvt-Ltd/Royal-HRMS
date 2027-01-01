"""Administration of LIVE mode (LIVE_MODE_DESIGN.md section 14, phase 3): the switches, who is live, the drift list and the parity report."""
from datetime import date

from django.db import transaction

from core.employee_order import employee_id_order
from apps.attendance.models import AttendanceFaceVerificationRules, AttendanceSettings
from apps.auto_attendance.models import AutoAttendanceSettings, AutoOfficialLink, EmployeeAutoEligibility
from apps.auto_attendance.services import audit, eligibility, live_guards
from apps.auto_attendance.services.errors import AutoApiError
from apps.auto_attendance.services.scope import covers_employee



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
            why = (values.get('reason') or '').strip()
            if len(why) < 3:
                raise AutoApiError('REASON_REQUIRED', 'Give the reason for switching live mode on or off.', 400)
            changed['live_enabled'] = [config.live_enabled, values['liveEnabled']]
            changed['reason'] = why
            config.live_enabled, config.updated_by = values['liveEnabled'], admin
            config.save()
    if 'faceCoversAuto' in values and live_guards.daily_verification_covers_auto() != values['faceCoversAuto']:
        base = AttendanceSettings.objects.filter(is_active=True).order_by('-created_at').first()
        if base is None:
            raise AutoApiError('ATTENDANCE_SETTINGS_MISSING', 'Attendance settings must be configured first.', 409)
        reason = (values.get('faceCoversAutoReason') or '').strip()
        if values['faceCoversAuto'] and len(reason) < 3:
            # Decision D3: letting one daily face check cover automatic punches is an exception to the face rule, so it needs a recorded reason.
            raise AutoApiError('REASON_REQUIRED', 'Give the reason for letting the daily face check cover automatic punches.', 400)
        changed['face_covers_auto'] = [not values['faceCoversAuto'], values['faceCoversAuto']]
        if reason:
            changed['face_covers_auto_reason'] = reason
        AttendanceFaceVerificationRules.objects.update_or_create(settings=base, defaults={'daily_verification_covers_auto': values['faceCoversAuto']})
    if changed:
        audit.record(admin, 'auto_attendance_live_settings_changed', object_id='1', changes=changed, ip_address=ip_address)
    return settings_view()


@transaction.atomic
def set_live_mode(admin, employee, *, mode: str, reason: str, ip_address=None) -> EmployeeAutoEligibility:
    """Switch one already-enrolled employee between shadow and live. The employee's branch and enabled state are kept."""
    if not covers_employee(admin, employee):
        raise AutoApiError('NOT_AUTHORIZED', 'This employee is outside your scope.', 403)
    if employee.pk == admin.pk:
        raise AutoApiError('SELF_CHANGE_NOT_ALLOWED', 'You cannot change your own live mode. Ask another manager.', 403)
    row = eligibility.current_row(employee.pk)
    if row is None or not row.is_enabled:
        raise AutoApiError('NOT_ENROLLED', 'Enrol the employee in Smart Geo Attendance first.', 409)
    new_row = eligibility.set_eligibility(employee, is_enabled=True, branch=row.monitoring_branch, changed_by=admin, reason=reason, mode=mode)
    audit.record(admin, 'auto_attendance_live_mode_set', object_id=employee.pk, changes={'mode': mode, 'reason': reason}, ip_address=ip_address)
    return new_row


def pilot_queryset(branch_id=None):
    queryset = EmployeeAutoEligibility.objects.filter(effective_to__isnull=True, is_enabled=True, mode=EmployeeAutoEligibility.MODE_LIVE)
    queryset = queryset.select_related('employee').order_by(*employee_id_order('employee'))
    return queryset.filter(monitoring_branch_id=branch_id) if branch_id is not None else queryset


def drift_queryset(branch_id=None):
    queryset = AutoOfficialLink.objects.filter(drift_detected_at__isnull=False).select_related('punch', 'employee').order_by('-drift_detected_at')
    return queryset.filter(punch__branch_id=branch_id) if branch_id is not None else queryset


def drift_row(link) -> dict:
    return {'employeeId': str(link.employee_id), 'name': link.employee.full_name, 'date': link.working_date.isoformat(),
            'punchType': link.punch_type, 'note': link.drift_note, 'officialTime': link.punch.punched_at,
            'detectedAt': link.drift_detected_at}


def held_queryset(branch_id=None, today=None):
    """Closed days of LIVE employees that have verified automatic presence but no official record: the close-out holds them rather
    than mark an absence. They need an HR decision (a normal correction, or review of the flagged day)."""
    from django.db.models import Exists, OuterRef
    from django.utils import timezone

    from apps.attendance.models import AttendanceRecord
    from apps.auto_attendance.models import AutoDailySummary

    live_ids = EmployeeAutoEligibility.objects.filter(
        effective_to__isnull=True, is_enabled=True, mode=EmployeeAutoEligibility.MODE_LIVE,
    ).values('employee_id')
    has_record = AttendanceRecord.objects.filter(employee_id=OuterRef('employee_id'), date=OuterRef('working_date'))
    queryset = (
        AutoDailySummary.objects
        .filter(employee_id__in=live_ids, working_date__lt=today or timezone.localdate(), first_verified_in_at__isnull=False)
        .exclude(Exists(has_record))
        .select_related('employee').order_by('-working_date', *employee_id_order('employee'))
    )
    return queryset.filter(branch_id=branch_id) if branch_id is not None else queryset


def held_row(summary) -> dict:
    return {'employeeId': str(summary.employee_id), 'name': summary.employee.full_name, 'date': summary.working_date.isoformat(),
            'reason': 'REVIEW_REQUIRED' if summary.review_required else 'NOT_WRITTEN_YET',
            'firstVerifiedInAt': summary.first_verified_in_at, 'latestOutAt': summary.latest_out_at}


def written_queryset(start: date, end: date, branch_id=None):
    """Every official punch the bridge wrote in the range, with its drift note (empty when it still matches)."""
    if end < start or (end - start).days > 92:
        raise AutoApiError('INVALID_RANGE', 'Choose a range of at most 92 days.', 400)
    queryset = AutoOfficialLink.objects.filter(working_date__gte=start, working_date__lte=end).select_related('punch', 'employee')
    queryset = queryset.order_by('-working_date', *employee_id_order('employee'), 'punch_type')
    return queryset.filter(punch__branch_id=branch_id) if branch_id is not None else queryset


def written_row(link) -> dict:
    return {'employeeId': str(link.employee_id), 'name': link.employee.full_name, 'date': link.working_date.isoformat(),
            'punchType': link.punch_type, 'officialTime': link.punch.punched_at, 'writtenAt': link.created_at,
            'driftNote': link.drift_note}


@transaction.atomic
def stop_live(admin, reason: str, ip_address=None) -> dict:
    """The emergency stop: turn the LIVE switch off (no new official punches from this moment) and report what exists.
    Employees keep their LIVE mode so a later restart resumes; punches already written stay (they are immutable)."""
    config = AutoAttendanceSettings.objects.select_for_update().get_or_create(pk=1)[0]
    was_on = config.live_enabled
    config.live_enabled, config.updated_by = False, admin
    config.save()
    report = {'liveEnabled': False, 'wasEnabled': was_on, 'liveEmployees': pilot_queryset().count(),
              'punchesWritten': AutoOfficialLink.objects.count(), 'punchesWithDrift': AutoOfficialLink.objects.filter(drift_detected_at__isnull=False).count()}
    audit.record(admin, 'auto_attendance_live_stopped', object_id='1', changes={'reason': reason, **report}, ip_address=ip_address)
    return report

def parity_report(start: date, end: date, branch_id=None) -> dict:
    """Kept here so the view has one admin service to call; the work is in live_parity."""
    from apps.auto_attendance.services import live_parity

    return live_parity.parity_report(start, end, branch_id)
