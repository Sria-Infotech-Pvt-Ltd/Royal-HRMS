"""Server-sent backup for the daily face-verification reminder (the phone's own local reminders stay the first line).

Every minute: for each employee who arrived, is believed inside, has not done today's face check, and is still covered (enabled,
active device, consent, not on leave, holiday, weekly off or approved work from home), send a generic push when
- the first delay after arrival has passed, and
- the repeat interval since the last push has passed, and
- fewer than the daily maximum have been sent.
All of it is rule-controlled and off by default. The push text carries no name, place or attendance detail.
"""
import logging
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.auto_attendance.models import AutoAttendanceSettings, AutoDailySummary, AutoPushLog, AutoPushToken
from apps.auto_attendance.services import consent, push_sender, rules
from apps.auto_attendance.services.reminders import _is_pending, _still_applicable

logger = logging.getLogger(__name__)
DATA = {'type': 'VERIFY_FACE'}   # the app opens the face-check screen for this


def _due(employee, working_date, anchor, now) -> bool:
    sent = list(AutoPushLog.objects.filter(employee=employee, working_date=working_date).order_by('-sent_at').values_list('sent_at', flat=True))
    if len(sent) >= rules.get('push_max_per_day') or now < anchor + timedelta(minutes=rules.get('push_first_delay_minutes')):
        return False
    return not sent or now >= sent[0] + timedelta(minutes=rules.get('push_repeat_minutes'))


def _claim(employee, working_date, anchor, now):
    """Reserve the next push inside a lock so two workers can never send the same reminder. Returns (token, log) or None."""
    with transaction.atomic():
        token = AutoPushToken.objects.select_for_update().filter(employee=employee).first()
        if token is None or not _due(employee, working_date, anchor, now):
            return None
        return token.token, AutoPushLog.objects.create(employee=employee, working_date=working_date, sent_at=now)


def _send_one(sender, summary, today, now) -> str | None:
    employee = summary.employee
    if not (_is_pending(summary, today) and _still_applicable(employee, today)) or consent.blocks(employee):
        return None
    claim = _claim(employee, today, summary.first_observed_at, now)
    if claim is None:
        return None
    token, log = claim
    outcome = sender.send(token, rules.get('push_title'), rules.get('push_body'), DATA)
    AutoPushLog.objects.filter(pk=log.pk).update(outcome=outcome, updated_at=timezone.now())
    if outcome == push_sender.INVALID_TOKEN:
        AutoPushToken.objects.filter(employee=employee, token=token).delete()   # the phone no longer has this address
    return outcome


def run(now=None) -> dict:
    config = AutoAttendanceSettings.load()
    if not (config.is_enabled and rules.get('push_reminders_enabled')):
        return {'skipped': 'PUSH_OFF'}
    sender = push_sender.get_sender()
    if sender is None:
        return {'skipped': 'PUSH_NOT_CONFIGURED'}
    now, today = now or timezone.now(), timezone.localdate()
    counts = {push_sender.SENT: 0, push_sender.FAILED: 0, push_sender.INVALID_TOKEN: 0}
    pending = AutoDailySummary.objects.filter(working_date=today, first_observed_at__isnull=False).select_related('employee')
    for summary in pending:
        try:
            outcome = _send_one(sender, summary, today, now)
        except Exception:  # noqa: BLE001 - one employee must not stop the run; no personal data in the log
            logger.exception('Push reminder failed for one employee')
            continue
        if outcome:
            counts[outcome] += 1
    return counts
