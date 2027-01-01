"""
Accounts Celery tasks.

Dispatched on-demand from onboarding views (via transaction.on_commit) —
not part of CELERY_BEAT_SCHEDULE; each onboarding submission enqueues its
own one-off HR-notification delivery.
"""
from __future__ import annotations

from core.access import users_with_permission
import logging

from celery import shared_task

logger = logging.getLogger(__name__)


# Bulk employee import tasks live in tasks_employee_import.py; imported here so Celery's task discovery registers them.
from apps.accounts.tasks_employee_import import (  # noqa: E402,F401
    purge_old_import_jobs, requeue_stale_import_invites, requeue_stale_import_jobs, run_employee_import_job, send_import_invite,
)
from apps.accounts.tasks_position_change import apply_due_position_changes  # noqa: E402,F401
from apps.accounts.tasks_confirmation import process_confirmations  # noqa: E402,F401


@shared_task(bind=True, max_retries=3, default_retry_delay=300)
def send_onboarding_submitted_notification_task(self, user_id):
    """
    Notify HR that the user identified by `user_id` submitted their
    onboarding wizard.

    Re-derives the HR recipient list fresh in the worker — same rule the
    synchronous path used (the submitter's assigned HR if set, otherwise
    everyone holding onboarding.approve) — rather than trusting a list
    resolved back at request time, which could be stale by the time this
    task actually runs.

    Retries (up to 3, 5 min apart) only cover the setup phase (fetching the
    submitter/HR targets); once the send loop starts, a failed recipient is
    logged and skipped so the rest still go out, and a retry can never
    re-send to someone who already received it.
    """
    from apps.accounts.models import Company, User
    from apps.accounts.utils import send_template_email

    try:
        try:
            submitter = User.objects.get(pk=user_id)

            company      = Company.objects.first()
            company_name = company.company_name if company else ''
            portal_url   = (company.portal_url if company else '') or ''
            email_context = {
                'candidate_name':  submitter.full_name or submitter.email,
                'candidate_email': submitter.email,
                'company_name':    company_name,
                'portal_url':      portal_url,
            }

            if submitter.hr_id:
                hr_user = User.objects.filter(pk=submitter.hr_id, is_active=True, login_disabled=False).first()
                hr_targets = [(hr_user.email, hr_user.full_name or 'HR')] if hr_user and hr_user.email else []
            else:
                hr_targets = [
                    (email, 'HR Team')
                    for email in User.objects.filter(
                        users_with_permission('onboarding.approve'),
                        is_active=True, login_disabled=False,
                    ).exclude(email='').values_list('email', flat=True)
                ]
        except User.DoesNotExist:
            logger.warning(
                'send_onboarding_submitted_notification_task: user %s no longer exists — skipping.',
                user_id,
            )
            return {'user_id': user_id, 'status': 'skipped_missing'}

        sent = 0
        for recipient_email, hr_name in hr_targets:
            try:
                send_template_email(
                    recipient_email=recipient_email,
                    template_name='onboarding_submitted',
                    context={**email_context, 'hr_name': hr_name},
                    module='accounts',
                )
                sent += 1
            except Exception as exc:
                logger.error(
                    'Failed to send onboarding_submitted to %s for user %s: %s',
                    recipient_email, email_context['candidate_email'], exc, exc_info=True,
                )

        result = {'user_id': user_id, 'targets': len(hr_targets), 'sent': sent}
        logger.info('send_onboarding_submitted_notification_task completed: %s', result)
        return result
    except Exception as exc:
        logger.error(
            'send_onboarding_submitted_notification_task failed for %s: %s',
            user_id, exc, exc_info=True,
        )
        raise self.retry(exc=exc)


@shared_task
def notify_joining_today():
    """
    Daily side effect for employees whose joining date has arrived: notify the employee, their reporting manager and the
    in-scope HR reviewers (see services_joining_notifications). It writes no status: Employment Stage is derived from the joining
    date, so it is correct even if this never runs. Idempotent per (employee, recipient), with a short catch-up window.
    """
    from apps.accounts.services_joining_notifications import notify_joiners

    result = notify_joiners()
    logger.info('notify_joining_today completed: %s', result)
    return result


@shared_task
def apply_scheduled_employment_actions():
    """
    Phase 5B Task F.1 — the daily job that applies due `EmploymentAction`
    rows (status approved/scheduled, effective_date <= today). Idempotent
    by construction: `apply_employment_action()` itself no-ops on an
    already-`applied` action, so re-running this task (or running it twice
    concurrently) never double-applies an effect. Oldest effective_date
    first, so a run that catches up after downtime applies missed days in
    the order they actually happened, not newest-first.

    One action's failure (e.g. a conflict raised by validate_employment_action)
    is logged and skipped rather than aborting the whole batch — a bad
    action blocking every other employee's due action would be worse than
    reporting it and moving on.
    """
    from apps.accounts.models_actions import EmploymentAction
    from apps.accounts.services_actions import apply_employment_action
    from apps.accounts.services_employment_change import close_if_impossible
    from django.utils import timezone

    due = (
        EmploymentAction.objects
        .filter(
            status__in=[EmploymentAction.STATUS_APPROVED, EmploymentAction.STATUS_SCHEDULED],
            effective_date__lte=timezone.localdate(),
        )
        .select_related('employee', 'action_type')
        .order_by('effective_date', 'created_at')
    )

    applied, failed = 0, []
    for action in due:
        try:
            apply_employment_action(action)
            applied += 1
        except Exception as exc:
            close_if_impossible(action, exc)
            logger.error('apply_scheduled_employment_actions: action %s failed: %s', action.id, exc, exc_info=True)
            failed.append({'action_id': str(action.id), 'error': str(exc)})

    result = {'checked': due.count(), 'applied': applied, 'failed': failed}
    logger.info('apply_scheduled_employment_actions completed: %s', result)
    return result


@shared_task(bind=True, max_retries=3, default_retry_delay=300)
def send_onboarding_approved_notification_task(self, user_id, assigned_assessment_ids=None, has_pending=False):
    """
    Background delivery for the "onboarding approved" email plus one
    "assessment assigned" email per newly-assigned assessment.

    Split out of OnboardingApprovalView.post() so 1-3 sequential SMTP
    round-trips (one per email) never sit in the request/response path —
    on a slow SMTP connection they could exceed the frontend's axios
    timeout even though the approval (and the email) already succeeded,
    making HR see a false failure while the employee is already active.

    Retries (up to 3, 5 min apart) only cover the setup phase (fetching the
    target/company); once the send loop starts, a failed recipient is
    logged and skipped, same as send_onboarding_submitted_notification_task.
    """
    from apps.accounts.models import Company, User
    from apps.accounts.utils import send_template_email
    from apps.assessments.models import Assessment

    try:
        try:
            target       = User.objects.get(pk=user_id)
            company      = Company.objects.first()
            company_name = company.company_name if company else ''
            portal_url   = (company.portal_url if company else '') or ''
            assessments_portal_url = f'{portal_url.rstrip("/")}/onboarding/assessments' if portal_url else ''
            assessments  = list(Assessment.objects.filter(pk__in=assigned_assessment_ids or []))
        except User.DoesNotExist:
            logger.warning(
                'send_onboarding_approved_notification_task: user %s no longer exists — skipping.',
                user_id,
            )
            return {'user_id': user_id, 'status': 'skipped_missing'}

        try:
            send_template_email(
                recipient_email=target.email,
                template_name='onboarding_approved',
                context={
                    'employee_name':    target.full_name,
                    'company_name':     company_name,
                    'employee_id':      target.employee_id or '',
                    'designation':      target.designation or '',
                    'department':       target.department  or '',
                    'date_of_joining':  str(target.date_of_joining) if target.date_of_joining else '',
                    'portal_url':       assessments_portal_url if has_pending else portal_url,
                    'has_assessments':  'true' if has_pending else 'false',
                    'assessment_count': str(len(assessments)),
                },
                module='accounts',
            )
        except Exception as exc:
            logger.error(
                'Failed to send onboarding approval email to %s: %s',
                target.email, exc, exc_info=True,
            )

        sent = 0
        for assessment in assessments:
            try:
                send_template_email(
                    recipient_email=target.email,
                    template_name='assessment_assigned',
                    context={
                        'candidate_name':   target.full_name,
                        'assessment_title': assessment.title,
                        'company_name':     company_name,
                        'portal_url':       assessments_portal_url or portal_url,
                    },
                    module='accounts',
                )
                sent += 1
            except Exception as exc:
                logger.error(
                    'Failed to send assessment_assigned email for "%s" to %s: %s',
                    assessment.title, target.email, exc, exc_info=True,
                )

        result = {'user_id': user_id, 'assessments': len(assessments), 'sent': sent}
        logger.info('send_onboarding_approved_notification_task completed: %s', result)
        return result
    except Exception as exc:
        logger.error(
            'send_onboarding_approved_notification_task failed for %s: %s',
            user_id, exc, exc_info=True,
        )
        raise self.retry(exc=exc)


@shared_task
def expire_stale_hire_drafts():
    """Daily: discard hire drafts untouched for HIRE_DRAFT_EXPIRY_DAYS and release their reserved employee numbers."""
    from apps.accounts.services_hire_drafts import expire_stale_drafts

    count = expire_stale_drafts()
    logger.info('Expired %s stale hire draft(s).', count)
    return count
