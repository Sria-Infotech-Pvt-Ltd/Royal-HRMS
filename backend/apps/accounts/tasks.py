"""
Accounts Celery tasks.

Dispatched on-demand from onboarding views (via transaction.on_commit) —
not part of CELERY_BEAT_SCHEDULE; each onboarding submission enqueues its
own one-off HR-notification delivery.
"""
from __future__ import annotations

import logging

from celery import shared_task

from core.template_context import onboarding_portal_url

logger = logging.getLogger(__name__)


@shared_task(bind=True, max_retries=3, default_retry_delay=300)
def send_onboarding_submitted_notification_task(self, schema_name, user_id):
    """
    Notify HR that the user identified by `user_id` submitted their
    onboarding wizard. `schema_name` is the dispatching company's schema
    (captured at request time — the worker executing this task has no
    tenant of its own, see apps.tenants.utils.run_in_tenant).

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
    from apps.tenants.utils import run_in_tenant

    def _do():
        try:
            submitter = User.objects.get(pk=user_id)

            company      = Company.objects.first()
            company_name = company.company_name if company else ''
            portal_url   = onboarding_portal_url(company)
            email_context = {
                'candidate_name':  submitter.full_name or submitter.email,
                'candidate_email': submitter.email,
                'company_name':    company_name,
                'portal_url':      portal_url,
            }

            if submitter.hr_id:
                hr_user = User.objects.filter(pk=submitter.hr_id, is_active=True).first()
                hr_targets = [(hr_user.email, hr_user.full_name or 'HR')] if hr_user and hr_user.email else []
            else:
                hr_targets = [
                    (email, 'HR Team')
                    for email in User.objects.filter(
                        role__role_permissions__permission__codename='onboarding.approve',
                        is_active=True,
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

    try:
        return run_in_tenant(schema_name, _do)
    except Exception as exc:
        logger.error(
            'send_onboarding_submitted_notification_task failed for %s: %s',
            user_id, exc, exc_info=True,
        )
        raise self.retry(exc=exc)


@shared_task(bind=True, max_retries=3, default_retry_delay=300)
def send_onboarding_approved_notification_task(self, schema_name, user_id, assigned_assessment_ids=None, has_pending=False):
    """
    Background delivery for the "onboarding approved" email plus one
    "assessment assigned" email per newly-assigned assessment. `schema_name`
    is the dispatching company's schema (see apps.tenants.utils.run_in_tenant).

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
    from apps.tenants.utils import run_in_tenant

    def _do():
        try:
            target       = User.objects.get(pk=user_id)
            company      = Company.objects.first()
            company_name = company.company_name if company else ''
            portal_url   = onboarding_portal_url(company)
            assessments_portal_url = onboarding_portal_url(company, '/onboarding/assessments')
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

    try:
        return run_in_tenant(schema_name, _do)
    except Exception as exc:
        logger.error(
            'send_onboarding_approved_notification_task failed for %s: %s',
            user_id, exc, exc_info=True,
        )
        raise self.retry(exc=exc)


@shared_task(bind=True, max_retries=3, default_retry_delay=60)
def delete_replaced_profile_photo_task(self, name):
    """Removes a replaced / removed profile photo from storage after the request has
    answered, so the user does not wait for the storage (Cloudinary) round trip.
    `name` is the stored file name (already tenant-prefixed); no tenant context needed."""
    from apps.accounts.models import User
    try:
        User._meta.get_field('profile_photo').storage.delete(name)
    except Exception as exc:  # noqa: BLE001 — retried; a leftover file is harmless
        logger.warning('Could not delete old profile photo %s: %s', name, exc)
        raise self.retry(exc=exc)
