"""Server-side trace of terminally rejected events (see AutoRejectedEvent). Best effort: it must never change the answer
the device receives, so a failure here is logged and swallowed."""
import logging

from django.db import DatabaseError, IntegrityError, transaction
from django.db.models import F
from django.utils import timezone

from apps.auto_attendance.models import AutoRejectedEvent

logger = logging.getLogger(__name__)


def record_rejection(employee, device, *, event_id, code: str, detected_at_ms=None, content_hash: str = '') -> None:
    now = timezone.now()
    try:
        with transaction.atomic():
            if _bump(employee, event_id, code, device, content_hash, now):
                return
            try:
                with transaction.atomic():
                    AutoRejectedEvent.objects.create(
                        employee=employee, device=device, event_id=event_id, code=code[:48], detected_at_ms=detected_at_ms,
                        content_hash=content_hash, last_seen_at=now,
                    )
            except IntegrityError:  # a concurrent retry created it first
                _bump(employee, event_id, code, device, content_hash, now)
    except DatabaseError:
        logger.exception('Smart Geo rejected event could not be recorded')


def _bump(employee, event_id, code, device, content_hash, now) -> bool:
    """Count a repeat on the existing row. Events with no valid id share one row per employee and code, so a flood of
    malformed events cannot create a row each."""
    matching = AutoRejectedEvent.objects.filter(employee=employee, code=code[:48])
    matching = matching.filter(event_id=event_id) if event_id else matching.filter(event_id__isnull=True)
    return bool(matching.update(
        attempts=F('attempts') + 1, last_seen_at=now, device=device, content_hash=content_hash, updated_at=now,
    ))
