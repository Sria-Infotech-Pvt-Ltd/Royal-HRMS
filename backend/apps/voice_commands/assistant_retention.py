"""
Retention of AI voice-assistant metrics rows (VoiceAssistantEvent): deleted automatically once older than
settings.VOICE_ASSISTANT_EVENT_RETENTION_DAYS (default 90, a user decision). Runs daily from Celery beat
('purge-old-voice-assistant-events' in config/settings.py). Deletes in batches so one run never holds a long lock.
The AuditLog rows of the same steps are not touched - they follow the audit trail's own retention.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)

DEFAULT_RETENTION_DAYS = 90
DELETE_BATCH_SIZE = 1000


def retention_days() -> int:
    days = getattr(settings, 'VOICE_ASSISTANT_EVENT_RETENTION_DAYS', DEFAULT_RETENTION_DAYS)
    return days if isinstance(days, int) and days > 0 else DEFAULT_RETENTION_DAYS


def purge_old_events(batch_size: int = DELETE_BATCH_SIZE) -> int:
    """Deletes every VoiceAssistantEvent older than the retention period, batch_size rows at a time. Returns the count."""
    from apps.voice_commands.models import VoiceAssistantEvent

    cutoff = timezone.now() - timedelta(days=retention_days())
    deleted = 0
    while True:
        ids = list(VoiceAssistantEvent.objects.filter(created_at__lt=cutoff).values_list('pk', flat=True)[:batch_size])
        if not ids:
            break
        deleted += VoiceAssistantEvent.objects.filter(pk__in=ids).delete()[0]
    if deleted:
        logger.info('Voice assistant: deleted %d event rows older than %d days', deleted, retention_days())
    return deleted


@shared_task(name='apps.voice_commands.tasks.purge_old_voice_assistant_events', ignore_result=True)
def purge_old_voice_assistant_events() -> int:
    """Beat task (daily): delete VoiceAssistantEvent rows past VOICE_ASSISTANT_EVENT_RETENTION_DAYS."""
    return purge_old_events()
