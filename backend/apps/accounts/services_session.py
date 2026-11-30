"""
What a signed-in session looks like: the user payload the frontend stores, and the two httpOnly token cookies.

One place for it, used by the password login and by the candidate's one-time onboarding link, so the two can never disagree
about what a session carries or how its cookies are set (httpOnly, SameSite=Lax, Secure outside DEBUG).
"""
from __future__ import annotations

from datetime import timedelta

from django.conf import settings

from core.access import can_manage_branch, can_manage_team
from core.permissions import effective_permission_codenames

ACCESS_COOKIE_MAX_AGE = 900          # 15 minutes
REFRESH_COOKIE_MAX_AGE = 604800      # 7 days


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


def set_access_cookie(response, access_token: str, persistent: bool = True) -> None:
    response.set_cookie('royal_access_token', access_token, max_age=ACCESS_COOKIE_MAX_AGE if persistent else None,
                        httponly=True, secure=not settings.DEBUG, samesite='Lax', domain=None)


def set_refresh_cookie(response, refresh_token: str, persistent: bool = True) -> None:
    # Not persistent: a session cookie (no Max-Age), which the browser drops when it closes. The token itself also expires
    # server-side: after 7 days when remembered, after SESSION_ONLY_REFRESH_LIFETIME (12 hours) when not.
    response.set_cookie('royal_refresh_token', refresh_token, max_age=REFRESH_COOKIE_MAX_AGE if persistent else None,
                        httponly=True, secure=not settings.DEBUG, samesite='Lax', domain=None)


def set_auth_cookies(response, refresh) -> None:
    persistent = is_persistent(refresh)
    set_access_cookie(response, str(refresh.access_token), persistent)
    set_refresh_cookie(response, str(refresh), persistent)
