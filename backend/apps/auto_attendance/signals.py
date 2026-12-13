"""Keep Smart Geo's geofence history in step with HR's geofence edits, the moment they are saved.

A failure here must never stop HR from saving: it is logged and handed to a retrying task, and the 5-minute reconcile job
sweeps up anything still out of step (including bulk updates, which do not send save signals).
"""
import logging

from django.db import transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

logger = logging.getLogger(__name__)
_SYNCED_FIELDS = {'latitude', 'longitude', 'allowed_radius_meters', 'geofencing_enabled'}


def _schedule_sync(branch_id) -> None:
    if branch_id is None:
        return
    transaction.on_commit(lambda: _run_sync(branch_id))


def _run_sync(branch_id) -> None:
    try:
        from apps.auto_attendance.services.geofence import sync_branch

        sync_branch(branch_id)
    except Exception:  # noqa: BLE001 - never let this reach HR's save
        logger.exception('Smart Geo geofence sync failed for branch %s; it will be retried', branch_id)
        _queue_retry(branch_id)


def _queue_retry(branch_id) -> None:
    try:
        from apps.auto_attendance.tasks import sync_branch_geofence

        sync_branch_geofence.apply_async(args=[branch_id], countdown=60)
    except Exception:  # noqa: BLE001 - the reconcile sweep is the last safety net
        logger.exception('Could not queue the geofence sync retry for branch %s', branch_id)


@receiver(post_save, sender='branch.Branch')
def on_branch_saved(sender, instance, created=False, update_fields=None, **kwargs):
    if update_fields is not None and not (set(update_fields) & _SYNCED_FIELDS):
        return  # a save that cannot have changed the geofence
    _schedule_sync(instance.pk)


@receiver(post_save, sender='attendance.Geofence')
@receiver(post_delete, sender='attendance.Geofence')
def on_geofence_changed(sender, instance, **kwargs):
    _schedule_sync(instance.branch_id)
