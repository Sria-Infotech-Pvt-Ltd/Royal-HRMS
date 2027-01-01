"""The hourly job for scheduled confirmations and for letters that could not be sent. The first try starts right after Apply (services_confirmation)."""
from __future__ import annotations

import logging

from celery import shared_task

logger = logging.getLogger(__name__)


@shared_task
def process_confirmations() -> dict:
    from apps.accounts.services_confirmation import apply_due_confirmations
    from apps.accounts.services_confirmation_delivery import retry_undelivered

    counts = {**apply_due_confirmations(), 'letters': retry_undelivered()}
    if counts['applied'] or counts['failed'] or any(counts['letters'].values()):
        logger.info('Confirmations processed: %s', counts)
    return counts
