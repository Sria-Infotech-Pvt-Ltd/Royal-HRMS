"""Server-side onboarding gate for every authenticated API request.

Until HR approves a user's onboarding (onboarding_status == 'complete') the
user can reach only what the onboarding portal itself needs: signing in/out,
session renewal, password change/reset, the onboarding wizard and its status,
assessments assigned to them, and their own Face ID registration. Everything
else (attendance, leave, separation, announcements, training, payroll, ...)
answers 403 — for the web app, the mobile app, or a direct API call alike.

Deny by default: a new endpoint is closed to unapproved users unless it is
added to ALLOWED_PATHS here.

Who is never gated (shared with core.permissions.HasCompletedOnboarding):
superusers, admin-tier roles (anyone holding employees.view or settings.edit —
System Admin, HR, Branch Admin) and managers (role.can_manage_team). Approved users are
never affected; their status check costs nothing (no extra query).

Applied from apps.accounts.authentication.CookieJWTAuthentication, so the
status is read from the database user on every request — never from a stale
token claim.
"""
from __future__ import annotations

import re

from rest_framework import status
from rest_framework.exceptions import APIException

ONBOARDING_NOT_APPROVED_CODE = 'onboarding_not_approved'
ONBOARDING_NOT_APPROVED_MESSAGE = (
    'Your onboarding has not been approved by HR yet. '
    'This feature will be available once HR approves your onboarding.'
)

_UUID = r'[0-9a-fA-F-]{36}'

# Paths (under /api/) an unapproved user may still call. Anchored regexes;
# the trailing slash is optional because some clients omit it.
ALLOWED_PATHS = tuple(re.compile(p) for p in (
    # Sign in / out, session renewal, password change and reset.
    r'^/api/(login|logout|token/refresh|forgot-password|verify-otp|reset-password|change-password)/?$',
    # The onboarding wizard: profile + status (GET /onboarding/), steps,
    # submission, documents, custom file fields, field/document configs.
    # (onboarding/approvals/ is HR's queue — its own permission check refuses
    # candidates, exactly as before.)
    r'^/api/onboarding(/.*)?$',
    # Assessments assigned to the user (candidate stage or as a new hire).
    rf'^/api/assessments/my/?$',
    rf'^/api/assessments/{_UUID}/(complete|retry)/?$',
    rf'^/api/assessments/{_UUID}/respond/{_UUID}/?$',
    # Their own Face ID registration (when onboarding requires it).
    r'^/api/attendance/face-registration/?$',
    r'^/api/attendance/face-registration/me/?$',
    r'^/api/attendance/face-capture-telemetry/?$',
))


class OnboardingNotApproved(APIException):
    status_code = status.HTTP_403_FORBIDDEN
    default_code = ONBOARDING_NOT_APPROVED_CODE

    def __init__(self, onboarding_status: str):
        # A dict detail keeps `code` in the response's `data`, so the web and
        # mobile apps can recognise this case and show the onboarding screen.
        super().__init__(detail={
            'detail': ONBOARDING_NOT_APPROVED_MESSAGE,
            'code': ONBOARDING_NOT_APPROVED_CODE,
            'onboarding_status': onboarding_status,
        })


def onboarding_gate_exempt(user) -> bool:
    """Users who never go through the onboarding gate (see module docstring)."""
    if user.is_superuser:
        return True
    role = getattr(user, 'role', None)
    if role is None:
        return False
    if getattr(role, 'can_manage_team', False):
        return True
    # settings.edit = System Admin (the web route guard treats it as superuser).
    return role.role_permissions.filter(permission__codename__in=('employees.view', 'settings.edit')).exists()


def path_allowed_before_approval(path: str) -> bool:
    return any(p.match(path) for p in ALLOWED_PATHS)


def enforce_onboarding_gate(user, path: str) -> None:
    """Raise OnboardingNotApproved when `user` may not call `path` yet."""
    if user is None or not getattr(user, 'is_authenticated', False):
        return
    current = getattr(user, 'onboarding_status', None)
    if current is None or current == user.ONBOARDING_COMPLETE:
        return
    if path_allowed_before_approval(path):
        return
    if onboarding_gate_exempt(user):
        return
    raise OnboardingNotApproved(current)
