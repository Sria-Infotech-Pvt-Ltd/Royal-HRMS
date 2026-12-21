"""Change Password (Employees > Actions): an administrator sets an employee's password directly.

GET  /employees/<uuid:pk>/change-password/ : the employee shown read-only in the dialog (name, employee ID, registered email,
     account status).
POST /employees/<uuid:pk>/change-password/ : {password, confirm_password}.

No existing password, approval, OTP, e-mail confirmation, reset link or temporary password is involved, and the employee is
not asked to change it at the next sign-in: the new password is the employee's own and works at once on web and mobile. The
old password stops working, and every session and refresh token of the employee ends (services_password_reset.
set_password_by_admin). Same access rules as Reset Password (views_reset_password.account_target_or_refusal). The password
is checked against the password rules, hashed by Django, and never returned, logged or e-mailed; the employee is e-mailed
that it was changed. Sign-in access (enabled / disabled), role and permissions are untouched. Each successful change adds a
row to Organization > Admin Changed Employee Passwords (services_password_history), in the same transaction; its id is returned
so the page can tell whether the password the administrator just typed is still the employee's latest one.
"""
from __future__ import annotations

import logging

from django.db import transaction
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from core.responses import error, get_client_ip, success

from apps.accounts.models import AuditLog, User
from apps.accounts.services_account_access import AccountAccessError, account_access
from apps.accounts.services_password_history import record_admin_password_change
from apps.accounts.services_password_reset import check_new_password, send_password_changed_email, set_password_by_admin
from apps.accounts.throttles import AdminPasswordResetRateThrottle
from apps.accounts.views_reset_password import account_target_or_refusal

logger = logging.getLogger(__name__)

AUDIT_ACTION = 'password_changed_by_admin'
SUCCESS_MESSAGE = 'Employee password changed successfully. The employee can now log in using the new password.'
DISABLED_MESSAGE = ('Employee password changed successfully. The account is disabled, so the employee can log in only '
                    'after an administrator enables it.')


class EmployeeChangePasswordView(APIView):
    permission_classes = [IsAuthenticated]

    def get_throttles(self):
        # Only the change itself is rate-limited; opening the dialog is not.
        return [AdminPasswordResetRateThrottle()] if self.request.method == 'POST' else []

    def get(self, request: Request, pk) -> Response:
        target, refusal = account_target_or_refusal(request, pk, verb='change')
        if refusal is not None:
            return refusal
        return success('Employee retrieved.', data={'employee': {
            'id': str(target.pk), 'full_name': target.full_name, 'employee_id': target.employee_id,
            'email': target.email, 'account_access': account_access(target),
        }})

    def post(self, request: Request, pk) -> Response:
        target, refusal = account_target_or_refusal(request, pk, verb='change')
        if refusal is not None:
            return refusal
        try:
            with transaction.atomic():
                target = User.objects.select_for_update().get(pk=target.pk)
                password = check_new_password(target, request.data.get('password'), request.data.get('confirm_password'))
                ended = set_password_by_admin(target, password)
                audit = AuditLog.objects.create(
                    user=request.user, action=AUDIT_ACTION, module='employees', object_id=str(target.pk),
                    branch=target.branch or '', ip_address=get_client_ip(request),
                    changes={
                        'action': 'Password Changed by Admin', 'employee_name': target.full_name,
                        'employee_id': target.employee_id, 'changed_by': request.user.full_name or str(request.user.pk),
                        'changed_at': timezone.now().isoformat(), **ended,
                    },
                )
                # Same transaction: a change that fails leaves no history row (Organization > Admin Changed Employee Passwords).
                change = record_admin_password_change(
                    employee=target, actor=request.user, audit_log=audit, ip_address=get_client_ip(request),
                )
        except AccountAccessError as exc:
            return error(exc.message, http_status=exc.status)
        email_sent = send_password_changed_email(target, request.user)
        logger.info('Password changed by administrator %s for employee %s', request.user.pk, target.pk)
        response = success(
            DISABLED_MESSAGE if target.login_disabled else SUCCESS_MESSAGE,
            data={'email_sent': email_sent, 'account_access': account_access(target), 'change_id': str(change.pk)},
        )
        response['Cache-Control'] = 'no-store'
        return response
