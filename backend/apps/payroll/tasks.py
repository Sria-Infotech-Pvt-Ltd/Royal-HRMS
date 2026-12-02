"""
Payroll Celery tasks.

Registered in CELERY_BEAT_SCHEDULE (config/settings.py) for periodic execution.
"""
from __future__ import annotations

import logging

from celery import shared_task

logger = logging.getLogger(__name__)

REMINDER_HOURS = 24


@shared_task(bind=True, max_retries=3, default_retry_delay=300)
def send_payroll_approval_reminders(self):
    """
    Daily task: send a reminder bell + email for every sign-off still waiting
    on its manager (apps.payroll.signoff.pending_signoffs — exactly what that
    manager's Attendance Approval list shows), on cycles created more than
    REMINDER_HOURS ago. Nothing waiting on someone means no email to them.

    Idempotent — re-running sends another reminder, which is the intended
    behaviour for a daily nudge. Does not fire for cycles created less than
    REMINDER_HOURS ago (the initial notification covers those).
    """
    from datetime import timedelta

    from django.utils import timezone

    from apps.payroll.notifications import _notify, _send_email, l1_email_context
    from apps.payroll.signoff import pending_signoffs, signoff_link_html

    try:
        threshold = timezone.now() - timedelta(hours=REMINDER_HOURS)
        pending_rows = pending_signoffs().filter(
            cycle__created_at__lte=threshold,
        ).select_related('manager', 'cycle')

        signoff_link = signoff_link_html() if pending_rows.exists() else ''
        reminded_count = 0
        for row in pending_rows:
            manager, cycle = row.manager, row.cycle
            month_label = cycle.cycle_start.strftime('%B %Y')
            _notify(
                manager,
                'Reminder: Payroll Approval Pending',
                f'Your attendance sign-off for {month_label} payroll is still pending. Please approve at your earliest.',
                str(cycle.id),
            )
            _send_email(manager, 'payroll_l1_approval_required', l1_email_context(manager, cycle, signoff_link))
            reminded_count += 1

        result = {'reminded': reminded_count}
        logger.info('send_payroll_approval_reminders: %s', result)
        return result
    except Exception as exc:
        logger.error('send_payroll_approval_reminders failed: %s', exc, exc_info=True)
        raise self.retry(exc=exc)




@shared_task(bind=True, max_retries=0)
def run_payroll_entry(self, entry_id: str):
    """Create the slips of a claimed Payroll Entry. Safe to run again: finished employees are skipped (see services_payroll_entry)."""
    from apps.payroll.services_payroll_entry import process_entry

    try:
        process_entry(entry_id)
    except Exception:
        logger.exception('Payroll entry %s stopped unexpectedly; it can be resumed.', entry_id)
        raise
