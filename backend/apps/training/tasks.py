"""Daily: remind employees of training due soon, and tell them once when it is overdue."""
import datetime
import logging

from celery import shared_task
from django.utils import timezone

logger = logging.getLogger(__name__)

REMIND_DAYS_BEFORE = 3


def send_deadline_notifications(today=None) -> dict:
    from apps.notifications.signals import _notify
    from apps.training.models import TrainingAssignment
    today = today or timezone.localdate()
    now = timezone.now()
    open_states = (TrainingAssignment.STATUS_ASSIGNED, TrainingAssignment.STATUS_IN_PROGRESS)
    base = TrainingAssignment.objects.filter(status__in=open_states, due_date__isnull=False,
                                             course__archived_at__isnull=True).select_related('course', 'employee')
    reminded = overdue = 0
    for a in base.filter(deadline_reminder_sent_at__isnull=True, due_date__gte=today,
                         due_date__lte=today + datetime.timedelta(days=REMIND_DAYS_BEFORE)):
        days = (a.due_date - today).days
        when = 'today' if days == 0 else f'in {days} day(s) ({a.due_date:%d %b})'
        _notify(a.employee, 'Training Due Soon', f'Your training "{a.course.title}" is due {when}.',
                'training_due', 'training', str(a.pk))
        a.deadline_reminder_sent_at = now
        a.save(update_fields=['deadline_reminder_sent_at', 'updated_at'])
        reminded += 1
    for a in base.filter(overdue_notified_at__isnull=True, due_date__lt=today):
        _notify(a.employee, 'Training Overdue',
                f'Your training "{a.course.title}" was due on {a.due_date:%d %b %Y}. Please complete it.',
                'training_overdue', 'training', str(a.pk))
        a.overdue_notified_at = now
        a.save(update_fields=['overdue_notified_at', 'updated_at'])
        overdue += 1
    return {'reminded': reminded, 'overdue': overdue}


@shared_task(name='apps.training.tasks.training_deadline_notifications')
def training_deadline_notifications():
    from apps.tenants.utils import run_for_all_tenants
    return run_for_all_tenants(send_deadline_notifications, 'training_deadline_notifications',
                               required_module='training')


# ── HLS conversion (routed to settings.TRAINING_HLS_QUEUE — see CELERY_TASK_ROUTES) ──

LOCK_BUSY_RETRY_SECONDS = 60
LOCK_BUSY_MAX_RETRIES = 180          # waits up to ~3 h for the conversion ahead of it


@shared_task(bind=True, name='apps.training.tasks.convert_training_video_hls', ignore_result=True,
             max_retries=LOCK_BUSY_MAX_RETRIES)
def convert_training_video_hls(self, schema: str, material_id: str):
    """Convert one MinIO training video to HLS in company `schema`. Only one conversion runs at a
    time (ConversionLock); a message that finds the lock busy waits and tries again."""
    import os
    from django.conf import settings
    from django_tenants.utils import schema_context
    from apps.tenants.models import Client
    from apps.training import hls

    # Hard guarantee that FFmpeg only runs in the dedicated video worker (started with
    # ROYALHRMS_VIDEO_WORKER=1), whatever queues another worker happens to consume.
    if os.environ.get('ROYALHRMS_VIDEO_WORKER') != '1' and not self.request.is_eager:
        logger.warning('HLS conversion received outside the video worker; sent back to its queue')
        raise self.retry(countdown=LOCK_BUSY_RETRY_SECONDS, queue=settings.TRAINING_HLS_QUEUE)
    if not Client.objects.filter(schema_name=schema).exists():
        logger.warning('HLS conversion skipped: unknown company schema')
        return 'skipped'
    lock = hls.ConversionLock()
    if not lock.acquire():
        raise self.retry(countdown=LOCK_BUSY_RETRY_SECONDS)
    try:
        with schema_context(schema):
            result = hls.convert_material(material_id, lock)
    finally:
        lock.release()
    if result == 'retry':                               # transient failure, bounded by TRAINING_HLS_MAX_ATTEMPTS
        with schema_context(schema):
            hls.enqueue(schema, material_id, countdown=300)
    logger.info('HLS conversion %s: %s', material_id, result)
    return result


def _recover_conversions() -> dict:
    from apps.training import hls
    return hls.recover_stale()


@shared_task(name='apps.training.tasks.recover_training_video_conversions', ignore_result=True)
def recover_training_video_conversions():
    from django.conf import settings
    if not getattr(settings, 'TRAINING_HLS_CONVERT', False):
        return {}
    from apps.tenants.utils import run_for_all_tenants
    return run_for_all_tenants(_recover_conversions, 'recover_training_video_conversions',
                               required_module='training')
