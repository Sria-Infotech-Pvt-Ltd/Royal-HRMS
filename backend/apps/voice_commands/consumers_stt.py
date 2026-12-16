"""
ws/voice/stt/?lang=en|hi|auto - live speech-to-text for one utterance (TEAM_CONTEXT plan Phase 2D).

The browser streams raw 16 kHz mono PCM16 audio as binary frames and finally sends {"type": "end"}; this consumer
relays it to Sarvam's realtime STT and sends back {"type": "partial"|"final", "text"}, then {"type": "end"}. The final
text is then submitted by the browser to /api/voice/parse/ exactly like today's transcripts - streaming only replaces
HOW the words are captured, never what happens with them.

Limits (ours, enforced here): access checks in streaming_guard (switch, signed-in user, own Origin, hourly budget),
at most MAX_CHUNK_BYTES per frame, MAX_AUDIO_SECONDS of audio and MAX_SESSION_SECONDS per session. Audio is relayed,
never stored or logged.
"""
from __future__ import annotations

import asyncio
import base64
import json
import logging
from urllib.parse import parse_qs

from asgiref.sync import sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer

from apps.voice_commands import streaming_guard as guard
from apps.voice_commands import streaming_sarvam as sarvam

logger = logging.getLogger(__name__)

SAMPLE_BYTES_PER_SECOND = 32_000           # 16 kHz x 16-bit mono
MAX_CHUNK_BYTES = 16_000                   # Sarvam's per-frame cap (500 ms)
MAX_AUDIO_SECONDS = 30
MAX_SESSION_SECONDS = 45
MAX_TEXT_CHARS = 1000


def client_message(event: dict) -> dict | None:
    """Sarvam realtime event -> the small message the browser gets (or None to drop it)."""
    kind = event.get('event') if isinstance(event, dict) else None
    if kind in ('transcript.partial', 'transcript.final'):
        text = event.get('text') if isinstance(event.get('text'), str) else ''
        message = {'type': 'final' if kind == 'transcript.final' else 'partial', 'text': text[:MAX_TEXT_CHARS]}
        if kind == 'transcript.final' and isinstance(event.get('language'), str):
            message['language'] = event['language'][:8]
        confidence = event.get('language_confidence')
        if kind == 'transcript.final' and isinstance(confidence, (int, float)) and not isinstance(confidence, bool):
            message['language_confidence'] = max(0.0, min(1.0, float(confidence)))  # feeds the STT-confirmation gate
        return message
    if kind == 'session.end':
        return {'type': 'end'}
    if kind == 'error' and event.get('is_fatal'):
        return {'type': 'error', 'code': str(event.get('code', 'error'))[:40]}
    return None


class VoiceSttConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        self.upstream = None
        self.tasks: list[asyncio.Task] = []
        self.audio_bytes = 0
        self.ended = False
        refusal = await sync_to_async(guard.refusal_code)(self.scope)
        if refusal is None and not await sync_to_async(guard.take_session_slot)(self.scope['user'].pk, 'voice_stream'):
            refusal = guard.CLOSE_RATE_LIMITED
        if refusal is not None:
            await self.close(code=refusal)
            return
        query = parse_qs((self.scope.get('query_string') or b'').decode('latin-1'))
        language = sarvam.stt_language((query.get('lang') or [''])[0])
        await self.accept()
        try:
            self.upstream = await sarvam.open_upstream(sarvam.stt_url(language))
        except Exception:  # noqa: BLE001 - no key, network, handshake refused: the browser falls back
            logger.warning('Voice STT stream: could not reach Sarvam', exc_info=True)
            await self.send(text_data=json.dumps({'type': 'error', 'code': 'unavailable'}))
            await self.close(code=guard.CLOSE_UPSTREAM_FAILED)
            return
        self.tasks = [asyncio.create_task(self._relay()), asyncio.create_task(self._deadline())]

    async def receive(self, text_data=None, bytes_data=None):
        if self.upstream is None or self.ended:
            return
        if bytes_data is not None:
            await self._audio(bytes_data)
            return
        if guard.text_frame_too_large(text_data):
            return  # oversized control frame: dropped unparsed, like any other bad input
        try:
            message = json.loads(text_data or '{}')
        except ValueError:
            return
        if isinstance(message, dict) and message.get('type') == 'end':
            await self._end_upstream()

    async def _audio(self, chunk: bytes) -> None:
        if len(chunk) == 0 or len(chunk) > MAX_CHUNK_BYTES or len(chunk) % 2:
            return  # not whole PCM16 samples or too large: dropped, never forwarded
        self.audio_bytes += len(chunk)
        if self.audio_bytes > MAX_AUDIO_SECONDS * SAMPLE_BYTES_PER_SECOND:
            await self._end_upstream()
            return
        await self.upstream.send(json.dumps({'event': 'audio_input', 'audio': base64.b64encode(chunk).decode('ascii')}))

    async def _end_upstream(self) -> None:
        if not self.ended:
            self.ended = True
            await self.upstream.send(json.dumps({'event': 'end'}))

    async def _relay(self) -> None:
        try:
            async for raw in self.upstream:
                try:
                    event = json.loads(raw)
                except (TypeError, ValueError):
                    continue
                message = client_message(event)
                if message is not None:
                    await self.send(text_data=json.dumps(message))
                    if message['type'] in ('end', 'error'):
                        break
        except Exception:  # noqa: BLE001 - upstream dropped
            logger.info('Voice STT stream: upstream closed early', exc_info=True)
            await self.send(text_data=json.dumps({'type': 'error', 'code': 'upstream_closed'}))
        await self.close()

    async def _deadline(self) -> None:
        await asyncio.sleep(MAX_SESSION_SECONDS)
        await self._end_upstream()
        await asyncio.sleep(3)
        await self.close()

    async def disconnect(self, code):
        for task in getattr(self, 'tasks', []):
            if task is not asyncio.current_task():
                task.cancel()
        if getattr(self, 'upstream', None) is not None:
            try:
                await self.upstream.close()
            except Exception:  # noqa: BLE001
                pass
