"""
What a signed-in session looks like: the user payload the frontend stores, and the two httpOnly token cookies.

One place for it, used by the password login and by the candidate's one-time onboarding link, so the two can never disagree
about what a session carries or how its cookies are set (httpOnly, SameSite=Lax, Secure outside DEBUG).
"""
from __future__ import annotations

import logging
from datetime import timedelta

from django.conf import settings

from core.access import can_manage_branch, can_manage_team
from core.permissions import effective_permission_codenames

ACCESS_COOKIE_MAX_AGE = 900          # 15 minutes
REFRESH_COOKIE_MAX_AGE = 604800      # 7 days

# The httpOnly token cookies, defined once (the frontend's own cookies are in frontend/lib/auth.ts; proxy.ts reads the access
# token). Named royal_* until 2026-12-08, when they were renamed for AIRA HRMS (admin request): the old names are no longer read,
# so a browser holding them signs in once more, and retire_legacy_cookies clears them at that sign-in or at sign-out.
ACCESS_COOKIE = 'aira_access_token'
REFRESH_COOKIE = 'aira_refresh_token'
LEGACY_REFRESH_COOKIE = 'royal_refresh_token'
LEGACY_COOKIES = ('royal_access_token', LEGACY_REFRESH_COOKIE, 'royal_hrms_auth', 'royal_hrms_session_only', 'royal_hrms_user')


def access_summary(user) -> dict:
    """What a person may do, in the shape the frontend's navigation and search use. The login payload carries it too."""
    permissions = effective_permission_codenames(user)
    return {
        'permissions':     permissions,
        'can_manage_team': can_manage_team(user),
        'can_manage_branch': can_manage_branch(user),
        'is_superuser':    user.is_superuser or 'settings.edit' in permissions,
    }


def login_user_payload(user) -> dict:
    """The `user` object a successful login (or link exchange) returns."""
    from apps.accounts.views.shared import _login_assessment_status

    access = access_summary(user)
    return {
        'id':                  str(user.id),
        'email':               user.email,
        'full_name':           user.full_name,
        'employee_id':         user.employee_id,
        'department':          user.department,
        'designation':         user.designation,
        'branch':              user.branch,
        'must_change_password': user.must_change_password,
        'onboarding_status':   user.onboarding_status,
        'requires_self_service_onboarding': user.requires_self_service_onboarding,
        'assessment_status':   _login_assessment_status(user),
        **access,
    }


logger = logging.getLogger(__name__)

# Browsers silently refuse any cookie (name, value and attributes together) over 4096 bytes; stay clearly below it.
MAX_COOKIE_BYTES = 3900

# Claim in the refresh token recording the "Remember me" choice. SimpleJWT copies a refresh token's claims when it rotates,
# so every refreshed cookie keeps the choice made at sign-in.
REMEMBER_CLAIM = 'remember'
# Without "Remember me" the refresh token itself also expires sooner, not only its cookie, so a token copied out of a
# session-only browser is useless after this long. Renewed while the person keeps using the app.
SESSION_ONLY_REFRESH_LIFETIME = timedelta(hours=12)


def is_persistent(refresh) -> bool:
    """True unless the person signed in with "Remember me" unticked. Tokens issued before the claim existed count as remembered."""
    return bool(refresh.get(REMEMBER_CLAIM, True))


def apply_remember_choice(refresh, remember: bool) -> None:
    """Record the "Remember me" choice on a refresh token and, when it is off, shorten the token's life."""
    refresh[REMEMBER_CLAIM] = bool(remember)
    if not remember:
        refresh.set_exp(lifetime=SESSION_ONLY_REFRESH_LIFETIME)


def _warn_if_cookie_too_large(name: str, value: str) -> None:
    """Sign-in cannot work when the browser drops a token cookie, and it fails silently (a wall of 401s), so say so in the log."""
    size = len(name) + 1 + len(value)
    if size > MAX_COOKIE_BYTES:
        logger.error('Auth cookie %s is %d bytes (limit about 4096): browsers will drop it and sign-in will fail with 401s. Shrink the token claims.', name, size)


def set_access_cookie(response, access_token: str, persistent: bool = True) -> None:
    _warn_if_cookie_too_large(ACCESS_COOKIE, access_token)
    response.set_cookie(ACCESS_COOKIE, access_token, max_age=ACCESS_COOKIE_MAX_AGE if persistent else None,
                        httponly=True, secure=not settings.DEBUG, samesite='Lax', domain=None)


def set_refresh_cookie(response, refresh_token: str, persistent: bool = True) -> None:
    _warn_if_cookie_too_large(REFRESH_COOKIE, refresh_token)
    # Not persistent: a session cookie (no Max-Age), which the browser drops when it closes. The token itself also expires
    # server-side: after 7 days when remembered, after SESSION_ONLY_REFRESH_LIFETIME (12 hours) when not.
    response.set_cookie(REFRESH_COOKIE, refresh_token, max_age=REFRESH_COOKIE_MAX_AGE if persistent else None,
                        httponly=True, secure=not settings.DEBUG, samesite='Lax', domain=None)


def set_auth_cookies(response, refresh, request=None) -> None:
    """Set both token cookies; given the request, also retire any cookies left from before the rename."""
    persistent = is_persistent(refresh)
    set_access_cookie(response, str(refresh.access_token), persistent)
    set_refresh_cookie(response, str(refresh), persistent)
    if request is not None:
        retire_legacy_cookies(request, response)


def delete_auth_cookies(request, response) -> None:
    """Sign-out: delete both token cookies, and any cookies left from before the rename."""
    response.delete_cookie(ACCESS_COOKIE, path='/')
    response.delete_cookie(REFRESH_COOKIE, path='/')
    retire_legacy_cookies(request, response)


def retire_legacy_cookies(request, response) -> None:
    """A browser that signed in before the rename still holds royal_* cookies, which are no longer read. Revoke its old
    refresh token so it cannot be used again, and delete each old cookie the browser sent."""
    from rest_framework_simplejwt.exceptions import TokenError
    from rest_framework_simplejwt.tokens import RefreshToken

    legacy_refresh = request.COOKIES.get(LEGACY_REFRESH_COOKIE)
    if legacy_refresh:
        try:
            RefreshToken(legacy_refresh).blacklist()
        except TokenError:
            pass  # already expired or revoked
    for name in LEGACY_COOKIES:
        if name in request.COOKIES:
            response.delete_cookie(name, path='/')
