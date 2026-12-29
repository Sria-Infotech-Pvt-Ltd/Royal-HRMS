"""Publishing, scheduling and archiving an announcement: the only code that moves one out of draft or notifies anyone.

publish_announcement() is called by the create/publish/update endpoints and by the every-minute beat task. It locks the
announcement row first, so a double click, a retried request and the beat task racing a click all end with exactly one set of
recipient rows and one bell notification per person:
  - already published or archived -> nothing is created; the existing counts are returned (changed=False)
  - publish_at in the future      -> scheduled; nobody is notified yet
  - otherwise                     -> published now: recipients are snapshotted from services_recipients.audience_users(), and
                                     (only when notify_in_app) each new recipient gets one "New Announcement" notification.
The live push and the optional e-mail run only after the transaction commits, so nothing is announced that could still roll back.
"""
from __future__ import annotations

import logging

from django.db import transaction
from django.utils import timezone

from apps.announcements.models import Announcement, AnnouncementRecipient
from apps.announcements.services_recipients import audience_users

logger = logging.getLogger(__name__)

NOTIFICATION_TITLE = 'New Announcement'
NOTIFICATION_TYPE = 'announcement'
_BATCH_SIZE = 1000


class LifecycleError(Exception):
    """The announcement is not in a state that allows the requested change (answered with 409)."""


def announcement_notifications(announcement_id: int):
    """The bell notifications created for this announcement. Matched on type and title as well as the reference, because the
    feedback-request notice reuses module='announcement' with its own ids."""
    from apps.notifications.models import Notification

    return Notification.objects.filter(
        module=NOTIFICATION_TYPE, notification_type=NOTIFICATION_TYPE, title=NOTIFICATION_TITLE, reference_id=str(announcement_id),
    )


def publish_announcement(announcement_id: int, *, actor=None, ip_address: str | None = None, now=None) -> dict:
    """Publish (or schedule) the announcement. Returns {status, changed, recipients, notified, publish_at, published_at}."""
    with transaction.atomic():
        announcement = Announcement.objects.select_for_update().get(pk=announcement_id)
        if announcement.status in (Announcement.STATUS_PUBLISHED, Announcement.STATUS_ARCHIVED):
            return _existing_result(announcement)
        now = now or timezone.now()
        if announcement.publish_at is not None and announcement.publish_at > now:
            return _schedule(announcement, actor, ip_address)
        return _publish_now(announcement, actor, ip_address, now)


def archive_announcement(announcement_id: int, *, actor, ip_address: str | None = None) -> Announcement:
    """Hide a published (or expired) announcement from employees for good. Archiving twice is harmless."""
    with transaction.atomic():
        announcement = Announcement.objects.select_for_update().get(pk=announcement_id)
        if announcement.status == Announcement.STATUS_ARCHIVED:
            return announcement
        if announcement.status != Announcement.STATUS_PUBLISHED:
            raise LifecycleError('Only published announcements can be archived. A draft or scheduled one can be deleted instead.')
        before = announcement.effective_status()
        announcement.status = Announcement.STATUS_ARCHIVED
        announcement.archived_at = timezone.now()
        announcement.archived_by = actor
        announcement.save(update_fields=['status', 'archived_at', 'archived_by', 'updated_at'])
        # Its bell items would only lead to "no longer available" now.
        announcement_notifications(announcement.id).filter(is_read=False).update(is_read=True)
        _audit('announcement_archived', announcement, actor, ip_address, {'status': {'before': before, 'after': announcement.status}})
        return announcement


# ─── Internals ────────────────────────────────────────────────────────────────

def _result(announcement: Announcement, *, changed: bool, recipients: int, notified: int) -> dict:
    return {
        'status':       announcement.status,
        'changed':      changed,
        'recipients':   recipients,
        'notified':     notified,
        'publish_at':   announcement.publish_at.isoformat() if announcement.publish_at else None,
        'published_at': announcement.published_at.isoformat() if announcement.published_at else None,
    }


def _existing_result(announcement: Announcement) -> dict:
    rows = AnnouncementRecipient.objects.filter(announcement=announcement)
    return _result(announcement, changed=False, recipients=rows.count(), notified=rows.filter(notified_at__isnull=False).count())


def _schedule(announcement: Announcement, actor, ip_address: str | None) -> dict:
    changed = announcement.status != Announcement.STATUS_SCHEDULED
    if changed:
        announcement.status = Announcement.STATUS_SCHEDULED
        announcement.published_by = actor or announcement.published_by     # who approved it going out at that time
        announcement.save(update_fields=['status', 'published_by', 'updated_at'])
        _audit('announcement_scheduled', announcement, actor, ip_address, {'publish_at': announcement.publish_at.isoformat()})
    return _result(announcement, changed=changed, recipients=0, notified=0)


def _publish_now(announcement: Announcement, actor, ip_address: str | None, now) -> dict:
    announcement.status = Announcement.STATUS_PUBLISHED
    announcement.published_at = now
    announcement.published_by = actor or announcement.published_by or announcement.posted_by
    announcement.save(update_fields=['status', 'published_at', 'published_by', 'updated_at'])

    recipients = _snapshot_recipients(announcement)
    notifications = _notify_recipients(announcement, now) if announcement.notify_in_app else []
    _audit('announcement_published', announcement, actor, ip_address, {
        'recipients': recipients, 'notified': len(notifications), 'notify_in_app': announcement.notify_in_app,
        'send_email': announcement.send_email,
    })
    should_email = announcement.send_email
    transaction.on_commit(lambda: _after_commit(announcement.id, notifications, should_email))
    logger.info('Announcement %s published to %d people (%d notified in the app).', announcement.id, recipients, len(notifications))
    return _result(announcement, changed=True, recipients=recipients, notified=len(notifications))


def _snapshot_recipients(announcement: Announcement) -> int:
    user_ids = audience_users(announcement).values_list('id', flat=True)
    rows = [AnnouncementRecipient(announcement_id=announcement.id, user_id=user_id) for user_id in user_ids.iterator()]
    # The unique constraint (and the row lock held by the caller) makes a repeat insert a no-op rather than a duplicate.
    AnnouncementRecipient.objects.bulk_create(rows, ignore_conflicts=True, batch_size=_BATCH_SIZE)
    return AnnouncementRecipient.objects.filter(announcement=announcement).count()


def _notify_recipients(announcement: Announcement, now) -> list:
    """One bell notification for every recipient not notified yet, then mark them notified."""
    from apps.notifications.models import Notification

    pending = AnnouncementRecipient.objects.filter(announcement=announcement, notified_at__isnull=True)
    notifications = [
        Notification(
            user_id=user_id, title=NOTIFICATION_TITLE, message=announcement.title, notification_type=NOTIFICATION_TYPE,
            module=NOTIFICATION_TYPE, reference_id=str(announcement.id), created_by_id=announcement.posted_by_id,
        )
        for user_id in pending.values_list('user_id', flat=True)
    ]
    # Notification.id is a client-side uuid4, so every object already has its real primary key for the live push.
    Notification.objects.bulk_create(notifications, batch_size=_BATCH_SIZE)
    from apps.notifications.signals import queue_phone_pushes
    queue_phone_pushes(notifications)   # bulk_create sends no post_save, so the phone push is queued here
    pending.update(notified_at=now)
    return notifications


def _after_commit(announcement_id: int, notifications: list, should_email: bool) -> None:
    if should_email:
        _queue_email(announcement_id)
    from apps.notifications.signals import _push_live

    for notification in notifications:
        _push_live(notification)          # best effort; the 60-second bell poll covers a dead socket


def _queue_email(announcement_id: int) -> None:
    from apps.announcements.tasks import send_announcement_email_task

    try:
        # retry=False + ignore_result=True: apply_async() otherwise subscribes to a Redis result channel nothing reads and retries
        # against it when Redis is down, blocking the request well past the frontend timeout (same fix as the referral dispatch).
        send_announcement_email_task.apply_async(args=[announcement_id], retry=False, ignore_result=True)
    except Exception as exc:
        logger.error('Failed to queue announcement email for %s: %s', announcement_id, exc, exc_info=True)


def _audit(action: str, announcement: Announcement, actor, ip_address: str | None, changes: dict) -> None:
    from apps.accounts.models import AuditLog

    AuditLog.objects.create(
        user=actor, action=action, module='announcements', object_id=str(announcement.pk),
        changes={'title': announcement.title, **changes}, ip_address=ip_address,
    )
