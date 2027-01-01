"""
Notifications Celery tasks.

Dispatched on-demand from apps.notifications.signals (via
transaction.on_commit) — not part of CELERY_BEAT_SCHEDULE; each lifecycle
event (leave submitted/approved/rejected/etc.) enqueues its own one-off
email delivery alongside the in-app Notification row the signal already
creates synchronously.
"""
from __future__ import annotations

import logging

from celery import shared_task

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=3, default_retry_delay=300)
def send_lifecycle_email_task(self, user_id, template_name: str, context: dict):
    """
    Background delivery for a single lifecycle-event email (leave
    submitted/approved/rejected/forwarded/cancelled, etc.)

    Takes the recipient's user id (not a User instance) and re-fetches it
    fresh in the worker. `context` is plain lifecycle-event data captured at
    signal-fire time (e.g. old/new status, approver name) — it is inherently
    transient to that event, not something re-derivable from the DB later,
    so it is passed through as-is (all string/primitive values, same as
    every other template-email call in this codebase).

    Retries (up to 3, 5 min apart) only cover fetching the user — nothing
    has been sent yet at that point, so retrying is safe. The actual send
    is delegated to send_template_email, matching every other email path.
    """
    from apps.accounts.models import User
    from apps.accounts.utils import send_template_email
    from apps.notifications.signals import _company_name

    try:
        try:
            user = User.objects.get(pk=user_id)
        except User.DoesNotExist:
            logger.warning(
                'send_lifecycle_email_task: user %s no longer exists — skipping "%s".',
                user_id, template_name,
            )
            return {'user_id': user_id, 'status': 'skipped_missing'}

        if not user.email:
            return {'user_id': user_id, 'status': 'no_email'}
        if user.login_disabled:   # disabled since the e-mail was queued
            return {'user_id': user_id, 'status': 'account_disabled'}

        try:
            send_template_email(
                recipient_email=user.email,
                template_name=template_name,
                context={**context, 'company_name': _company_name()},
                module='notifications',
            )
        except Exception as exc:
            logger.exception('Failed to send lifecycle email "%s" to %s: %s', template_name, user.email, exc)
            return {'user_id': user_id, 'status': 'send_failed'}

        return {'user_id': user_id, 'status': 'sent'}
    except Exception as exc:
        logger.error(
            'send_lifecycle_email_task setup failed for user %s: %s',
            user_id, exc, exc_info=True,
        )
        raise self.retry(exc=exc)


PUSH_BODY_MAX_LENGTH = 120
PUSH_DATA_TYPE = 'NOTIFICATION'


@shared_task(bind=True, max_retries=2, default_retry_delay=60)
def send_phone_push_task(self, notification_id: str):
    """Show a notification on the person's phone (Firebase) as well as in the in-app list.

    Does nothing while Firebase is not configured or the person has no registered phone. A failed send is retried a couple of
    times; an address Firebase reports as dead is deleted. The text is the notification's own title and the start of its message.
    """
    from apps.auto_attendance.models import AutoPushToken
    from apps.auto_attendance.services import push_sender
    from apps.notifications.models import Notification

    sender = push_sender.get_sender()
    if sender is None:
        return 'PUSH_NOT_CONFIGURED'
    notification = Notification.objects.filter(pk=notification_id).first()
    phones = AutoPushToken.objects.filter(employee_id=notification.user_id, employee__login_disabled=False) if notification else AutoPushToken.objects.none()
    token = phones.values_list('token', flat=True).first()
    if not token:
        return 'NO_PHONE'
    body = ' '.join((notification.message or '').split())[:PUSH_BODY_MAX_LENGTH]
    data = {'type': PUSH_DATA_TYPE, 'notification_id': notification.pk, 'module': notification.module,
            'reference_id': notification.reference_id or ''}
    outcome = sender.send(token, notification.title, body, data, channel_id=None)
    if outcome == push_sender.INVALID_TOKEN:
        AutoPushToken.objects.filter(employee_id=notification.user_id, token=token).delete()
    elif outcome == push_sender.FAILED:
        raise self.retry()
    return outcome
