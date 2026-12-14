"""Retention of Smart Geo evidence. Runs nightly; does nothing until an administrator sets the retention rules.

What it removes, and only that:
- exact coordinates and accuracy of old events (set to NULL; the event itself, its time, type, status and the day's summary stay);
- rejected-event records, once old enough.
Never touched: official attendance, summaries, approvals, audit entries, consent history.

An erase can never reach a day that can still be corrected or compared: services/rules.py refuses a retention shorter than the longest
correction window plus a week, and this job applies the same floor again. The database trigger on the event table allows
exactly this one change (coordinates to NULL) and refuses every other update and any delete.
"""
import logging
from datetime import timedelta

from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import AuditLog
from apps.auto_attendance.models import AutoAttendanceEvent, AutoRejectedEvent
from apps.auto_attendance.services import audit, rules

logger = logging.getLogger(__name__)
MAX_STEPS = 50  # a run is bounded; the next night continues


def _location_cutoff(today):
    days = rules.get('location_retention_days')
    return today - timedelta(days=max(days, rules.retention_floor_days())) if days else None


def _rejected_cutoff(now):
    days = rules.get('rejected_retention_days')
    return now - timedelta(days=max(days, rules.retention_floor_days())) if days else None


def _located(cutoff, branch_id=None):
    queryset = AutoAttendanceEvent.objects.filter(working_date__lt=cutoff).filter(
        Q(latitude__isnull=False) | Q(longitude__isnull=False) | Q(accuracy_meters__isnull=False))
    return queryset.filter(branch_id=branch_id) if branch_id is not None else queryset


def _erase_coordinates(cutoff, batch: int) -> int:
    erased = 0
    for _ in range(MAX_STEPS):
        ids = list(_located(cutoff).values_list('pk', flat=True)[:batch])
        if not ids:
            break
        erased += AutoAttendanceEvent.objects.filter(pk__in=ids).update(latitude=None, longitude=None, accuracy_meters=None)
    return erased


def _delete_rejected(cutoff, batch: int) -> int:
    deleted = 0
    for _ in range(MAX_STEPS):
        ids = list(AutoRejectedEvent.objects.filter(last_seen_at__lt=cutoff).values_list('pk', flat=True)[:batch])
        if not ids:
            break
        deleted += AutoRejectedEvent.objects.filter(pk__in=ids).delete()[0]
    return deleted


def run() -> dict:
    """One retention pass. Safe to repeat. Writes one audit entry when it changed anything."""
    now, batch = timezone.now(), rules.get('retention_batch_size')
    location_cutoff, rejected_cutoff = _location_cutoff(timezone.localdate()), _rejected_cutoff(now)
    result = {
        'coordinatesErased': _erase_coordinates(location_cutoff, batch) if location_cutoff else 0,
        'rejectedDeleted': _delete_rejected(rejected_cutoff, batch) if rejected_cutoff else 0,
    }
    if any(result.values()):
        audit.record(None, 'auto_attendance_retention_run', object_id='1', changes=result)
        logger.info('smart geo retention: %s', result)
    return result


def preview(branch_id=None) -> dict:
    """What the next run would remove, without removing anything. Counts are limited to a branch for branch-scoped managers."""
    location_cutoff, rejected_cutoff = _location_cutoff(timezone.localdate()), _rejected_cutoff(timezone.now())
    last = AuditLog.objects.filter(action='auto_attendance_retention_run').order_by('-created_at').first()
    if rejected_cutoff is None:
        rejected = 0
    elif branch_id is not None:
        rejected = None  # rejected records carry no branch, so a branch-scoped manager is not shown the organisation-wide count
    else:
        rejected = AutoRejectedEvent.objects.filter(last_seen_at__lt=rejected_cutoff).count()
    return {
        'locationRetentionDays': rules.get('location_retention_days'), 'rejectedRetentionDays': rules.get('rejected_retention_days'),
        'minimumRetentionDays': rules.retention_floor_days(),
        'coordinatesToErase': _located(location_cutoff, branch_id).count() if location_cutoff else 0,
        'coordinatesCutoffDate': location_cutoff.isoformat() if location_cutoff else None,
        'rejectedToDelete': rejected,
        'lastRunAt': last.created_at if last else None, 'lastRun': last.changes if last else None,
    }
