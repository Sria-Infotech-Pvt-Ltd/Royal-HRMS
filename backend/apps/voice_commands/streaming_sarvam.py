"""
Connections to Sarvam's streaming speech APIs (TEAM_CONTEXT plan Phase 2D), per docs.sarvam.ai (read 2026-12-03):

  Speech-to-text, realtime: wss://api.sarvam.ai/speech-to-text-realtime/ws
    query: language_code (en-IN / hi-IN / auto), model, encoding=linear16, sample_rate=16000, stream_type
    send:  {"event": "audio_input", "audio": <base64 PCM16 mono 16 kHz>}, {"event": "end"}
    recv:  {"event": "transcript.partial"|"transcript.final", "text", "language"?}, {"event": "session.end"},
           {"event": "error", "code", "is_fatal", "message"}
  Text-to-speech: wss://api.sarvam.ai/text-to-speech/ws?model=...&send_completion_event=true
    send:  {"type": "config", "data": {...}}, {"type": "text", "data": {"text"}}, {"type": "flush"}
    recv:  {"type": "audio", "data": {"audio": <base64>, "content_type"}}, {"type": "event", "data": {"event_type": "final"}},
           {"type": "error", "data": {"message", "code"}}
Auth: the API key in the `api-subscription-key` header - server side only, never sent to the browser.
"""
from __future__ import annotations

from urllib.parse import urlencode

from django.conf import settings

from apps.voice_commands import sarvam_client

STT_REALTIME_URL = 'wss://api.sarvam.ai/speech-to-text-realtime/ws'
TTS_STREAM_URL = 'wss://api.sarvam.ai/text-to-speech/ws'
STT_LANGUAGES = {'en': 'en-IN', 'hi': 'hi-IN', 'auto': 'auto'}
TTS_LANGUAGES = {'en': 'en-IN', 'hi': 'hi-IN'}
OPEN_TIMEOUT_SECONDS = 10
MAX_UPSTREAM_MESSAGE_BYTES = 1_048_576


class StreamingNotConfigured(Exception):
    """No SARVAM_API_KEY - the consumer refuses the session (the browser falls back to the existing upload path)."""


def stt_language(raw: str | None) -> str:
    return STT_LANGUAGES.get((raw or '').strip().lower(), 'auto')


def stt_url(language_code: str) -> str:
    query = urlencode({
        'language_code': language_code, 'model': getattr(settings, 'VOICE_STT_STREAM_MODEL', sarvam_client.STT_MODEL),
        'encoding': 'linear16', 'sample_rate': '16000', 'stream_type': 'balanced',
    })
    return f'{STT_REALTIME_URL}?{query}'


def tts_url() -> str:
    query = urlencode({'model': getattr(settings, 'VOICE_TTS_STREAM_MODEL', sarvam_client.TTS_MODEL), 'send_completion_event': 'true'})
    return f'{TTS_STREAM_URL}?{query}'


def tts_config(language: str) -> dict:
    return {'type': 'config', 'data': {
        'language_code': TTS_LANGUAGES.get(language, 'en-IN'), 'speaker': sarvam_client.TTS_DEFAULT_SPEAKER,
        'output_audio_codec': 'mp3', 'min_buffer_size': 50, 'max_chunk_length': 150,
    }}


def _headers() -> dict:
    if not sarvam_client.is_configured():
        raise StreamingNotConfigured('SARVAM_API_KEY is not configured.')
    return {'api-subscription-key': settings.SARVAM_API_KEY}


async def open_upstream(url: str):
    """One WebSocket to Sarvam. Patched in tests - never reached without a key."""
    from websockets.asyncio.client import connect

    return await connect(url, additional_headers=_headers(), open_timeout=OPEN_TIMEOUT_SECONDS, max_size=MAX_UPSTREAM_MESSAGE_BYTES)
