"""Applies approved position changes on their effective date."""
from __future__ import annotations

import logging

from celery import shared_task

logger = logging.getLogger(__name__)


@shared_task
def apply_due_position_changes() -> dict:
    from apps.accounts.services_position_change_apply import apply_due_changes

    counts = apply_due_changes()
    if any(counts.values()):
        logger.info('Position changes due today: %s', counts)
    return counts
