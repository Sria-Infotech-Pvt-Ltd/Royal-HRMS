"""
Switches and limits of the AI voice assistant (TEAM_CONTEXT plan Phase 2). The mode is set in the app (Settings ->
Voice assistant, assistant_switches.py); the server's VOICE_TOOL_PLANNER, when set, overrides it.

Who gets the planner (mode below = the effective mode):
  * VOICE_TOOL_PLANNER = 'on'     - only people whose seat (or personal extras) hold voice.assistant_tools. That
                                    permission is a rollout switch only: every tool still checks its own permission.
  * VOICE_TOOL_PLANNER = 'shadow' - nobody gets a different answer; the planner is only compared in the background.
  * anything else ('off', unset, a typo) - off. Fails closed to today's behaviour.
"""
from __future__ import annotations

import hashlib
import hmac

from django.conf import settings

from core.permissions import has_perm

MODE_OFF = 'off'
MODE_SHADOW = 'shadow'
MODE_ON = 'on'
ROLLOUT_PERMISSION = 'voice.assistant_tools'

# Hard limits enforced in our own code (the model is never trusted to respect them).
MAX_TOOL_CALLS_PER_TURN = 4
MAX_READS_PER_TURN = 3
MAX_TRANSCRIPT_CHARS = 500
PROPOSAL_TTL_SECONDS = 300


def planner_mode() -> str:
    """off | shadow | on: the server's VOICE_TOOL_PLANNER when set, otherwise the in-app switch (assistant_switches)."""
    from apps.voice_commands.assistant_switches import planner_mode as effective_mode

    return effective_mode()


def is_planner_on_for(user) -> bool:
    """True only in 'on' mode for a signed-in user holding the rollout permission."""
    if planner_mode() != MODE_ON or not getattr(user, 'is_authenticated', False):
        return False
    return has_perm(user, ROLLOUT_PERMISSION)


def is_shadow_mode() -> bool:
    return planner_mode() == MODE_SHADOW


def transcript_hash(transcript: str) -> str:
    """Keyed hash of the normalised transcript - groups repeats without storing (or allowing a dictionary lookup of)
    what was said."""
    normalised = ' '.join((transcript or '').lower().split())
    return hmac.new(settings.SECRET_KEY.encode(), normalised.encode(), hashlib.sha256).hexdigest()
