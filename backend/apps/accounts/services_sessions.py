"""Ending sessions so people pick up changed access.

Permissions are copied into the login token, so when what a position (or everyone) may do changes, the people
affected must sign in again to get the new set. Blacklisting their outstanding refresh tokens forces that: their
next request is rejected and their next login reads the current permissions.
"""
from __future__ import annotations

from datetime import date

from django.db.models import Q
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from apps.accounts.models import Placement, User


def force_relogin(user_ids) -> int:
    """Blacklist every outstanding token of the given users. Returns how many tokens were newly blacklisted."""
    outstanding = OutstandingToken.objects.filter(user_id__in=list(user_ids)).exclude(blacklistedtoken__isnull=False)
    created = BlacklistedToken.objects.bulk_create(
        [BlacklistedToken(token=token) for token in outstanding], ignore_conflicts=True,
    )
    return len(created)


def current_holder_ids(position) -> list:
    """Active users who hold `position` today."""
    today = date.today()
    return list(
        Placement.objects.filter(position=position, effective_from__lte=today, employee__is_active=True)
        .filter(Q(effective_to__isnull=True) | Q(effective_to__gte=today))
        .values_list('employee_id', flat=True)
    )


def active_user_ids() -> list:
    return list(User.objects.filter(is_active=True).values_list('id', flat=True))


# ── Ending sessions at once (security events) ────────────────────────────────────────────────────────────────────────────────
# Blacklisting refresh tokens stops a session at its next renewal, but an access token already issued is a signed, stateless
# token that stays valid for up to 15 minutes. For a security event (password reset or change, deactivation, "sign out
# everyone") that is too long, so the time of the event is also kept in the shared cache (Redis in production) and
# CookieJWTAuthentication refuses any access token issued before it. Permission changes keep using force_relogin alone: a
# few minutes' delay there is harmless and does not throw an administrator out mid-edit.
_SESSION_CUTOFF_KEY = 'auth:session_cutoff:{}'
_SESSION_CUTOFF_TTL_SECONDS = 15 * 60 + 60   # the access-token lifetime plus a margin; older tokens have expired anyway


def end_sessions_now(user_ids) -> int:
    """force_relogin, and also refuse the users' already-issued access tokens from this second on. Returns sessions ended.

    The moment is also stored on the user row (User.sessions_revoked_at), and every access token, refresh and socket checks it
    (services_account_access.token_refusal). Blacklisting alone misses a refresh token that has rotated, because only the
    first one of a sign-in is registered, and the cache cutoff alone lapses with the cache; the row covers both."""
    import time
    from datetime import datetime, timezone as dt_timezone

    from django.core.cache import cache

    ids = list(user_ids)
    ended = force_relogin(ids)
    now = int(time.time())
    User.objects.filter(pk__in=ids).update(sessions_revoked_at=datetime.fromtimestamp(now, tz=dt_timezone.utc))
    cache.set_many({_SESSION_CUTOFF_KEY.format(user_id): now for user_id in ids}, timeout=_SESSION_CUTOFF_TTL_SECONDS)
    # Smart Geo Attendance keeps its own DURABLE authorization record (the cache cutoff above expires), so a session-ending
    # security event must suspend it too. A no-op for everyone without an active registered device; never raises.
    from apps.auto_attendance.services.device_lifecycle import suspend_for_session_end

    suspend_for_session_end(ids)
    return ended


def issued_before_cutoff(user_id, issued_at) -> bool:
    """True when an access token issued at `issued_at` (epoch seconds) predates a security sign-out of this user."""
    from django.core.cache import cache

    cutoff = cache.get(_SESSION_CUTOFF_KEY.format(user_id))
    return cutoff is not None and int(issued_at or 0) < cutoff
