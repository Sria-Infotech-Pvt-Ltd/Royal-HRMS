"""Disable and enable an employee's account (Employee Directory and employee record actions).

POST /employees/<uuid:pk>/account/disable/  {reason}
POST /employees/<uuid:pk>/account/enable/   {reason}

A disabled employee cannot sign in and is left out of payroll, attendance, leave credit, notices, approvals and Project
Budgeting until the account is enabled again (User.is_available). Employment status and every record are left as they are
(services_account_access). Both need account-management rights (employees.reset_password and employees.edit), stay
inside the administrator's branch scope, refuse a full-access or higher-access target the actor does not match, refuse the
actor's own account and the last full-access administrator, and are audit-logged with the reason.
"""
from __future__ import annotations

import logging

from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from core.responses import error, get_client_ip, success

from apps.accounts.models import User
from apps.accounts.services_account_access import (
    AccountAccessError, access_details, account_access, account_action_refusal, can_manage_accounts, disable_login, enable_login,
)
from apps.accounts.throttles import AccountAdministrationRateThrottle

logger = logging.getLogger(__name__)


def _target(pk) -> User | None:
    try:
        return User.objects.filter(pk=pk).first()
    except (ValueError, TypeError):
        return None


def _payload(target: User) -> dict:
    return {'id': str(target.pk), 'account_access': account_access(target), **access_details(target)}


class _AccountAccessView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [AccountAdministrationRateThrottle]
    success_message = ''

    def change(self, target: User, actor: User, reason, ip):
        raise NotImplementedError

    def post(self, request, pk):
        if not can_manage_accounts(request.user):
            return error('You do not have permission to manage employee accounts.', http_status=403)
        target = _target(pk)
        if target is None:
            return error('Employee not found.', http_status=404)
        refusal = account_action_refusal(request.user, target)
        if refusal is not None:
            return error(refusal.message, http_status=refusal.status)
        try:
            target = self.change(target, request.user, request.data.get('reason'), get_client_ip(request))
        except AccountAccessError as exc:
            return error(exc.message, http_status=exc.status)
        logger.info('%s: employee %s by user %s', type(self).__name__, target.pk, request.user.pk)
        return success(self.success_message, data=_payload(target))


class EmployeeAccountDisableView(_AccountAccessView):
    success_message = 'Account disabled. The employee can no longer sign in, and their open sessions have ended.'

    def change(self, target, actor, reason, ip):
        return disable_login(target, actor, reason, ip)


class EmployeeAccountEnableView(_AccountAccessView):
    success_message = 'Account enabled. The employee can sign in again.'

    def change(self, target, actor, reason, ip):
        return enable_login(target, actor, reason, ip)
