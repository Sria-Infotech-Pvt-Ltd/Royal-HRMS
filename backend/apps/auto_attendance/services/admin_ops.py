"""Administrator operations: global switch, reminder settings, employee eligibility, pending dashboard, evidence."""
from django.db import transaction

from apps.auto_attendance.models import (
    AutoAttendanceEvent, AutoAttendanceSettings, AutoDailyAuthorization, AutoDailySummary, EmployeeAutoEligibility,
)
from apps.auto_attendance.services import audit, eligibility, geofence
from apps.auto_attendance.services.errors import AutoApiError
from apps.auto_attendance.services.scope import covers_employee, scope_branch_id

SETTINGS_FIELDS = (
    'arrival_reminder_lead_minutes', 'shift_start_reminder_enabled', 'repeat_interval_minutes', 'max_repeat_count',
    'escalation_after_minutes', 'follow_up_interval_minutes', 'daily_reminder_limit', 'snooze_minutes', 'allow_sound', 'allow_vibration',
)


def settings_view(config: AutoAttendanceSettings) -> dict:
    return {'isEnabled': config.is_enabled, **{name: getattr(config, name) for name in SETTINGS_FIELDS}}


@transaction.atomic
def update_settings(admin, values: dict, ip_address=None) -> dict:
    """Update the switch/reminder settings. Turning the feature off keeps ALL evidence and only stops new activity."""
    config = AutoAttendanceSettings.objects.select_for_update().get_or_create(pk=1)[0]
    changed = {}
    for name in ('is_enabled', *SETTINGS_FIELDS):
        if name in values and getattr(config, name) != values[name]:
            changed[name] = [getattr(config, name), values[name]]
            setattr(config, name, values[name])
    config.updated_by = admin
    config.save()
    if changed:
        audit.record(admin, 'auto_attendance_settings_changed', object_id='1', changes=changed, ip_address=ip_address)
    return settings_view(config)


def set_employee(admin, employee, *, is_enabled: bool, branch, reason: str, ip_address=None) -> EmployeeAutoEligibility:
    if not covers_employee(admin, employee):
        raise AutoApiError('NOT_AUTHORIZED', 'This employee is outside your scope.', 403)
    allowed_branch = scope_branch_id(admin)
    if allowed_branch is not None and branch.pk != allowed_branch:
        raise AutoApiError('NOT_AUTHORIZED', 'This branch is outside your scope.', 403)
    if is_enabled:
        try:
            geofence.current_version(branch)  # also proves the branch has a usable geofence
        except geofence.GeofenceNotConfigured:
            raise AutoApiError('BRANCH_GEOFENCE_NOT_CONFIGURED', 'The branch has no geofence configured.', 409)
        if branch.status != 'active':
            raise AutoApiError('BRANCH_INACTIVE', 'The branch is not active.', 409)
    row = eligibility.set_eligibility(employee, is_enabled=is_enabled, branch=branch, changed_by=admin, reason=reason)
    audit.record(admin, 'auto_attendance_eligibility_set', object_id=employee.pk, changes={'enabled': is_enabled, 'branch_id': branch.pk, 'reason': reason}, ip_address=ip_address)
    return row


def pending_queryset(admin, today):
    """Arrival observed today, no daily verification yet. 'Arrival not detected' is NOT listed: it is not an absence."""
    verified = AutoDailyAuthorization.objects.filter(working_date=today).values('employee_id')
    queryset = AutoDailySummary.objects.filter(working_date=today, first_observed_at__isnull=False).exclude(employee_id__in=verified).select_related('employee')
    branch_id = scope_branch_id(admin)
    return queryset.filter(branch_id=branch_id) if branch_id is not None else queryset


def pending_row(summary: AutoDailySummary) -> dict:
    employee = summary.employee
    return {
        'employeeId': str(employee.pk), 'employeeName': employee.full_name, 'employeeCode': employee.employee_id,
        'branchId': summary.branch_id, 'firstObservedAt': summary.first_observed_at, 'escalatedAt': summary.escalated_at,
        'state': 'VERIFICATION_PENDING',
    }


def evidence_rows(employee, working_date) -> list[dict]:
    """Raw detected evidence for one day (precise locations). The caller must hold auto_attendance.view_evidence."""
    return [
        {
            'id': str(e.pk), 'type': e.event_type, 'source': e.source, 'classification': e.classification, 'detectedAt': e.detected_at,
            'receivedAt': e.received_at, 'status': e.validation_status, 'flags': e.validation_flags, 'locationCheck': e.location_check,
            'latitude': e.latitude, 'longitude': e.longitude, 'accuracyMeters': e.accuracy_meters, 'geofenceVersion': e.geofence_version_id,
        }
        for e in AutoAttendanceEvent.objects.filter(employee=employee, working_date=working_date).order_by('detected_at')
    ]
