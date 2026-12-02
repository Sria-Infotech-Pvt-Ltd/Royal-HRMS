"""
Directed head-turn challenge for punch-time liveness (Phase 2 of the Dec 2026 Face ID plan).

The server picks "left" or "right" for each capture session; the capture flow then only accepts a head turn in that
direction (frontend lib/faceApi/liveness.ts). A pre-recorded clip of someone turning one way fails half the time, and
a clip cannot know the direction in advance.

What the server can and cannot prove: it cannot see the frames, so it checks that THIS capture session asked for a
challenge, that the challenge belongs to this employee, and that it is spent at most once and within
CHALLENGE_TTL_SECONDS. That shuts out a client build that skips the challenge, and stale or reused sessions. It does not
defeat a deliberately modified browser - only server-side frame checks could (plan item 2.3, an open privacy decision).

Switch: FACE_DIRECTED_TURN_CHALLENGE (default OFF). Turn the frontend side on first (NEXT_PUBLIC_FACE_DIRECTED_TURN=1,
clients start asking for challenges), then this switch (punches without one are refused).
Challenges live in the Django cache (Redis in production): nothing is written to the database.
"""
from __future__ import annotations

import logging
import secrets
from typing import Optional

from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)

DIRECTIONS = ('left', 'right')
CHALLENGE_TTL_SECONDS = 180
_KEY = 'face-turn-challenge:{employee}:{session}'

MISSING_CHALLENGE_MESSAGE = (
    'This face check could not be confirmed. Please reload the page and punch again.'
)


def challenge_enforced() -> bool:
    return bool(getattr(settings, 'FACE_DIRECTED_TURN_CHALLENGE', False))


def _key(employee, capture_session_id: str) -> str:
    return _KEY.format(employee=employee.pk, session=capture_session_id)


def issue_challenge(employee, capture_session_id: str) -> str:
    """A fresh direction for this capture session (a retry in the same session simply gets a new one)."""
    direction = secrets.choice(DIRECTIONS)
    cache.set(_key(employee, capture_session_id), direction, timeout=CHALLENGE_TTL_SECONDS)
    return direction


def spend_challenge(employee, capture_session_id: str) -> Optional[str]:
    """The direction issued for this session, removed so it cannot be used again; None when there is none."""
    if not capture_session_id:
        return None
    key = _key(employee, capture_session_id)
    direction = cache.get(key)
    if direction is not None:
        cache.delete(key)
    return direction


def refusal_for_punch(employee, capture_session_id: str) -> Optional[str]:
    """None when the punch may continue; otherwise the user-facing message. Only enforced with the switch on."""
    if not challenge_enforced():
        return None
    if spend_challenge(employee, capture_session_id) is None:
        logger.warning('Face punch without a valid turn challenge refused for employee %s', employee.pk)
        return MISSING_CHALLENGE_MESSAGE
    return None
