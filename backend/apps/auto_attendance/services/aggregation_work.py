"""Durable aggregation work: marking (called in the SAME transaction as the change) and kicking the worker."""
import logging

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from apps.auto_attendance.models import AutoAggregationWork

logger = logging.getLogger(__name__)


def mark_dirty(employee_id, working_date) -> None:
    """Record that (employee, day) needs recalculation. Must be called inside the caller's transaction so a
    committed event always has committed pending work. Bumps `dirty_seq`; an older worker can never clear it."""
    now = timezone.now()
    work, created = AutoAggregationWork.objects.get_or_create(
        employee_id=employee_id, working_date=working_date, defaults={'dirty_seq': 1, 'processed_seq': 0, 'next_attempt_at': now},
    )
    if not created:
        AutoAggregationWork.objects.filter(pk=work.pk).update(
            dirty_seq=F('dirty_seq') + 1, next_attempt_at=now, attempts=0, updated_at=now,
        )
    transaction.on_commit(kick_worker)


def kick_worker() -> None:
    """Best-effort nudge. Correctness never depends on it: the periodic reconcile task also drains pending work."""
    try:
        from apps.auto_attendance.tasks import drain_aggregation_work

        drain_aggregation_work.delay()
    except Exception:  # noqa: BLE001 - a broker outage must not fail ingestion; the reconcile task recovers the work
        logger.warning('Could not enqueue Smart Geo aggregation task; the periodic reconcile will pick the work up')
