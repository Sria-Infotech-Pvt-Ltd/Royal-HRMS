"""
The AI voice assistant switches an admin turns on and off in the app (models.VoiceAssistantSwitches).

Which value counts:
  * The server's VOICE_TOOL_PLANNER / VOICE_STREAMING_ENABLED environment variables, when set to anything, win - the
    emergency override ("off" / "False" stops the feature whatever the screen says). Unset (the default) = the in-app
    switch. A NEXT_PUBLIC_VOICE_STREAMING value set in a frontend build likewise wins in the browser.
  * Otherwise the in-app switch. A missing row, or a database error while reading it, means everything OFF.
'on' still reaches only people whose seat holds voice.assistant_tools (assistant_config.is_planner_on_for).

Cached for CACHE_SECONDS, cleared on every change; every change writes an AuditLog row. Reads touch the database, so
async callers (the WebSocket consumers) must call through sync_to_async.
"""
from __future__ import annotations

import logging
from typing import Optional

from django.conf import settings
from django.core.cache import cache
from django.db import DatabaseError, transaction

from core.responses import get_client_ip

logger = logging.getLogger(__name__)

CACHE_KEY = 'voice:assistant_switches:v1'
CACHE_SECONDS = 60
AUDIT_ACTION = 'voice_assistant_switches_changed'
AUDIT_MODULE = 'voice'
EDITABLE_FIELDS = ('assistant_mode', 'streaming')
MAX_REASON_CHARS = 500
REASON_REQUIRED_MESSAGE = 'Please give a reason for turning this check off.'
# Switches whose "off" weakens a protection (a reason is then required, like the face switches). Neither voice switch
# is one: assistant_mode and streaming switch features on, and off is the safe direction. Empty on purpose.
SAFEGUARD_FIELDS: tuple[str, ...] = ()

_DEFAULTS = {'assistant_mode': 'off', 'streaming': False}
_TRUE_WORDS = ('1', 'true', 'yes', 'on')


def stored() -> dict:
    cached = cache.get(CACHE_KEY)
    if isinstance(cached, dict):
        return cached
    from apps.voice_commands.models import VoiceAssistantSwitches

    try:
        row = VoiceAssistantSwitches.objects.filter(singleton=True).first()
    except DatabaseError:
        logger.warning('Voice assistant switches could not be read; treating every switch as off.')
        return dict(_DEFAULTS)
    values = {field: getattr(row, field) for field in EDITABLE_FIELDS} if row else dict(_DEFAULTS)
    cache.set(CACHE_KEY, values, CACHE_SECONDS)
    return values


def _normalise_mode(value) -> str:
    from apps.voice_commands.models import VoiceAssistantSwitches

    text = str(value or '').strip().lower()
    return text if text in (VoiceAssistantSwitches.MODE_SHADOW, VoiceAssistantSwitches.MODE_ON) else 'off'


def planner_override() -> Optional[str]:
    raw = str(getattr(settings, 'VOICE_TOOL_PLANNER', '') or '').strip()
    return _normalise_mode(raw) if raw else None


def streaming_override() -> Optional[bool]:
    raw = getattr(settings, 'VOICE_STREAMING_ENABLED', '')
    if isinstance(raw, bool):
        return raw
    text = str(raw or '').strip().lower()
    return (text in _TRUE_WORDS) if text else None


def planner_mode() -> str:
    override = planner_override()
    return override if override is not None else _normalise_mode(stored().get('assistant_mode'))


def streaming_enabled() -> bool:
    override = streaming_override()
    return override if override is not None else bool(stored().get('streaming'))


def _assistant_seats() -> int:
    from apps.accounts.models import PositionPermission
    from apps.voice_commands.assistant_config import ROLLOUT_PERMISSION

    return PositionPermission.objects.filter(permission__codename=ROLLOUT_PERMISSION).count()


def admin_view() -> dict:
    return {
        **stored(),
        'assistant_mode_effective': planner_mode(),
        'assistant_mode_overridden_by_server': planner_override() is not None,
        'streaming_effective': streaming_enabled(),
        'streaming_overridden_by_server': streaming_override() is not None,
        'assistant_seats': _assistant_seats(),
    }


def weakens_safeguard(changes: dict) -> bool:
    """True when the change turns a safeguard switch off (never today - SAFEGUARD_FIELDS is empty)."""
    current = stored()
    return any(field in changes and bool(current.get(field)) and not changes[field] for field in SAFEGUARD_FIELDS)


def update(request, changes: dict, reason: str = '') -> dict:
    from apps.accounts.models import AuditLog
    from apps.voice_commands.models import VoiceAssistantSwitches

    with transaction.atomic():
        row, _ = VoiceAssistantSwitches.objects.select_for_update().get_or_create(singleton=True)
        before = {field: getattr(row, field) for field in EDITABLE_FIELDS}
        for field, value in changes.items():
            setattr(row, field, value)
        row.updated_by = request.user
        row.save()
        diff = {field: [before[field], value] for field, value in changes.items() if before[field] != value}
        if diff:
            AuditLog.objects.create(
                user=request.user, action=AUDIT_ACTION, module=AUDIT_MODULE, object_id=str(row.pk),
                changes={**diff, 'reason': reason} if reason else diff, ip_address=get_client_ip(request),
            )
        transaction.on_commit(lambda: cache.delete(CACHE_KEY))
    cache.delete(CACHE_KEY)
    if diff:
        logger.info('Voice assistant switches changed by user=%s: %s', request.user.pk, sorted(diff))
    return admin_view()
