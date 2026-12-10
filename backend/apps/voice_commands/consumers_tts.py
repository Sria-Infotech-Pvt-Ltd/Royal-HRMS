"""
ws/voice/tts/ - live text-to-speech for one answer (TEAM_CONTEXT plan Phase 2D).

The browser sends ONE {"type": "speak", "text": "...", "language": "en"|"hi"}; this consumer opens Sarvam's streaming
TTS, sends the config, the text and a flush, and relays {"type": "audio", "audio": <base64 mp3>} chunks as they arrive,
then {"type": "done"}. The browser starts playing at the first chunk instead of waiting for the whole file, and falls
back to the existing POST /api/voice/speak/ on any error. Same access checks as speech-to-text (streaming_guard), with
the VOICE_SPEAK_RATE budget. The text the browser asks to speak is always text the server already sent it.
"""
from __future__ import annotations

import asyncio
import json
import logging

from asgiref.sync import sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer

from apps.voice_commands import sarvam_client
from apps.voice_commands import streaming_guard as guard
from apps.voice_commands import streaming_sarvam as sarvam

logger = logging.getLogger(__name__)

MAX_SESSION_SECONDS = 30
MAX_AUDIO_CHUNK_CHARS = 1_000_000  # base64 characters per relayed chunk


def audio_message(event: dict) -> dict | None:
    """Sarvam TTS event -> the browser message (or None to drop it)."""
    kind = event.get('type') if isinstance(event, dict) else None
    data = event.get('data') if isinstance(event, dict) and isinstance(event.get('data'), dict) else {}
    if kind == 'audio' and isinstance(data.get('audio'), str) and len(data['audio']) <= MAX_AUDIO_CHUNK_CHARS:
        return {'type': 'audio', 'audio': data['audio'], 'content_type': str(data.get('content_type') or 'audio/mpeg')[:40]}
    if kind == 'event' and data.get('event_type') == 'final':
        return {'type': 'done'}
    if kind == 'error':
        return {'type': 'error', 'code': str(data.get('code', 'error'))[:40]}
    return None


def validate_speak(message) -> tuple[str, str] | None:
    if not isinstance(message, dict) or message.get('type') != 'speak':
        return None
    text = message.get('text')
    language = message.get('language') if message.get('language') in sarvam.TTS_LANGUAGES else 'en'
    if not isinstance(text, str) or not text.strip() or len(text) > sarvam_client.TTS_MAX_TEXT_LENGTH:
        return None
    return text.strip(), language


class VoiceTtsConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        self.upstream = None
        self.task = None
        self.started = False
        refusal = await sync_to_async(guard.refusal_code)(self.scope)
        if refusal is None and not await sync_to_async(guard.take_session_slot)(self.scope['user'].pk, 'voice_speak'):
            refusal = guard.CLOSE_RATE_LIMITED
        if refusal is not None:
            await self.close(code=refusal)
            return
        await self.accept()

    async def receive(self, text_data=None, bytes_data=None):
        if self.started or text_data is None:
            return  # one answer per socket; binary frames are ignored
        request = None
        if not guard.text_frame_too_large(text_data):  # oversized frames are refused unparsed
            try:
                request = validate_speak(json.loads(text_data))
            except ValueError:
                request = None
        if request is None:
            await self.send(text_data=json.dumps({'type': 'error', 'code': 'invalid_request'}))
            await self.close()
            return
        self.started = True
        self.task = asyncio.create_task(self._speak(*request))

    async def _speak(self, text: str, language: str) -> None:
        try:
            self.upstream = await sarvam.open_upstream(sarvam.tts_url())
            await self.upstream.send(json.dumps(sarvam.tts_config(language)))
            await self.upstream.send(json.dumps({'type': 'text', 'data': {'text': text}}))
            await self.upstream.send(json.dumps({'type': 'flush'}))
            async with asyncio.timeout(MAX_SESSION_SECONDS):
                async for raw in self.upstream:
                    try:
                        message = audio_message(json.loads(raw))
                    except (TypeError, ValueError):
                        continue
                    if message is not None:
                        await self.send(text_data=json.dumps(message))
                        if message['type'] in ('done', 'error'):
                            break
        except Exception:  # noqa: BLE001 - no key, network, timeout: the browser falls back to POST /speak/
            logger.warning('Voice TTS stream failed', exc_info=True)
            await self.send(text_data=json.dumps({'type': 'error', 'code': 'unavailable'}))
        await self.close()

    async def disconnect(self, code):
        if self.task is not None and self.task is not asyncio.current_task():
            self.task.cancel()
        if self.upstream is not None:
            try:
                await self.upstream.close()
            except Exception:  # noqa: BLE001
                pass
