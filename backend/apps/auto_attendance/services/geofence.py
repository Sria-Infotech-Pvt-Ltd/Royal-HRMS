"""Branch geofence history. The live geofence stays on Branch; this records what it was."""
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.auto_attendance.models import BranchGeofenceVersion
from apps.auto_attendance.services import rules



class GeofenceNotConfigured(Exception):
    """The branch has no usable geofence (coordinates or radius missing, or geofencing switched off)."""


def _live_values(branch) -> tuple:
    has_fence = bool(branch.geofencing_enabled) and branch.latitude is not None and branch.longitude is not None
    radius = int(branch.allowed_radius_meters or 0)
    if not has_fence or radius <= 0:
        raise GeofenceNotConfigured(f'Branch {branch.pk} has no active geofence configured.')
    return Decimal(branch.latitude).quantize(Decimal('0.0000001')), Decimal(branch.longitude).quantize(Decimal('0.0000001')), radius


@transaction.atomic
def current_version(branch) -> BranchGeofenceVersion:
    """The open geofence version for `branch`, creating a new one (and closing the old) if the live values changed."""
    latitude, longitude, radius = _live_values(branch)
    open_version = BranchGeofenceVersion.objects.select_for_update().filter(branch=branch, valid_to__isnull=True).first()
    if open_version is not None and (open_version.latitude, open_version.longitude, open_version.radius_meters, open_version.is_active) == (latitude, longitude, radius, True):
        return open_version
    now = timezone.now()
    if open_version is not None:
        open_version.valid_to = now
        open_version.save(update_fields=['valid_to', 'updated_at'])
    return BranchGeofenceVersion.objects.create(
        branch=branch, latitude=latitude, longitude=longitude, radius_meters=radius, is_active=True,
        timezone=rules.get('default_timezone'), effective_from=now,
    )


def is_configured(branch) -> bool:
    """True when the branch currently has a usable live geofence (coordinates, radius and the switch)."""
    try:
        _live_values(branch)
    except GeofenceNotConfigured:
        return False
    return True


@transaction.atomic
def close_open_version(branch) -> bool:
    """Geofencing was switched off or the coordinates cleared: end the open version (an end time only; its values and every
    old event stay exactly as they were). Nobody is marked absent or outside because of this; the branch simply has no active
    fence until HR sets one again, so no daily verification is requested and no reminder is sent for it."""
    open_version = BranchGeofenceVersion.objects.select_for_update().filter(branch=branch, valid_to__isnull=True).first()
    if open_version is None:
        return False
    open_version.valid_to = timezone.now()
    open_version.save(update_fields=['valid_to', 'updated_at'])
    return True


def sync_branch(branch_id) -> str:
    """Bring this app's geofence history in line with the branch's live geofence, right after HR saved it.

    Returns 'created' / 'unchanged' / 'closed' / 'skipped'. Only relevant when the feature is on and the branch is
    monitored (or still has an open version to close); otherwise nothing is written.
    """
    from apps.auto_attendance.models import AutoAttendanceSettings, EmployeeAutoEligibility
    from apps.branch.models import Branch

    if not AutoAttendanceSettings.load().is_enabled:
        return 'skipped'
    branch = Branch.objects.filter(pk=branch_id).first()
    if branch is None:
        return 'skipped'
    has_open = BranchGeofenceVersion.objects.filter(branch=branch, valid_to__isnull=True).exists()
    if not has_open and not EmployeeAutoEligibility.objects.filter(monitoring_branch=branch, effective_to__isnull=True).exists():
        return 'skipped'
    try:
        before = BranchGeofenceVersion.objects.filter(branch=branch, valid_to__isnull=True).values_list('pk', flat=True).first()
        version = current_version(branch)
        return 'unchanged' if version.pk == before else 'created'
    except GeofenceNotConfigured:
        return 'closed' if close_open_version(branch) else 'unchanged'


def sweep_all_branches() -> dict:
    """Safety net for changes that bypass save signals (bulk queryset updates, a missed or failed sync, an outage)."""
    from apps.auto_attendance.models import EmployeeAutoEligibility

    branch_ids = set(EmployeeAutoEligibility.objects.filter(effective_to__isnull=True).values_list('monitoring_branch_id', flat=True))
    branch_ids |= set(BranchGeofenceVersion.objects.filter(valid_to__isnull=True).values_list('branch_id', flat=True))
    outcome = {'created': 0, 'closed': 0, 'failed': 0}
    for branch_id in branch_ids:
        try:
            result = sync_branch(branch_id)
        except Exception:  # noqa: BLE001 - one branch must not stop the others
            import logging
            logging.getLogger(__name__).exception('Geofence sweep failed for branch %s', branch_id)
            outcome['failed'] += 1
            continue
        if result in outcome:
            outcome[result] += 1
    return outcome
