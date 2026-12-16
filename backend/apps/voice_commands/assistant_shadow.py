"""
Shadow mode of the AI planner (TEAM_CONTEXT plan Phase 2C, VOICE_TOOL_PLANNER=shadow). After the normal answer has
been produced, the same sentence is planned in the background and the planner's choice is logged next to what the
rule engine did (VoiceAssistantEvent, event='shadow'). Nothing is executed, nothing is shown to the person, and the
answer they got is not changed or delayed - the comparison runs on a Celery worker.

Cost guard: every shadow plan is a paid Sarvam call, so at most VOICE_SHADOW_MAX_PER_DAY run per day (default 500,
counted in the cache); over the cap the comparison is simply skipped.
"""
from __future__ import annotations

import logging

from celery import shared_task
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from apps.voice_commands.assistant_config import MAX_TRANSCRIPT_CHARS, is_shadow_mode
from apps.voice_commands.matcher import NO_MATCH_INTENT

logger = logging.getLogger(__name__)

# Rule-engine answers that are not a fresh command decision (nothing to compare).
_NOT_COMPARABLE = frozenset({'stt_confirmation'})


def _daily_cap() -> int:
    return int(getattr(settings, 'VOICE_SHADOW_MAX_PER_DAY', 500))


def _take_daily_slot() -> bool:
    key = f'voice:assistant:shadow:{timezone.localdate().isoformat()}'
    try:
        cache.add(key, 0, timeout=26 * 3600)
        return cache.incr(key) <= _daily_cap()
    except Exception:  # noqa: BLE001 - no cache, no shadow call (fail closed on cost)
        return False


def schedule(request, transcript: str, lang: str, response: dict, had_pending: bool) -> None:
    """Queue one comparison for a fresh command. Never raises; never blocks the answer on a broker problem."""
    if not is_shadow_mode() or had_pending or not transcript or not isinstance(response, dict):
        return
    rule_intent = str(response.get('intent') or '')
    if rule_intent in _NOT_COMPARABLE or response.get('is_clarification'):
        return
    if not _take_daily_slot():
        return
    try:
        compare_with_planner.apply_async(
            args=[str(request.user.pk), transcript[:MAX_TRANSCRIPT_CHARS], lang, rule_intent], retry=False,
        )
    except Exception:  # noqa: BLE001 - broker down: the comparison is skipped, the person is unaffected
        logger.warning('Voice assistant shadow comparison could not be queued', exc_info=True)


@shared_task(name='apps.voice_commands.tasks.compare_with_planner', ignore_result=True)
def compare_with_planner(user_id: str, transcript: str, lang: str, rule_intent: str) -> None:
    from apps.accounts.models import User
    from apps.voice_commands.assistant_events import record
    from apps.voice_commands.assistant_planner import plan
    from apps.voice_commands.models import VoiceAssistantEvent

    user = User.objects.filter(pk=user_id, is_active=True).first()
    if user is None:
        return
    result = plan(user, transcript, lang)
    if result is None:
        return  # planner unavailable: nothing to compare
    tools = [call.tool.name for call in result.calls]
    planner_intent = result.calls[0].tool.intent if result.calls else NO_MATCH_INTENT
    record(
        user, VoiceAssistantEvent.EVENT_SHADOW, transcript=transcript, language=lang, latency_ms=result.latency_ms,
        rule_intent=rule_intent, planner_tools=tools, agreed=planner_intent == (rule_intent or NO_MATCH_INTENT),
    )
