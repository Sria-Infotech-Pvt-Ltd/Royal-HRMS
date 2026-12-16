"""
Recording of AI voice-assistant steps (TEAM_CONTEXT plan Phase 2): a VoiceAssistantEvent row for metrics and shadow
comparisons, plus an AuditLog row (same table /dashboard/audit reads) for every change-related step - proposed,
confirmed, cancelled, executed, failed.

Best-effort everywhere except one place: the "confirmed" audit row of a change is written with record_confirmed()
BEFORE the change runs, and a failed write stops the change (assistant_router fails closed). Every other failed write
is logged and never breaks the voice answer.

Audit evidence (`details`) holds the proposal id, the confirmation summary that was shown (built only from validated
values), the validated arguments (every one of them is shown in that summary), how it was confirmed ("button" or
"voice"), a cancel reason, and the id of the record a change created. Never a transcript.
"""
from __future__ import annotations

import logging
from typing import Optional

from apps.voice_commands import audit
from apps.voice_commands.assistant_config import transcript_hash
from apps.voice_commands.models import VoiceAssistantEvent

logger = logging.getLogger(__name__)

ACTION_ASSISTANT = 'voice_assistant'
_AUDITED = {
    VoiceAssistantEvent.EVENT_PROPOSED, VoiceAssistantEvent.EVENT_CONFIRMED, VoiceAssistantEvent.EVENT_CANCELLED,
    VoiceAssistantEvent.EVENT_EXECUTED, VoiceAssistantEvent.EVENT_FAILED,
}
METHOD_BUTTON = 'button'
METHOD_VOICE = 'voice'
CANCEL_BY_PERSON = 'cancelled_by_person'
CANCEL_NEW_COMMAND = 'replaced_by_new_command'


def proposal_details(proposal: Optional[dict]) -> dict:
    """The audit evidence of a stored proposal (assistant_proposals.create)."""
    if not proposal:
        return {}
    return {
        'proposal_id': str(proposal.get('id', '')), 'summary': str(proposal.get('summary', '')),
        'arguments': proposal.get('arguments') if isinstance(proposal.get('arguments'), dict) else {},
    }


def created_record_id(data) -> str:
    """The id of the record an executor created or changed, when its result carries one."""
    record_id = data.get('id') if isinstance(data, dict) else None
    return str(record_id) if isinstance(record_id, (str, int)) and not isinstance(record_id, bool) else ''


def _changes(event: str, tool: str, intent: str, success: Optional[bool], details: Optional[dict]) -> dict:
    return {'event': event, 'tool': tool, 'intent': intent, 'success': success, **(details or {})}


def _actor_branch(user) -> str:
    """The acting employee's branch, so branch-scoped auditors see their branch's assistant rows ('' when unknown)."""
    branch = getattr(user, 'branch', '')
    return branch if isinstance(branch, str) else ''


def _store_event(user, event: str, tool: str, intent: str, success, language: str, latency_ms, transcript: str, shadow: dict) -> None:
    try:
        VoiceAssistantEvent.objects.create(
            user=user if getattr(user, 'pk', None) else None, event=event, tool=tool[:64], intent=intent[:64],
            success=success, language=language[:8], latency_ms=latency_ms,
            transcript_hash=transcript_hash(transcript) if transcript else '',
            rule_intent=str(shadow.get('rule_intent', ''))[:64], planner_tools=shadow.get('planner_tools', []),
            agreed=shadow.get('agreed'),
        )
    except Exception:  # noqa: BLE001 - metrics are a side effect, never a precondition
        logger.exception('Voice assistant: failed to record event=%s user=%s', event, getattr(user, 'pk', None))


def record(
    user, event: str, *, tool: str = '', intent: str = '', success: Optional[bool] = None, transcript: str = '',
    language: str = '', latency_ms: Optional[int] = None, request=None, details: Optional[dict] = None, **shadow,
) -> None:
    _store_event(user, event, tool, intent, success, language, latency_ms, transcript, shadow)
    if request is not None and event in _AUDITED:
        audit._record(request, ACTION_ASSISTANT, _changes(event, tool, intent, success, details), branch=_actor_branch(user))


def record_confirmed(request, *, tool: str, intent: str, details: dict) -> bool:
    """Writes the "confirmed" audit row of a change BEFORE it runs. False when that write failed: the caller must not
    run the change. The metrics row stays best-effort."""
    user = request.user
    event = VoiceAssistantEvent.EVENT_CONFIRMED
    try:
        audit.write_strict(request, ACTION_ASSISTANT, _changes(event, tool, intent, None, details), branch=_actor_branch(user))
    except Exception:  # noqa: BLE001 - any failure means no evidence, so nothing may run
        logger.exception('Voice assistant: confirmation audit write failed, change not run, user=%s', getattr(user, 'pk', None))
        return False
    _store_event(user, event, tool, intent, None, '', None, '', {})
    return True
