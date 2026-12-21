"""
Performance app Celery tasks.

Registered in CELERY_BEAT_SCHEDULE (config/settings.py) for periodic execution.
"""
from __future__ import annotations

import logging

from celery import shared_task
from django.utils import timezone

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=3, default_retry_delay=300)
def close_expired_review_cycles(self):
    """
    Daily task: an 'active' ReviewCycle is closed once every one of its deadlines (period end, manager review, HR
    calibration, publication) has passed and none of its appraisals is still open. Appraisals that are still open keep
    the cycle active and show as overdue, so a late manager review, calibration or approval can still be finished.
    Closing turns acknowledged appraisals into Completed (services_appraisal_cycle.close_cycle).

    Idempotent: only ever touches cycles still in 'active' status, so a retried or duplicate run is a no-op the second
    time.
    """
    from apps.performance.models import CYCLE_ACTIVE, ReviewCycle
    from apps.performance.services_appraisal_cycle import close_cycle, ready_to_close

    try:
        today = timezone.localdate()
        closed = completed = 0
        for cycle in ReviewCycle.objects.filter(status=CYCLE_ACTIVE):
            if ready_to_close(cycle, today):
                completed += close_cycle(cycle)
                closed += 1
        result = {'date': today.isoformat(), 'closed': closed, 'completed': completed}
        logger.info('close_expired_review_cycles completed: %s', result)
        return result
    except Exception as exc:
        logger.error('close_expired_review_cycles error: %s', exc, exc_info=True)
        raise self.retry(exc=exc)
