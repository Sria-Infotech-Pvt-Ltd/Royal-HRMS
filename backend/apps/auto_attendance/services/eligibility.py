"""Employee eligibility: current state and the historical timeline used by ingestion and the calculation engine."""
from django.db import transaction
from django.utils import timezone

from apps.accounts.services_time_exclusion import EXCLUDED_EMPLOYEE_MESSAGE, is_time_excluded
from apps.auto_attendance.models import AutoAttendanceSettings, EmployeeAutoEligibility
from apps.auto_attendance.services.errors import AutoApiError
from apps.auto_attendance.services.ingest_policy import clock_skew_tolerance_ms


def current_row(employee_id) -> EmployeeAutoEligibility | None:
    return EmployeeAutoEligibility.objects.filter(employee_id=employee_id, effective_to__isnull=True).select_related('monitoring_branch').first()


def is_currently_eligible(employee) -> bool:
    row = current_row(employee.pk)
    return bool(employee.is_available and row is not None and row.is_enabled and not is_time_excluded(employee))


def history_transitions(employee_id) -> list[dict]:
    """Eligibility transitions in time order: [{'effective_at_ms', 'is_active'}] (BASELINE provenance)."""
    rows = EmployeeAutoEligibility.objects.filter(employee_id=employee_id).order_by('effective_from', 'created_at')
    return [{'effective_at_ms': int(row.effective_from.timestamp() * 1000), 'is_active': row.is_enabled} for row in rows]


def evaluate_at(transitions: list[dict], at_ms: int, tolerance_ms: int | None = None) -> str:
    """'eligible' | 'ineligible' | 'unknown' | 'boundary' at the ORIGINAL detection time (BASELINE provenance:
    before the first transition the state is unknown, never fabricated)."""
    if tolerance_ms is None:
        tolerance_ms = clock_skew_tolerance_ms()
    if not transitions:
        return 'unknown'
    first = transitions[0]['effective_at_ms']
    if at_ms < first:
        return 'boundary' if first - at_ms <= tolerance_ms else 'unknown'
    for item in transitions:
        if abs(at_ms - item['effective_at_ms']) <= tolerance_ms:
            return 'boundary'
    state = transitions[0]['is_active']
    for item in transitions:
        if item['effective_at_ms'] <= at_ms:
            state = item['is_active']
    return 'eligible' if state else 'ineligible'


@transaction.atomic
def set_eligibility(
    employee, *, is_enabled: bool, branch, changed_by, reason: str, mode: str = EmployeeAutoEligibility.MODE_SHADOW, keep_live: bool = False,
) -> EmployeeAutoEligibility:
    """Close the open row and append a new one. History is never rewritten.

    `mode='live'` is refused unless the LIVE master switch and the organisation's face flag are both on
    (LIVE_MODE_DESIGN.md D3). Turning an employee back to shadow is always allowed.
    """
    if mode not in dict(EmployeeAutoEligibility.MODE_CHOICES):
        raise AutoApiError('INVALID_MODE', 'Unknown eligibility mode.')
    # keep_live: the person is ALREADY live and only another detail (the branch) changes, so the switch checks are not repeated.
    if mode == EmployeeAutoEligibility.MODE_LIVE and is_enabled and not keep_live:
        from apps.auto_attendance.services.live_guards import daily_verification_covers_auto
        if not AutoAttendanceSettings.load().live_enabled:
            raise AutoApiError('LIVE_NOT_ENABLED', 'The LIVE switch is off.', 409)
        if not daily_verification_covers_auto():
            raise AutoApiError('LIVE_FACE_POLICY_OFF', 'The daily face verification is not set to cover automatic punches.', 409)
    if is_enabled and is_time_excluded(employee):
        raise AutoApiError('TIME_EXCLUDED', EXCLUDED_EMPLOYEE_MESSAGE, 409)
    now = timezone.now()
    open_row = (
        EmployeeAutoEligibility.objects.select_for_update().filter(employee=employee, effective_to__isnull=True).first()
    )
    if open_row is not None:
        if open_row.is_enabled == is_enabled and open_row.monitoring_branch_id == branch.pk and open_row.mode == mode:
            return open_row
        open_row.effective_to = now
        open_row.save(update_fields=['effective_to', 'updated_at'])
    return EmployeeAutoEligibility.objects.create(
        employee=employee, is_enabled=is_enabled, mode=mode, monitoring_branch=branch, effective_from=now,
        changed_by=changed_by, reason=reason[:300],
    )
