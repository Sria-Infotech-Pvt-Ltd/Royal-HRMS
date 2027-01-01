"""
Breach response: sign every account out at once.

When an administrator suspects sessions are compromised (a leaked password list, a stolen laptop with many sessions, a
suspected token leak), this ends every open session in one step: every refresh token is blacklisted, so no one can renew a
session and everyone must sign in again with their password. Access tokens already issued stop working at once too.
Requires settings.edit, asks for a typed confirmation, and is written to the audit log with how many sessions it ended.
"""
from __future__ import annotations

import logging

from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.views import APIView

from apps.accounts.models import AuditLog
from apps.accounts.services_sessions import active_user_ids, end_sessions_now
from core.permissions import HasSettingsPermission
from core.responses import error, first_error, get_client_ip, success

logger = logging.getLogger(__name__)

CONFIRMATION_WORD = 'SIGN OUT EVERYONE'
_REASON_MAX_LENGTH = 500


class _SignOutEveryoneSerializer(serializers.Serializer):
    confirmation = serializers.CharField(max_length=40)
    reason = serializers.CharField(max_length=_REASON_MAX_LENGTH, allow_blank=False, trim_whitespace=True)

    def validate_confirmation(self, value: str) -> str:
        if value.strip().upper() != CONFIRMATION_WORD:
            raise serializers.ValidationError(f'Type {CONFIRMATION_WORD} to confirm.')
        return value


def _tell_other_admins(actor, reason: str) -> None:
    """One person may act alone in an emergency, so everyone else who can edit settings is told at once (in-app) and can check it."""
    from apps.accounts.models import User
    from apps.notifications.signals import _notify
    from core.access import users_with_permission

    name = actor.full_name or actor.email
    for admin in User.objects.filter(users_with_permission('settings.edit'), is_active=True, login_disabled=False).exclude(pk=actor.pk).distinct():
        _notify(admin, 'Everyone was signed out', f'{name} signed every account out. Reason given: {reason}',
                'security_sign_out_everyone', 'settings', created_by=actor)


class SignOutEveryoneView(APIView):
    permission_classes = [IsAuthenticated, HasSettingsPermission]

    def post(self, request):
        serializer = _SignOutEveryoneSerializer(data=request.data)
        if not serializer.is_valid():
            return error(first_error(serializer.errors), data=serializer.errors)
        user_ids = active_user_ids()
        sessions = end_sessions_now(user_ids)
        AuditLog.objects.create(
            user=request.user, action='sign_out_everyone', module='security', ip_address=get_client_ip(request),
            changes={'accounts': len(user_ids), 'sessions_ended': sessions, 'reason': serializer.validated_data['reason']},
        )
        logger.warning('Emergency sign-out of all accounts by user %s: %s sessions ended', request.user.pk, sessions)
        _tell_other_admins(request.user, serializer.validated_data['reason'])
        return success('Everyone has been signed out. They must sign in again with their password.',
                       data={'accounts': len(user_ids), 'sessions_ended': sessions})
