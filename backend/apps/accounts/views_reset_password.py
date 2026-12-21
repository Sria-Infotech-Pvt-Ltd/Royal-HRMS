"""
Account administration shared by Employees > Actions: who may act on another person's password (account_target_or_refusal,
used by Change Password, views_admin_change_password) and the invite badge (EmployeeInviteStatusView). The administrator
"Reset Password" action (temporary password or e-mailed link) was removed on 14 Dec 2026: Change Password sets the new
password directly. The self-service flows (forgot password, change my password) are separate and unchanged.

Deliberately its own file, not views.py (already far past the 300-line convention).
"""
from __future__ import annotations

import logging

from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from core.responses import error, success

from apps.accounts.models import PasswordResetToken, User
from apps.accounts.services_account_access import HIGHER_ACCESS_MESSAGE, can_manage_accounts, holds_access_actor_lacks
from apps.accounts.views import _employee_out_of_branch_scope

logger = logging.getLogger(__name__)

_NO_ACCOUNT_ADMIN = 'You do not have permission to manage other employees\' accounts.'


def _can_manage_accounts(user) -> bool:
    """Kept for the views that import it (email log, onboarding status): see services_account_access.can_manage_accounts."""
    return can_manage_accounts(user)


def account_target_or_refusal(request: Request, pk, *, verb: str = 'change'):
    """(employee, None) when request.user may manage this employee's password, else (None, refusal), for Change Password
    (views_admin_change_password): Employees reset-password AND edit permissions, an active
    employee, never one's own account, a superuser only by a superuser, the administrator's branch scope, and nobody holding
    access the administrator lacks."""
    if not _can_manage_accounts(request.user):
        return None, error(f'You do not have permission to {verb} employee passwords.', http_status=status.HTTP_403_FORBIDDEN)
    try:
        target = User.objects.get(pk=pk, is_active=True)
    except (User.DoesNotExist, ValueError):
        return None, error('Employee not found.', http_status=status.HTTP_404_NOT_FOUND)
    if target.is_superuser and not request.user.is_superuser:
        return None, error(_NO_ACCOUNT_ADMIN, http_status=status.HTTP_403_FORBIDDEN)
    if target.pk == request.user.pk:
        return None, error('Use your own Change Password option instead.', http_status=status.HTTP_400_BAD_REQUEST)
    if _employee_out_of_branch_scope(request.user, target):
        return None, error(f"You do not have permission to {verb} this employee's password.", http_status=status.HTTP_403_FORBIDDEN)
    if holds_access_actor_lacks(request.user, target):
        return None, error(HIGHER_ACCESS_MESSAGE, http_status=status.HTTP_403_FORBIDDEN)
    return target, None


def _invite_status_dict(target: User) -> dict:
    latest = PasswordResetToken.objects.filter(
        user=target, purpose=PasswordResetToken.PURPOSE_INVITE,
    ).order_by('-created_at').first()
    if not latest:
        return {'invite_status': None, 'invite_sent_at': None, 'invite_expires_at': None}
    return {
        'invite_status':     latest.status,
        'invite_sent_at':    latest.created_at,
        'invite_expires_at': latest.expires_at,
    }


class EmployeeInviteStatusView(APIView):
    """GET /employees/<uuid:pk>/invite-status/ — Sent/Opened/Activated/Expired
    for the Employee Directory's invite badge, computed from this
    employee's most recent activation-invite token."""
    permission_classes = [IsAuthenticated]

    def get(self, request: Request, pk) -> Response:
        if not _can_manage_accounts(request.user):
            return error(
                'You do not have permission to view invite status.',
                http_status=status.HTTP_403_FORBIDDEN,
            )
        try:
            target = User.objects.get(pk=pk, is_active=True)
        except (User.DoesNotExist, ValueError):
            return error('Employee not found.', http_status=status.HTTP_404_NOT_FOUND)
        if _employee_out_of_branch_scope(request.user, target):
            return error('Employee not found.', http_status=status.HTTP_404_NOT_FOUND)
        return success('Invite status retrieved.', data=_invite_status_dict(target))
