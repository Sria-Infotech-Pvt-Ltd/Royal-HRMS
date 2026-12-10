"""Celery task discovery for voice_commands: the shadow-mode planner comparison (assistant_shadow.py) and the daily
VoiceAssistantEvent retention purge (assistant_retention.py)."""
from apps.voice_commands.assistant_retention import purge_old_voice_assistant_events  # noqa: F401 - registers the task
from apps.voice_commands.assistant_shadow import compare_with_planner  # noqa: F401 - registers the task

__all__ = ['compare_with_planner', 'purge_old_voice_assistant_events']
