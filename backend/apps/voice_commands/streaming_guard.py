"""
Who may open a live voice WebSocket (TEAM_CONTEXT plan Phase 2D: ws/voice/stt/, ws/voice/tts/). Checked in every
consumer's connect() before anything is accepted or any paid Sarvam connection is opened:

  * Live speech must be on (the in-app switch, or the VOICE_STREAMING_ENABLED override; default off - then the
    sockets refuse everything, close code 4404). Reads the database: async callers use sync_to_async.
  * A signed-in user (the cookie JWT middleware already ran) - otherwise 4401.
  * The browser's Origin must be one of this installation's own front-end origins (CORS_ALLOWED_ORIGINS /
    CSRF_TRUSTED_ORIGINS). A WebSocket handshake is not protected by CORS and the cookie is sent automatically, so
    without this a third-party page could open a socket as the signed-in person (cross-site WebSocket hijacking).
    No Origin header (not a browser) is refused as well - 4403.
  * A per-user hourly session budget (VOICE_STREAM_RATE for speech-to-text, VOICE_SPEAK_RATE for speech) - 4429.
"""
from __future__ import annotations

import logging
import re

from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)

CLOSE_DISABLED = 4404
CLOSE_UNAUTHENTICATED = 4401
CLOSE_FORBIDDEN_ORIGIN = 4403
CLOSE_RATE_LIMITED = 4429
CLOSE_UPSTREAM_FAILED = 4502

# Largest client text frame either socket parses. The biggest legitimate one is a TTS request (at most
# sarvam_client.TTS_MAX_TEXT_LENGTH characters plus a small JSON envelope); anything longer is refused unparsed.
MAX_TEXT_FRAME_CHARS = 4096


def text_frame_too_large(text_data: str | None) -> bool:
    """True when a client text frame is over MAX_TEXT_FRAME_CHARS and must be refused before json.loads."""
    return text_data is not None and len(text_data) > MAX_TEXT_FRAME_CHARS

_PERIOD_SECONDS = {'s': 1, 'm': 60, 'h': 3600, 'd': 86400}
_RATE_RE = re.compile(r'^\s*(\d+)\s*/\s*([smhd])', re.IGNORECASE)


def streaming_enabled() -> bool:
    from apps.voice_commands.assistant_switches import streaming_enabled as effective

    return effective()


def is_signed_in(user) -> bool:
    return bool(user is not None and getattr(user, 'is_authenticated', False) and getattr(user, 'is_active', True))


def _header(scope: dict, name: bytes) -> str:
    for key, value in scope.get('headers') or []:
        if key.lower() == name:
            return value.decode('latin-1').strip()
    return ''


def origin_allowed(scope: dict) -> bool:
    origin = _header(scope, b'origin').rstrip('/')
    if not origin:
        return False
    allowed = {str(item).rstrip('/') for item in [*getattr(settings, 'CORS_ALLOWED_ORIGINS', []), *getattr(settings, 'CSRF_TRUSTED_ORIGINS', [])]}
    return origin in allowed


def parse_rate(rate: str) -> tuple[int, int]:
    """'120/hour' -> (120, 3600). Unparseable -> a conservative 60/hour."""
    match = _RATE_RE.match(rate or '')
    if not match:
        return 60, 3600
    return int(match.group(1)), _PERIOD_SECONDS[match.group(2).lower()]


def take_session_slot(user_id, scope_name: str) -> bool:
    """Counts one live session against the user's budget for `scope_name` (a DEFAULT_THROTTLE_RATES key). Fails
    CLOSED (no slot) if the cache is unavailable: every session opens a paid connection."""
    rates = getattr(settings, 'REST_FRAMEWORK', {}).get('DEFAULT_THROTTLE_RATES', {})
    limit, period = parse_rate(rates.get(scope_name, ''))
    key = f'voice:stream:{scope_name}:{user_id}'
    try:
        cache.add(key, 0, timeout=period)
        return cache.incr(key) <= limit
    except Exception:  # noqa: BLE001
        logger.warning('Voice stream rate check failed; refusing the session', exc_info=True)
        return False


def refusal_code(scope: dict) -> int | None:
    """None = may proceed to the rate check; otherwise the close code to refuse with."""
    if not streaming_enabled():
        return CLOSE_DISABLED
    if not is_signed_in(scope.get('user')):
        return CLOSE_UNAUTHENTICATED
    if not origin_allowed(scope):
        return CLOSE_FORBIDDEN_ORIGIN
    return None
