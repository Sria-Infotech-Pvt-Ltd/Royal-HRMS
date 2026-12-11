"""Branch geofence history. The live geofence stays on Branch; this records what it was."""
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.auto_attendance.models import BranchGeofenceVersion

DEFAULT_TIMEZONE = 'Asia/Kolkata'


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
        timezone=DEFAULT_TIMEZONE, effective_from=now,
    )
