"""Daily: goal overdue marking/notice (Performance Management) and appraisal deadline
reminders (Appraisal Cycles) — each only for companies with that module."""
import datetime
import logging

from celery import shared_task
from django.utils import timezone

logger = logging.getLogger(__name__)

REMIND_DAYS_BEFORE = 2


def mark_overdue_goals(today=None) -> dict:
    from apps.notifications.signals import _notify
    from apps.performance.models import Goal
    today = today or timezone.localdate()
    n = 0
    qs = Goal.objects.filter(status__in=(Goal.STATUS_NOT_STARTED, Goal.STATUS_IN_PROGRESS),
                             due_date__lt=today).select_related('employee')
    for g in qs:
        g.status = Goal.STATUS_OVERDUE
        update = ['status', 'updated_at']
        if g.overdue_notified_at is None:
            _notify(g.employee, 'Goal Overdue', f'Your goal "{g.title}" was due on {g.due_date:%d %b %Y}.',
                    'performance_goal_overdue', 'performance', str(g.pk))
            g.overdue_notified_at = timezone.now()
            update.append('overdue_notified_at')
        g.save(update_fields=update)
        n += 1
    return {'overdue': n}


def send_appraisal_reminders(today=None) -> dict:
    """One reminder per appraisal per stage, from REMIND_DAYS_BEFORE days before that stage's deadline."""
    from apps.notifications.signals import _notify
    from apps.performance.models import Appraisal, AppraisalCycle
    today = today or timezone.localdate()
    horizon = today + datetime.timedelta(days=REMIND_DAYS_BEFORE)
    sent = 0
    qs = Appraisal.objects.filter(cycle__status=AppraisalCycle.STATUS_ACTIVE,
                                  stage__in=(Appraisal.STAGE_SELF, Appraisal.STAGE_MANAGER, Appraisal.STAGE_FINAL)) \
        .select_related('cycle', 'employee', 'manager', 'final_reviewer')
    for a in qs:
        if a.reminder_stage == a.stage:
            continue
        c = a.cycle
        deadline, who = {
            Appraisal.STAGE_SELF: (c.self_review_deadline, a.employee),
            Appraisal.STAGE_MANAGER: (c.manager_review_deadline, a.manager),
            Appraisal.STAGE_FINAL: (c.final_review_deadline, a.final_reviewer),
        }[a.stage]
        if deadline is None or deadline > horizon or who is None:
            continue
        what = 'your self-review' if a.stage == Appraisal.STAGE_SELF else f'the review of {a.employee.full_name}'
        _notify(who, 'Appraisal Deadline', f'Please complete {what} for "{c.name}" by {deadline:%d %b %Y}.',
                'appraisal_deadline', 'appraisal', str(a.pk))
        a.reminder_stage = a.stage
        a.save(update_fields=['reminder_stage', 'updated_at'])
        sent += 1
    return {'reminded': sent}


@shared_task(name='apps.performance.tasks.performance_daily')
def performance_daily():
    from apps.tenants.utils import run_for_all_tenants
    return {
        'goals': run_for_all_tenants(mark_overdue_goals, 'performance_overdue_goals', required_module='performance'),
        'appraisals': run_for_all_tenants(send_appraisal_reminders, 'appraisal_deadline_reminders',
                                          required_module='appraisal'),
    }
