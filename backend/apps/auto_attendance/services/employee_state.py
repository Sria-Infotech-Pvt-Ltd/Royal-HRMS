"""The employee's current Smart Geo state. Four separate concerns are reported separately, never merged into one status."""
from django.utils import timezone

from apps.auto_attendance.models import AutoAttendanceEvent, AutoAttendanceSettings, AutoDailyAuthorization, AutoDailySummary
from apps.auto_attendance.services.daily_activation import authorization_view, working_date_now
from apps.auto_attendance.services.device_lifecycle import get_registry, status_view
from apps.auto_attendance.services import consent, geofence, rules, setup_checks
from apps.auto_attendance.services.eligibility import current_row
from apps.auto_attendance.services.reminders import official_face_punch_at
from apps.auto_attendance.services.work_day import not_applicable_reason


def monitoring_view(employee_id, working_date) -> dict:
    """LAST KNOWN information only. The server cannot know current monitoring health, so it never claims 'healthy'."""
    last = AutoAttendanceEvent.objects.filter(employee_id=employee_id).order_by('-received_at').first()
    return {
        'health': 'UNKNOWN', 'lastEventDetectedAt': last.detected_at if last else None,
        'lastEventReceivedAt': last.received_at if last else None, 'basis': 'LAST_KNOWN',
    }


def _attendance_state(employee, working_date, auth, summary) -> str:
    reason = not_applicable_reason(employee, working_date)
    if reason:
        return 'NOT_APPLICABLE'
    latest = AutoAttendanceEvent.objects.filter(employee=employee, working_date=working_date).order_by('-detected_at').first()
    if auth is None:
        if latest is None:
            return 'WAITING_FOR_ARRIVAL'
        return 'VERIFICATION_PENDING' if latest.event_type == 'CHECK_IN' else 'WAITING_FOR_ARRIVAL'
    if summary is None:
        return 'VERIFIED_INSIDE'
    if summary.review_required:
        return 'NEEDS_REVIEW'
    presence = (summary.result.get('presence') or {}).get('state')
    if summary.status == 'INCOMPLETE':
        return 'INCOMPLETE_ATTENDANCE'
    if summary.status == 'COMPLETED_OBSERVED':
        return 'COMPLETED'
    return {'INSIDE': 'VERIFIED_INSIDE', 'OUTSIDE': 'VERIFIED_OUTSIDE'}.get(presence, 'VERIFIED_INSIDE')


def official_notice(mode: str) -> str:
    """What the employee is told about official attendance. It depends on the employee's mode, never hard-coded in the app."""
    return rules.get('notice_live' if mode == 'live' else 'notice_shadow')


def today_view(employee) -> dict:
    config = AutoAttendanceSettings.load()
    if not config.is_enabled:
        return {'feature': 'FEATURE_DISABLED'}
    eligibility = current_row(employee.pk)
    if eligibility is None or not eligibility.is_enabled:
        return {'feature': 'NOT_ENABLED'}
    registry = get_registry(employee)
    working_date = working_date_now()
    auth = AutoDailyAuthorization.objects.filter(employee=employee, working_date=working_date).first()
    official_punch_at = official_face_punch_at(employee.pk, working_date)
    summary = AutoDailySummary.objects.filter(employee=employee, working_date=working_date).first()
    device = status_view(registry)
    attendance = 'CONSENT_REQUIRED' if consent.blocks(employee) else 'DEVICE_ENROLLMENT_REQUIRED' if registry.state == 'none' else 'DEVICE_UNAUTHORIZED' if registry.state != 'active' else _attendance_state(employee, working_date, auth, summary)
    if auth is None and attendance in ('WAITING_FOR_ARRIVAL', 'VERIFICATION_PENDING') and not geofence.is_configured(eligibility.monitoring_branch):
        attendance = 'GEOFENCE_NOT_CONFIGURED'  # the branch has no active fence: no verification is asked for, nobody is marked absent
    return {
        'feature': 'ENABLED', 'mode': eligibility.mode, 'monitoringBranchId': eligibility.monitoring_branch_id, 'device': device,
        'workingDate': working_date.isoformat(), 'attendance': attendance, 'officialFaceVerifiedToday': official_punch_at is not None,
        'officialFaceVerifiedAt': official_punch_at,
        'dailyAuthorization': authorization_view(auth) if auth else None, 'monitoring': monitoring_view(employee.pk, working_date),
        'summary': _summary_brief(summary), 'serverTime': timezone.now(),
        'officialAttendanceNotice': official_notice(eligibility.mode), 'consent': consent.view(employee),
        'setup': setup_checks.summary(setup_checks.build(employee, eligibility, registry, auth)),
    }


def _summary_brief(summary) -> dict | None:
    if summary is None:
        return None
    return {
        'status': summary.status, 'reviewRequired': summary.review_required, 'firstObservedAt': summary.first_observed_at,
        'firstVerifiedInAt': summary.first_verified_in_at, 'latestOutAt': summary.latest_out_at,
        'confirmedSeconds': summary.confirmed_seconds, 'observedSeconds': summary.observed_seconds,
        'unverifiedSeconds': summary.unverified_seconds, 'outsideSeconds': summary.outside_seconds, 'calculatedAt': summary.calculated_at,
    }
