"""
Proposals for AI-planned changes (TEAM_CONTEXT plan Phase 2B): a write tool never runs at once - its validated
arguments are kept here until the person confirms (button or a spoken "yes") or cancels.

  * Server-side only (Django cache: Redis in production). The client only ever holds an unguessable id.
  * Bound to the user: one pending proposal per person; another user's id never matches.
  * Short-lived: PROPOSAL_TTL_SECONDS.
  * Single use and idempotent: take() claims the id with cache.add() (atomic in Redis) before reading it, so a double
    tap, a retried request or a spoken "yes" racing the button can execute it at most once.
"""
from __future__ import annotations

import hmac
import secrets
from typing import Optional

from django.core.cache import cache
from django.utils import timezone

from apps.voice_commands.assistant_config import PROPOSAL_TTL_SECONDS


def _key(user_id) -> str:
    return f'voice:assistant:proposal:{user_id}'


def _claim_key(proposal_id: str) -> str:
    return f'voice:assistant:claimed:{proposal_id}'


def create(user_id, tool: str, arguments: dict, summary: str, language: str) -> dict:
    """Stores the proposal (replacing any earlier one of this user) and returns it."""
    proposal = {
        'id': secrets.token_urlsafe(24), 'tool': tool, 'arguments': arguments, 'summary': summary,
        'language': language, 'created_at': timezone.now().isoformat(),
    }
    cache.set(_key(user_id), proposal, timeout=PROPOSAL_TTL_SECONDS)
    return proposal


def pending_for(user_id) -> Optional[dict]:
    proposal = cache.get(_key(user_id))
    return proposal if isinstance(proposal, dict) else None


def take(user_id, proposal_id: str) -> Optional[dict]:
    """Claims and removes the user's proposal when `proposal_id` matches. None when expired, already used, or not
    this user's - the caller answers "nothing to confirm" and runs nothing."""
    if not isinstance(proposal_id, str) or not proposal_id or len(proposal_id) > 64:
        return None
    proposal = pending_for(user_id)
    if not proposal or not hmac.compare_digest(str(proposal.get('id', '')), proposal_id):
        return None
    if not cache.add(_claim_key(proposal_id), 1, timeout=PROPOSAL_TTL_SECONDS):
        return None  # claimed by a concurrent request
    cache.delete(_key(user_id))
    return proposal


def discard(user_id) -> Optional[dict]:
    """Drops the user's pending proposal (a new command replaces it). Returns what was dropped, if anything."""
    proposal = pending_for(user_id)
    if proposal:
        cache.delete(_key(user_id))
    return proposal
