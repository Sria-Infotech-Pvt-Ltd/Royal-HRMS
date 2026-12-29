"""Administrator operations: global switch, reminder settings, employee eligibility, pending dashboard, evidence."""
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.auto_attendance.models import (
    AutoAttendanceEvent, AutoRejectedEvent, AutoAttendanceSettings, AutoDailyAuthorization, AutoDailySummary, EmployeeAutoEligibility,
)
from apps.auto_attendance.services import audit, corrections, eligibility, geofence, rules
from apps.auto_attendance.services.config import FeatureUnavailable, require_feature_enabled
from apps.auto_attendance.services.device_lifecycle import translate_feature_error
from apps.auto_attendance.services.errors import AutoApiError
from apps.auto_attendance.services.scope import covers_employee, day_in_scope, scope_branch_id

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
    # A person who is live and stays switched on keeps their live mode: saving someone's branch or on/off state must never quietly
    # take them out of live mode (only an all-branches manager may change the mode, through live_admin.set_live_mode).
    previous = eligibility.current_row(employee.pk)
    was_live = bool(previous and previous.is_enabled and previous.mode == EmployeeAutoEligibility.MODE_LIVE)
    keeps_live = was_live and is_enabled
    row = eligibility.set_eligibility(
        employee, is_enabled=is_enabled, branch=branch, changed_by=admin, reason=reason,
        mode=EmployeeAutoEligibility.MODE_LIVE if keeps_live else EmployeeAutoEligibility.MODE_SHADOW, keep_live=keeps_live,
    )
    audit.record(admin, 'auto_attendance_eligibility_set', object_id=employee.pk,
                 changes={'enabled': is_enabled, 'branch_id': branch.pk, 'reason': reason, 'mode': row.mode, 'previous_mode': previous.mode if previous else None},
                 ip_address=ip_address)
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


def evidence_rows(employee, working_date, branch_id=None) -> list[dict]:
    """Raw detected evidence for one day (precise locations). The caller must hold auto_attendance.view_evidence."""
    return [
        {
            'id': str(e.pk), 'type': e.event_type, 'source': e.source, 'classification': e.classification, 'detectedAt': e.detected_at,
            'receivedAt': e.received_at, 'status': e.validation_status, 'flags': e.validation_flags, 'locationCheck': e.location_check,
            'latitude': e.latitude, 'longitude': e.longitude, 'accuracyMeters': e.accuracy_meters, 'geofenceVersion': e.geofence_version_id,
        }
        for e in AutoAttendanceEvent.objects.filter(employee=employee, working_date=working_date, **({'branch_id': branch_id} if branch_id is not None else {})).order_by('detected_at')
    ]


def direct_correction(admin, employee, *, working_date, kind, payload, reason, basis_revision, ip_address=None):
    """HR corrects one day directly, without an employee request. Still append-only and reversible, still audited.

    Controls: needs auto_attendance.manage inside the admin's scope; never on the admin's own record (segregation of
    duties: use the approval chain for that); limited to the recent window; the correction must target real evidence of
    that employee-day; and it is refused if the day changed since the admin reviewed it (basis revision). It only appends
    an overlay for the Smart Geo summary: official attendance and payroll are never touched.
    """
    try:
        require_feature_enabled()
    except FeatureUnavailable as exc:
        raise translate_feature_error(exc)
    if not covers_employee(admin, employee):
        raise AutoApiError('NOT_FOUND', 'Employee not found.', 404)
    if not day_in_scope(admin, employee.pk, working_date):
        raise AutoApiError('NOT_FOUND', 'Employee not found.', 404)  # that day was recorded at a branch outside the admin's scope
    if admin.pk == employee.pk:
        raise AutoApiError('SELF_CORRECTION_NOT_ALLOWED', 'You cannot correct your own attendance directly. Use a recovery request.', 403)
    if not EmployeeAutoEligibility.objects.filter(employee=employee).exists():
        raise AutoApiError('INVALID_REQUEST', 'This employee has no Smart Geo attendance.', 400)
    today = timezone.localdate()
    if working_date > today or working_date < today - timedelta(days=rules.get('direct_correction_lookback_days')):
        raise AutoApiError('INVALID_DATE', f'Corrections can cover the last {rules.get('direct_correction_lookback_days')} days only.', 400)
    clean = corrections._validate_payload(kind, payload)
    event_id = clean.get('eventId')
    if event_id is not None and not AutoAttendanceEvent.objects.filter(pk=_as_uuid(event_id), employee=employee, working_date=working_date).exists():
        raise AutoApiError('INVALID_CORRECTION', 'The correction is not valid.', 400)
    row = corrections.append_correction(
        employee=employee, working_date=working_date, kind=kind, payload=clean, reason=reason, basis_revision=basis_revision,
        created_by=admin, ip_address=ip_address,
    )
    audit.record(admin, 'auto_attendance_direct_correction', object_id=row.pk,
                 changes={'employee_id': str(employee.pk), 'kind': kind, 'working_date': str(working_date)}, ip_address=ip_address)
    return row


def _as_uuid(value: str):
    import uuid
    try:
        return uuid.UUID(value)
    except ValueError:
        raise AutoApiError('INVALID_CORRECTION', 'The correction is not valid.', 400)


def rejection_rows(queryset) -> list[dict]:
    """Rejected-event traces for support (no coordinates are held)."""
    return [
        {'id': str(r.pk), 'eventId': str(r.event_id) if r.event_id else None, 'code': r.code, 'detectedAtMs': r.detected_at_ms,
         'attempts': r.attempts, 'firstSeenAt': r.first_seen_at, 'lastSeenAt': r.last_seen_at}
        for r in queryset
    ]
