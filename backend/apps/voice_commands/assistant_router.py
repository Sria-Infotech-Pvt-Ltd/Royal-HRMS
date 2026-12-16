"""
Where the AI voice assistant joins the existing voice flow (TEAM_CONTEXT plan Phase 2). Called from
conversation.handle_transcript() at two points, and a no-op (returns None) unless VOICE_TOOL_PLANNER is 'on' AND the
person's seat holds voice.assistant_tools:

  answer_pending_proposal() - first: a spoken "yes"/"no" to a pending AI proposal. Only a SHORT yes-only/no-only answer
                              counts (parse_short_yes_no); a longer sentence with a yes/no in it, or a "yes" heard with
                              low speech-to-text confidence, re-asks. Anything else drops the proposal (audited) and the
                              transcript is handled as a fresh command.
  maybe_assist()            - after pending conversations were handled: the planner gets the turn when the rule engine
                              found no confident match, or the sentence holds several requests. None = the existing
                              flow (clarification, LLM fallback, no-match message) continues exactly as before.

Never routed through the planner: answers to a pending step-by-step question, confident rule matches of a single
request, and Punch In/Out itself (a "handoff" tool starts the existing Face ID flow).
"""
from __future__ import annotations

import re
from typing import Callable, Optional

from apps.voice_commands import assistant_proposals as proposals
from apps.voice_commands.approval_extractor import mentions_yes_or_no, parse_short_yes_no
from apps.voice_commands.assistant_config import MAX_READS_PER_TURN, is_planner_on_for
from apps.voice_commands import assistant_events as events
from apps.voice_commands.assistant_events import created_record_id, proposal_details, record
from apps.voice_commands.assistant_planner import Plan, PlannedCall, plan
from apps.voice_commands.assistant_tool_args import VALIDATORS, ToolArgumentError, proposal_summary, to_execution_slots
from apps.voice_commands.assistant_tools import KIND_HANDOFF, KIND_READ, KIND_WRITE, TOOLS_BY_NAME, is_permitted
from apps.voice_commands.executor import execute_intent
from apps.voice_commands.language import get_current_language, set_current_language, text
from apps.voice_commands.matcher import NO_MATCH_INTENT
from apps.voice_commands.models import VoiceAssistantEvent as Event
from apps.voice_commands.throttles import llm_fallback_allowed

ASSISTANT_INTENT = 'assistant'
# Words that join two requests in one sentence (English, Hinglish, Hindi). Deliberately narrow: a lone "and" inside
# one request ("in and out") does not count - only "and" followed by a request verb.
_MULTI_STEP_RE = re.compile(
    r"\b(?:and then|then|also|after that|as well as|phir|fir|aur|saath hi)\b"
    r"|\band\s+(?:apply|check|show|tell|cancel|raise|punch|mark|approve|reject|request|give|what)\b"
    r"|(?:फिर|और|साथ ही|तथा)",
    re.IGNORECASE,
)
_CONFIRM_HINT = {'en': ' Say "yes" to confirm or "no" to cancel.', 'hi': ' पुष्टि के लिए "हाँ" या रद्द करने के लिए "नहीं" कहें।'}
_ONE_CHANGE = {'en': ' I can make one change at a time - ask me again for the next one.', 'hi': ' मैं एक बार में एक ही बदलाव कर सकता हूँ - अगले के लिए फिर से कहें।'}
_NOTHING_PENDING = {'en': 'There is nothing waiting for your confirmation (it may have expired). Please ask again.', 'hi': 'पुष्टि के लिए कुछ भी लंबित नहीं है (शायद समय समाप्त हो गया)। कृपया फिर से कहें।'}
_CANCELLED = {'en': 'Okay, cancelled. Nothing was changed.', 'hi': 'ठीक है, रद्द कर दिया। कुछ भी नहीं बदला।'}
_REASK = {'en': 'I need a clear "yes" or "no" for this (or use the buttons).', 'hi': 'इसके लिए मुझे साफ़ "हाँ" या "नहीं" चाहिए (या बटन का उपयोग करें)।'}
_NOT_RECORDED = {'en': 'I could not record your confirmation, so nothing was changed. Please try again.',
                 'hi': 'आपकी पुष्टि दर्ज नहीं हो सकी, इसलिए कुछ भी नहीं बदला। कृपया फिर से कोशिश करें।'}
_NOT_ALLOWED = {'en': "You don't have permission to do that.", 'hi': 'आपके पास इसकी अनुमति नहीं है।'}


def payload(intent: str, message: str, *, success: bool = True, awaiting_input: bool = False,
            speech_message: Optional[str] = None, result=None, proposal: Optional[dict] = None) -> dict:
    """Same keys as conversation._payload (the frontend relies on them) plus `assistant` and `proposal`."""
    return {
        'intent': intent, 'confidence': None, 'result': result, 'message': message, 'speech_message': speech_message,
        'conversational': False, 'awaiting_input': awaiting_input, 'success': success,
        'language': get_current_language(), 'is_clarification': False, 'assistant': True,
        'proposal': {'id': proposal['id'], 'tool': proposal['tool'], 'summary': proposal['summary']} if proposal else None,
    }


def looks_multi_step(text_value: str) -> bool:
    return bool(_MULTI_STEP_RE.search(text_value or ''))


def run_decision(request, proposal_id: str, confirm: bool, method: str = events.METHOD_BUTTON) -> dict:
    """Confirm or cancel the caller's pending proposal (button or spoken). Runs it through execute_intent(), which
    checks the intent's permission again, exactly as the spoken step-by-step flow would. The "confirmed" audit row is
    written first; when that fails nothing runs (fail closed)."""
    user = request.user
    proposal = proposals.take(user.id, proposal_id)
    if proposal is None:
        return payload(ASSISTANT_INTENT, text(_NOTHING_PENDING), success=False)
    set_current_language(proposal.get('language') or get_current_language())
    spec = TOOLS_BY_NAME.get(proposal.get('tool', ''))
    if spec is None or spec.kind != KIND_WRITE:
        return payload(ASSISTANT_INTENT, text(_NOTHING_PENDING), success=False)
    details = {**proposal_details(proposal), 'confirmation_method': method}
    if not confirm:
        record(user, Event.EVENT_CANCELLED, tool=spec.name, intent=spec.intent, request=request,
               details={**details, 'reason': events.CANCEL_BY_PERSON})
        return payload(spec.intent, text(_CANCELLED))
    if not events.record_confirmed(request, tool=spec.name, intent=spec.intent, details=details):
        return payload(spec.intent, text(_NOT_RECORDED), success=False)
    outcome = execute_intent(spec.intent, request, lang=get_current_language(), slots=to_execution_slots(spec.name, proposal['arguments']))
    result_details = {'proposal_id': details['proposal_id']}
    record_id = created_record_id(outcome.data) if outcome.success else ''
    if record_id:
        result_details['record_id'] = record_id
    record(user, Event.EVENT_EXECUTED if outcome.success else Event.EVENT_FAILED, tool=spec.name, intent=spec.intent,
           success=outcome.success, request=request, details=result_details)
    return payload(spec.intent, outcome.message, success=outcome.success, speech_message=outcome.speech_message, result=outcome.data)


def _reask(pending: dict) -> dict:
    """The proposal stays pending; the person is asked again for a plain yes or no."""
    question = ' '.join([text(_REASK), str(pending.get('summary', ''))]) + text(_CONFIRM_HINT)
    return payload(ASSISTANT_INTENT, question, awaiting_input=True, proposal=pending)


def answer_pending_proposal(request, transcript: str, low_confidence: bool = False) -> Optional[dict]:
    """`low_confidence`: the transcript came from speech-to-text with a weak (or no) confidence signal - the same
    signal that sends a fresh command through conversation_stt_confirmation. Such a "yes" never confirms."""
    user = request.user
    if not is_planner_on_for(user):
        return None
    pending = proposals.pending_for(user.id)
    if not pending:
        return None
    decision = parse_short_yes_no(transcript)
    if decision is None and mentions_yes_or_no(transcript):
        return _reask(pending)  # "yes, but make it sick leave": never a confirmation, never silently dropped
    if decision is None:  # a new command: the unconfirmed proposal is dropped, never executed
        dropped = proposals.discard(user.id)
        if dropped:
            record(user, Event.EVENT_CANCELLED, tool=dropped.get('tool', ''), request=request,
                   details={**proposal_details(dropped), 'reason': events.CANCEL_NEW_COMMAND})
        return None
    if decision and low_confidence:
        return _reask(pending)
    return run_decision(request, pending['id'], decision, method=events.METHOD_VOICE)


def _run_reads(request, reads: list[PlannedCall], intent_text: str, lang: str) -> tuple[list[str], list[str], list[str]]:
    messages, speech, intents = [], [], []
    for call in reads[:MAX_READS_PER_TURN]:
        period = call.arguments.get('period') if isinstance(call.arguments.get('period'), str) else ''
        outcome = execute_intent(call.tool.intent, request, lang=lang, slots={'raw_text': (period or intent_text)[:200]})
        messages.append(outcome.message)
        speech.append(outcome.speech_message or outcome.message)
        intents.append(call.tool.intent)
        record(request.user, Event.EVENT_ANSWERED, tool=call.tool.name, intent=call.tool.intent, success=outcome.success)
    return messages, speech, intents


def _propose(request, call: PlannedCall, transcript: str) -> tuple[str, Optional[dict]]:
    """A confirmation question plus the stored proposal, or the follow-up question when an argument is missing."""
    try:
        arguments = VALIDATORS[call.tool.name](call.arguments)
    except ToolArgumentError as exc:
        return exc.message, None
    summary = proposal_summary(call.tool.name, arguments)
    proposal = proposals.create(request.user.id, call.tool.name, arguments, summary, get_current_language())
    record(request.user, Event.EVENT_PROPOSED, tool=call.tool.name, intent=call.tool.intent, transcript=transcript, request=request,
           details=proposal_details(proposal))
    return summary + text(_CONFIRM_HINT), proposal


def _respond(request, result: Plan, transcript: str, intent_text: str, lang: str, dispatch: Callable, dispatch_kwargs: dict) -> Optional[dict]:
    calls = [call for call in result.calls if is_permitted(request.user, call.tool, lang)]
    reads = [call for call in calls if call.tool.kind == KIND_READ]
    actions = [call for call in calls if call.tool.kind in (KIND_WRITE, KIND_HANDOFF)]
    if not reads and not actions:
        return None
    messages, speech, intents = _run_reads(request, reads, intent_text, lang)
    extra = text(_ONE_CHANGE) if len(actions) > 1 else ''
    if actions and actions[0].tool.kind == KIND_HANDOFF:
        record(request.user, Event.EVENT_HANDOFF, tool=actions[0].tool.name, intent=actions[0].tool.intent)
        handed = dispatch(request, actions[0].tool.intent, intent_text, None, **dispatch_kwargs)
        if messages or extra:
            handed = {**handed, 'message': ' '.join([*messages, handed.get('message') or '']) + extra,
                      'speech_message': ' '.join([*speech, handed.get('speech_message') or handed.get('message') or '']) + extra}
        return handed
    proposal = None
    if actions:
        question, proposal = _propose(request, actions[0], transcript)
        messages.append(question)
        speech.append(question)
    intent = intents[0] if len(intents) == 1 and not actions else (actions[0].tool.intent if actions and not intents else ASSISTANT_INTENT)
    return payload(intent, ' '.join(messages) + extra, speech_message=' '.join(speech) + extra,
                   awaiting_input=proposal is not None, proposal=proposal)


def maybe_assist(
    request, transcript: str, intent_text: str, lang: str, fresh_match, dispatch: Callable, dispatch_kwargs: dict,
) -> Optional[dict]:
    """`dispatch` is conversation._dispatch_matched_intent (injected - no circular import); `dispatch_kwargs` holds its
    attendance_mode / lang / latitude / longitude keyword arguments."""
    if not is_planner_on_for(request.user):
        return None
    confident_single = fresh_match.intent != NO_MATCH_INTENT and not looks_multi_step(intent_text)
    if confident_single or not llm_fallback_allowed(request):
        return None
    result = plan(request.user, transcript, lang)
    if result is None or not result.calls:
        return None
    return _respond(request, result, transcript, intent_text, lang, dispatch, dispatch_kwargs)
