"""
System-wide Email Log — view, and resend an email (sent or failed).

Deliberately its own file, not views.py (already far past the 300-line
convention, 6800+ lines) — mirrors the split pattern used for
views_profile_photo.py.

EmailLog rows are written automatically by apps.accounts.utils.
send_template_email() on every send it makes (see that function) — nothing
here writes a row directly except the resend path, via
apps.accounts.utils.resend_logged_email().
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta

from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from core.pagination import paginate, paginated_data
from core.permissions import has_perm
from core.responses import error, get_client_ip, success

from apps.accounts import services_onboarding as onboarding
from apps.accounts.models import AuditLog, EmailLog, User
from apps.accounts.serializers_email_log import EmailLogDetailSerializer, EmailLogSerializer
from apps.accounts.services_email_resend import INVITE_TEMPLATE, resend_blocked_reason
from apps.accounts.services_smtp_errors import describe_smtp_error
from apps.accounts.utils import resend_logged_email
from apps.accounts.views_reset_password import _can_manage_accounts

logger = logging.getLogger(__name__)

_DENIED = 'You do not have permission to view email logs.'
_RESEND_DENIED = 'You do not have permission to resend emails.'
_RESEND_COOLDOWN_SECONDS = 15


class EmailLogListView(APIView):
    """GET /api/settings/email-logs/ — paginated, filterable system-wide log."""
    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        if not has_perm(request.user, 'email_logs.view'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)

        qs = EmailLog.objects.select_related('triggered_by', 'smtp_settings')

        status_param = request.query_params.get('status', '').strip()
        if status_param:
            qs = qs.filter(status=status_param)

        module = request.query_params.get('module', '').strip()
        if module:
            qs = qs.filter(module=module)

        template_name = request.query_params.get('template_name', '').strip()
        if template_name:
            qs = qs.filter(template_name__icontains=template_name)

        triggered_by = request.query_params.get('triggered_by', '').strip()
        if triggered_by:
            qs = qs.filter(triggered_by_id=triggered_by)

        search = request.query_params.get('search', '').strip()
        if search:
            if len(search) > 100:
                return error('search must be 100 characters or fewer.')
            qs = qs.filter(recipient_email__icontains=search) | qs.filter(subject__icontains=search)

        date_from = request.query_params.get('date_from', '').strip()
        if date_from:
            try:
                datetime.strptime(date_from, '%Y-%m-%d')
                qs = qs.filter(created_at__date__gte=date_from)
            except ValueError:
                return error('date_from must be in YYYY-MM-DD format.')

        date_to = request.query_params.get('date_to', '').strip()
        if date_to:
            try:
                datetime.strptime(date_to, '%Y-%m-%d')
                qs = qs.filter(created_at__date__lte=date_to)
            except ValueError:
                return error('date_to must be in YYYY-MM-DD format.')

        page_obj, paginator = paginate(qs, request)
        results = EmailLogSerializer(page_obj.object_list, many=True).data
        return success('Email logs retrieved.', data=paginated_data(paginator, page_obj, results))


class EmailLogDetailView(APIView):
    """GET /api/settings/email-logs/<uuid:pk>/ — full content, for a "view before resend" screen."""
    permission_classes = [IsAuthenticated]

    def get(self, request: Request, pk) -> Response:
        if not has_perm(request.user, 'email_logs.view'):
            return error(_DENIED, http_status=status.HTTP_403_FORBIDDEN)

        try:
            log = EmailLog.objects.select_related('triggered_by', 'smtp_settings').get(pk=pk)
        except EmailLog.DoesNotExist:
            return error('Email log not found.', http_status=status.HTTP_404_NOT_FOUND)

        return success('Email log retrieved.', data=EmailLogDetailSerializer(log).data)


def _reissue_invitation(request: Request, log: EmailLog) -> Response:
    """Resend of an onboarding invitation: the saved copy holds a dead one-time link, so issue the person a fresh one instead."""
    if not _can_manage_accounts(request.user):
        return error('You do not have permission to manage onboarding invites.', http_status=status.HTTP_403_FORBIDDEN)
    target = User.objects.filter(email__iexact=log.recipient_email, is_active=True).first()
    if target is None:
        return error('No active employee uses this address any more, so there is nobody to invite.', http_status=status.HTTP_404_NOT_FOUND)
    if not (target.must_change_password or target.activation_pending):
        return error('This employee has already activated their account and set a password.', http_status=status.HTTP_409_CONFLICT)
    try:
        sent = onboarding.send_onboarding_email(target, actor=request.user, is_resend=True)
    except onboarding.ResendLimitError as exc:
        return error(str(exc), http_status=status.HTTP_429_TOO_MANY_REQUESTS)
    AuditLog.objects.create(
        user=request.user, action='invite_resent', module='accounts', object_id=str(target.pk),
        changes={'employee': target.email, 'sent': sent, 'from': 'email_log'}, branch=target.branch, ip_address=get_client_ip(request),
    )
    newest = EmailLog.objects.filter(recipient_email__iexact=target.email, template_name=INVITE_TEMPLATE).order_by('-created_at').first()
    data = EmailLogSerializer(newest).data if newest else None
    if not sent:
        return error('The invitation could not be sent. The reason is in the onboarding history.', data=data, http_status=status.HTTP_502_BAD_GATEWAY)
    return success('Invitation sent again with a fresh link. The previous link no longer works.', data=data)


class EmailLogResendView(APIView):
    """POST /api/settings/email-logs/<uuid:pk>/resend/ — send an email again (sent or failed): a plain replay, or a fresh invitation."""
    permission_classes = [IsAuthenticated]

    def post(self, request: Request, pk) -> Response:
        if not has_perm(request.user, 'email_logs.resend'):
            return error(_RESEND_DENIED, http_status=status.HTTP_403_FORBIDDEN)

        try:
            log = EmailLog.objects.get(pk=pk)
        except EmailLog.DoesNotExist:
            return error('Email log not found.', http_status=status.HTTP_404_NOT_FOUND)

        if log.template_name == INVITE_TEMPLATE:
            return _reissue_invitation(request, log)

        # An email whose point is a one-time link must be re-issued by the action that made it (a fresh link), never replayed:
        # the saved copy holds the old link, which has expired or been cancelled.
        blocked = resend_blocked_reason(log.template_name, log.has_sensitive_context)
        if blocked:
            return error(blocked, http_status=status.HTTP_409_CONFLICT)

        cooldown_cutoff = timezone.now() - timedelta(seconds=_RESEND_COOLDOWN_SECONDS)
        recent_resend = EmailLog.objects.filter(resend_of=log, created_at__gte=cooldown_cutoff).exists()
        if recent_resend:
            return error(
                'A resend for this email was just triggered. Please wait a moment and try again.',
                http_status=status.HTTP_429_TOO_MANY_REQUESTS,
            )

        try:
            new_log = resend_logged_email(log, triggered_by=request.user)
        except Exception as exc:
            failed_log = EmailLog.objects.select_related('smtp_settings').filter(resend_of=log).order_by('-created_at').first()
            data = EmailLogSerializer(failed_log).data if failed_log else None
            # The raw error stays on the failed log row; the reply says what it means (502: the mail server, not this API, failed).
            host = failed_log.smtp_settings.host if failed_log and failed_log.smtp_settings else None
            return error(f'Resend failed. {describe_smtp_error(exc, host)}', data=data, http_status=status.HTTP_502_BAD_GATEWAY)

        data = EmailLogSerializer(new_log).data
        if log.had_attachments:
            data['warning'] = 'Attachments from the original email are not reproduced on resend.'
        return success('Email resent successfully.', data=data)
