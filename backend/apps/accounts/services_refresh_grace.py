"""
A short grace period for a refresh token that has just been rotated.

Every refresh rotates the token: the server blacklists the one presented and sends a new one in the response's cookies. When
that response never reaches the browser (the page reloads or navigates while the refresh is in flight, or the request times
out behind a slow proxy), the browser keeps the old token, already blacklisted, and its next refresh ends the session although
the person did nothing wrong. Seen locally on 13 Dec 2026, twice: a refresh succeeded on the server, the new token was never
used, and about 20 seconds later the reloaded page presented the old one and was signed out.

So a token that was rotated, and only rotated (not signed out, not revoked), is accepted again for REUSE_GRACE_SECONDS, which
issues a fresh pair (tokens.reissue_within_grace). Everything else that refuses a token still refuses it: a forged or expired
token, a sign-out, a session ended by a security event, a disabled or departed account. The marker is kept in the shared cache
(Redis outside local development), so every worker sees it; it holds no token, only the rotated token's id.
"""
from __future__ import annotations

from django.core.cache import cache
from rest_framework_simplejwt.exceptions import TokenBackendError, TokenError
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.state import token_backend
from rest_framework_simplejwt.tokens import RefreshToken

# Long enough for a reload or a timed-out refresh (the browser gives up after 15 seconds) to come back; short enough that a
# copied old token is of little use. Comparable to the reuse intervals identity providers offer for the same problem.
REUSE_GRACE_SECONDS = 60
_ROTATED_KEY = 'auth:refresh_rotated:{}'


def note_rotation(old_token) -> None:
    """Record that `old_token` (a decoded refresh token) has just been rotated."""
    jti = old_token.get(api_settings.JTI_CLAIM)
    if jti:
        cache.set(_ROTATED_KEY.format(jti), 1, timeout=REUSE_GRACE_SECONDS)


def forget_rotation(raw_token: str) -> None:
    """Sign-out: the token presented must not be accepted again, not even within the grace period."""
    try:
        jti = RefreshToken(raw_token, verify=False).get(api_settings.JTI_CLAIM)
    except TokenError:
        return
    if jti:
        cache.delete(_ROTATED_KEY.format(jti))


def recently_rotated(raw_token: str) -> RefreshToken | None:
    """The presented refresh token if it is genuine, unexpired and was rotated within the grace period, otherwise None."""
    try:
        token_backend.decode(raw_token, verify=True)      # signature and expiry
        token = RefreshToken(raw_token, verify=False)     # skips only the blacklist check, which is what is being excused
    except (TokenBackendError, TokenError):
        return None
    if token.get(api_settings.TOKEN_TYPE_CLAIM) != 'refresh':
        return None
    jti = token.get(api_settings.JTI_CLAIM)
    if not jti or not cache.get(_ROTATED_KEY.format(jti)):
        return None
    return token
