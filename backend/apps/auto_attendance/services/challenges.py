"""Single-use device challenges and small fixed-window counters, kept in the shared cache (Redis in production).

The cache is a hard dependency here on purpose: if it cannot be reached, challenge issuing fails closed
(`CacheUnavailable`) and the phone keeps its queued events and retries later.
"""
import secrets
import uuid

from django.core.cache import cache

from apps.auto_attendance.services import rules

_KEY = 'autogeo:challenge:{}'


class CacheUnavailable(Exception):
    """The challenge store could not be reached."""


class RateLimited(Exception):
    def __init__(self, retry_after_seconds: int):
        super().__init__('rate_limited')
        self.retry_after_seconds = retry_after_seconds


def issue_challenge(purpose: str, *, employee_id=None, fingerprint: str = '') -> dict:
    """Store a fresh challenge and return its public parts."""
    challenge_id = uuid.uuid4().hex
    nonce = secrets.token_urlsafe(24)
    record = {'purpose': purpose, 'employee_id': str(employee_id) if employee_id else '', 'fingerprint': fingerprint, 'nonce': nonce}
    ttl = rules.get('challenge_ttl_seconds')
    try:
        cache.set(_KEY.format(challenge_id), record, timeout=ttl)
    except Exception as exc:  # any cache backend error means we cannot guarantee single use
        raise CacheUnavailable() from exc
    return {'challenge_id': challenge_id, 'nonce': nonce, 'expires_in_seconds': ttl}


def peek_challenge(challenge_id: str):
    """The stored challenge record, or None when unknown/expired. Does NOT consume it."""
    try:
        return cache.get(_KEY.format(challenge_id))
    except Exception as exc:
        raise CacheUnavailable() from exc


def consume_challenge(challenge_id: str) -> bool:
    """Atomically burn a challenge. True for exactly one caller, however many race for it."""
    try:
        return bool(cache.delete(_KEY.format(challenge_id)))
    except Exception as exc:
        raise CacheUnavailable() from exc


def hit_rate_limit(name: str, subject: str, *, limit: int, window_seconds: int, cost: int = 1) -> None:
    """Add `cost` to a fixed window counter; raises RateLimited once `limit` is exceeded."""
    key = f'autogeo:rl:{name}:{subject}'
    try:
        if cache.add(key, cost, timeout=window_seconds):
            count = cost
        else:
            count = cache.incr(key, cost)
        if not isinstance(count, int):  # django-redis IGNORE_EXCEPTIONS hides an outage as None: still fail closed, retryable
            raise CacheUnavailable()
    except ValueError:  # the key expired between add() and incr(): start a new window
        cache.set(key, cost, timeout=window_seconds)
        return
    except Exception as exc:
        raise CacheUnavailable() from exc
    if count > limit:
        raise RateLimited(window_seconds)
