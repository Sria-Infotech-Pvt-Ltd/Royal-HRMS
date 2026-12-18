"""
Whether an authenticated account may still use its token — checked on every API
request (CookieJWTAuthentication: web cookie, mobile Bearer, voice), on token refresh
and at login, so a frontend can never be the only guard.

* tokens_valid_after: tokens issued before it are refused (set when an employee is
  separated or deactivated), so an old session never becomes valid again, even if the
  account is later reactivated.
* separation: see apps.hrms.services_separation.separation_block.
"""
from __future__ import annotations

TOKEN_REVOKED_MESSAGE = 'Your session has ended. Please log in again.'


def token_revoked(user, token) -> bool:
    cutoff = getattr(user, 'tokens_valid_after', None)
    if cutoff is None:
        return False
    try:
        issued = int(token.get('iat'))
    except (TypeError, ValueError, AttributeError):
        return True
    # iat has whole-second precision: a token issued in the same second as the cutoff
    # may predate it, so it is refused too (only a login within that one second is affected).
    return issued <= int(cutoff.timestamp())


def employment_block(user) -> str | None:
    if not getattr(user, 'employment_end_date', None) and not getattr(user, 'separation_status', ''):
        return None   # the common case: no query at all
    from apps.hrms.services_separation import separation_block
    return separation_block(user)
