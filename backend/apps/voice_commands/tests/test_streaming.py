"""
Live voice WebSockets (TEAM_CONTEXT plan Phase 2D): access checks (switch, sign-in, Origin, hourly budget), the
relay to/from a fake Sarvam upstream, size/format limits, and fall-back signalling. No network - open_upstream is
patched with an in-memory stand-in.
"""
from __future__ import annotations

import asyncio
import base64
import json
from types import SimpleNamespace
from unittest.mock import patch

from channels.testing import WebsocketCommunicator
from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

from apps.voice_commands import consumers_stt, consumers_tts
from apps.voice_commands import streaming_guard as guard
from apps.voice_commands import streaming_sarvam as sarvam
from apps.voice_commands.routing import websocket_urlpatterns
from channels.routing import URLRouter

ORIGIN = 'http://localhost:3000'
USER = SimpleNamespace(pk='user-1', is_authenticated=True, is_active=True)
ANONYMOUS = SimpleNamespace(pk=None, is_authenticated=False, is_active=False)
STREAMING = dict(VOICE_STREAMING_ENABLED=True, CORS_ALLOWED_ORIGINS=[ORIGIN], CSRF_TRUSTED_ORIGINS=[])


class FakeUpstream:
    """Stands in for a Sarvam WebSocket: records what was sent, yields queued events, None ends the stream."""

    def __init__(self):
        self.sent: list[dict] = []
        self.events: asyncio.Queue = asyncio.Queue()
        self.closed = False

    async def send(self, message: str) -> None:
        self.sent.append(json.loads(message))

    def push(self, *events) -> None:
        for event in events:
            self.events.put_nowait(event)

    def __aiter__(self):
        return self

    async def __anext__(self):
        event = await self.events.get()
        if event is None:
            raise StopAsyncIteration
        return json.dumps(event)

    async def close(self) -> None:
        self.closed = True


class WithUser:
    """Sets scope['user'] the way the cookie-JWT middleware does in production."""

    def __init__(self, app, user):
        self.app, self.user = app, user

    async def __call__(self, scope, receive, send):
        return await self.app({**scope, 'user': self.user}, receive, send)


def communicator(path: str, user=USER, origin: str | None = ORIGIN) -> WebsocketCommunicator:
    headers = [(b'origin', origin.encode())] if origin else []
    return WebsocketCommunicator(WithUser(URLRouter(websocket_urlpatterns), user), path, headers=headers)


class GuardTests(SimpleTestCase):
    def test_parse_rate(self):
        self.assertEqual(guard.parse_rate('120/hour'), (120, 3600))
        self.assertEqual(guard.parse_rate('5/m'), (5, 60))
        self.assertEqual(guard.parse_rate('nonsense'), (60, 3600))

    @override_settings(CORS_ALLOWED_ORIGINS=['https://aira.example/'], CSRF_TRUSTED_ORIGINS=[])
    def test_origin_must_be_one_of_ours(self):
        scope = lambda origin: {'headers': [(b'origin', origin.encode())] if origin else []}  # noqa: E731
        self.assertTrue(guard.origin_allowed(scope('https://aira.example')))
        self.assertFalse(guard.origin_allowed(scope('https://evil.example')))
        self.assertFalse(guard.origin_allowed(scope('')))

    def test_session_budget_counts_and_fails_closed(self):
        cache.clear()
        rates = {'DEFAULT_THROTTLE_RATES': {'voice_stream': '2/hour'}}
        with override_settings(REST_FRAMEWORK=rates):
            self.assertEqual([guard.take_session_slot('u', 'voice_stream') for _ in range(3)], [True, True, False])
        with patch('apps.voice_commands.streaming_guard.cache.incr', side_effect=ConnectionError):
            self.assertFalse(guard.take_session_slot('u2', 'voice_stream'))

    def test_language_and_urls(self):
        self.assertEqual(sarvam.stt_language('hi'), 'hi-IN')
        self.assertEqual(sarvam.stt_language('klingon'), 'auto')
        self.assertIn('encoding=linear16', sarvam.stt_url('en-IN'))
        self.assertIn('send_completion_event=true', sarvam.tts_url())
        self.assertNotIn('key', sarvam.stt_url('en-IN').lower())

    def test_no_key_never_connects(self):
        with patch('apps.voice_commands.sarvam_client.is_configured', return_value=False):
            with self.assertRaises(sarvam.StreamingNotConfigured):
                sarvam._headers()


class MessageMappingTests(SimpleTestCase):
    def test_stt_events(self):
        self.assertEqual(consumers_stt.client_message({'event': 'transcript.partial', 'text': 'leave'}), {'type': 'partial', 'text': 'leave'})
        self.assertEqual(consumers_stt.client_message({'event': 'transcript.final', 'text': 'x' * 5000, 'language': 'hi-IN'})['text'], 'x' * 1000)
        self.assertEqual(consumers_stt.client_message({'event': 'session.end'}), {'type': 'end'})
        self.assertEqual(consumers_stt.client_message({'event': 'error', 'is_fatal': True, 'code': 'inactivity_timeout'})['type'], 'error')
        self.assertIsNone(consumers_stt.client_message({'event': 'error', 'is_fatal': False, 'code': 'chunk_too_large'}))
        self.assertIsNone(consumers_stt.client_message({'event': 'vad.speech_start'}))
        final = consumers_stt.client_message({'event': 'transcript.final', 'text': 'haan', 'language': 'hi-IN', 'language_confidence': 1.7})
        self.assertEqual(final['language_confidence'], 1.0)
        self.assertNotIn('language_confidence', consumers_stt.client_message({'event': 'transcript.final', 'text': 'a', 'language_confidence': 'x'}))
        self.assertIsNone(consumers_stt.client_message('junk'))

    def test_tts_events_and_requests(self):
        self.assertEqual(consumers_tts.audio_message({'type': 'audio', 'data': {'audio': 'QUJD', 'content_type': 'audio/mpeg'}})['audio'], 'QUJD')
        self.assertEqual(consumers_tts.audio_message({'type': 'event', 'data': {'event_type': 'final'}}), {'type': 'done'})
        self.assertIsNone(consumers_tts.audio_message({'type': 'audio', 'data': {'audio': 5}}))
        self.assertEqual(consumers_tts.validate_speak({'type': 'speak', 'text': ' Hello ', 'language': 'hi'}), ('Hello', 'hi'))
        self.assertEqual(consumers_tts.validate_speak({'type': 'speak', 'text': 'Hi', 'language': 'fr'}), ('Hi', 'en'))
        self.assertIsNone(consumers_tts.validate_speak({'type': 'speak', 'text': 'x' * 2501}))
        self.assertIsNone(consumers_tts.validate_speak({'type': 'speak', 'text': '   '}))
        self.assertIsNone(consumers_tts.validate_speak({'type': 'other', 'text': 'Hi'}))


@override_settings(**STREAMING)
class SttConsumerTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.upstream = FakeUpstream()
        patcher = patch('apps.voice_commands.consumers_stt.sarvam.open_upstream', side_effect=self.open)
        self.opened = patcher.start()
        self.addCleanup(patcher.stop)

    async def open(self, url):
        self.url = url
        return self.upstream

    async def assert_refused(self, code: int, **kwargs):
        socket = communicator('/ws/voice/stt/', **kwargs)
        connected, close_code = await socket.connect()
        self.assertFalse(connected)
        self.assertEqual(close_code, code)
        self.opened.assert_not_called()

    @override_settings(VOICE_STREAMING_ENABLED=False)
    async def test_refused_while_switched_off(self):
        await self.assert_refused(guard.CLOSE_DISABLED)

    async def test_refused_when_signed_out(self):
        await self.assert_refused(guard.CLOSE_UNAUTHENTICATED, user=ANONYMOUS)

    async def test_refused_from_another_site_or_without_origin(self):
        await self.assert_refused(guard.CLOSE_FORBIDDEN_ORIGIN, origin='https://evil.example')
        await self.assert_refused(guard.CLOSE_FORBIDDEN_ORIGIN, origin=None)

    async def test_refused_over_the_hourly_budget(self):
        with patch('apps.voice_commands.consumers_stt.guard.take_session_slot', return_value=False):
            await self.assert_refused(guard.CLOSE_RATE_LIMITED)

    async def test_relays_audio_and_transcripts(self):
        socket = communicator('/ws/voice/stt/?lang=hi')
        connected, _ = await socket.connect()
        self.assertTrue(connected)
        self.assertIn('language_code=hi-IN', self.url)
        await socket.send_to(bytes_data=b'\x01\x02' * 1600)          # 100 ms of audio
        await socket.send_to(bytes_data=b'\x01\x02\x03')              # odd length: not whole samples
        await socket.send_to(bytes_data=b'\x00' * 20_000)             # over the per-frame cap
        await socket.send_to(text_data=json.dumps({'type': 'end'}))
        for _ in range(100):  # Sarvam answers only after it has the audio: wait until the end marker was relayed
            if {'event': 'end'} in self.upstream.sent:
                break
            await asyncio.sleep(0.01)
        self.upstream.push({'event': 'transcript.partial', 'text': 'mera'},
                           {'event': 'transcript.final', 'text': 'mera leave balance', 'language': 'hi-IN'},
                           {'event': 'session.end'})
        self.assertEqual(await socket.receive_json_from(), {'type': 'partial', 'text': 'mera'})
        self.assertEqual(await socket.receive_json_from(), {'type': 'final', 'text': 'mera leave balance', 'language': 'hi-IN'})
        self.assertEqual(await socket.receive_json_from(), {'type': 'end'})
        audio = [m for m in self.upstream.sent if m.get('event') == 'audio_input']
        self.assertEqual(len(audio), 1)
        self.assertEqual(base64.b64decode(audio[0]['audio']), b'\x01\x02' * 1600)
        self.assertEqual(self.upstream.sent[-1], {'event': 'end'})
        await socket.disconnect()
        self.assertTrue(self.upstream.closed)

    async def test_oversized_text_frame_is_dropped_unparsed(self):
        socket = communicator('/ws/voice/stt/')
        await socket.connect()
        with patch('apps.voice_commands.consumers_stt.json.loads') as loads:
            await socket.send_to(text_data='{"type": "end", "pad": "' + 'x' * guard.MAX_TEXT_FRAME_CHARS + '"}')
            await asyncio.sleep(0.05)
            loads.assert_not_called()
        self.assertNotIn({'event': 'end'}, self.upstream.sent)
        await socket.disconnect()

    async def test_audio_cap_ends_the_utterance(self):
        with patch.object(consumers_stt, 'MAX_AUDIO_SECONDS', 0.1):
            socket = communicator('/ws/voice/stt/')
            await socket.connect()
            for _ in range(3):
                await socket.send_to(bytes_data=b'\x00\x00' * 1600)
            await asyncio.sleep(0.05)
            self.assertIn({'event': 'end'}, self.upstream.sent)
            self.assertEqual(len([m for m in self.upstream.sent if m.get('event') == 'audio_input']), 1)
            await socket.disconnect()

    async def test_fatal_upstream_error_is_reported(self):
        socket = communicator('/ws/voice/stt/')
        await socket.connect()
        self.upstream.push({'event': 'error', 'is_fatal': True, 'code': 'invalid_subscription_key', 'message': 'secret detail'})
        message = await socket.receive_json_from()
        self.assertEqual(message, {'type': 'error', 'code': 'invalid_subscription_key'})
        await socket.disconnect()

    async def test_upstream_unreachable_tells_the_browser_to_fall_back(self):
        self.opened.side_effect = OSError('no route')
        socket = communicator('/ws/voice/stt/')
        connected, _ = await socket.connect()
        self.assertTrue(connected)
        self.assertEqual(await socket.receive_json_from(), {'type': 'error', 'code': 'unavailable'})
        self.assertEqual((await socket.receive_output())['type'], 'websocket.close')


@override_settings(**STREAMING)
class TtsConsumerTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.upstream = FakeUpstream()
        patcher = patch('apps.voice_commands.consumers_tts.sarvam.open_upstream', side_effect=self.open)
        self.opened = patcher.start()
        self.addCleanup(patcher.stop)

    async def open(self, url):
        return self.upstream

    async def test_streams_audio_chunks_then_done(self):
        socket = communicator('/ws/voice/tts/')
        self.assertTrue((await socket.connect())[0])
        await socket.send_json_to({'type': 'speak', 'text': 'Your leave balance is ready.', 'language': 'en'})
        self.upstream.push({'type': 'audio', 'data': {'audio': 'QUJD', 'content_type': 'audio/mpeg'}},
                           {'type': 'event', 'data': {'event_type': 'final'}})
        self.assertEqual((await socket.receive_json_from())['audio'], 'QUJD')
        self.assertEqual(await socket.receive_json_from(), {'type': 'done'})
        self.assertEqual([m['type'] for m in self.upstream.sent], ['config', 'text', 'flush'])
        self.assertEqual(self.upstream.sent[0]['data']['language_code'], 'en-IN')
        self.assertEqual(self.upstream.sent[1]['data']['text'], 'Your leave balance is ready.')
        await socket.disconnect()

    async def test_invalid_request_is_refused_without_calling_sarvam(self):
        socket = communicator('/ws/voice/tts/')
        await socket.connect()
        await socket.send_json_to({'type': 'speak', 'text': 'x' * 3000})
        self.assertEqual(await socket.receive_json_from(), {'type': 'error', 'code': 'invalid_request'})
        self.opened.assert_not_called()

    async def test_oversized_text_frame_is_refused_unparsed(self):
        socket = communicator('/ws/voice/tts/')
        await socket.connect()
        with patch('apps.voice_commands.consumers_tts.json.loads', wraps=json.loads) as loads:
            await socket.send_to(text_data='{"type": "speak", "text": "' + 'x' * guard.MAX_TEXT_FRAME_CHARS + '"}')
            self.assertEqual(await socket.receive_json_from(), {'type': 'error', 'code': 'invalid_request'})
        # json.loads is the module-wide function, so the test's own reply parsing shows up too: only the big frame matters.
        self.assertFalse([c for c in loads.call_args_list if len(str(c.args[0])) > guard.MAX_TEXT_FRAME_CHARS])
        self.opened.assert_not_called()

    @override_settings(VOICE_STREAMING_ENABLED=False)
    async def test_refused_while_switched_off(self):
        connected, code = await communicator('/ws/voice/tts/').connect()
        self.assertFalse(connected)
        self.assertEqual(code, guard.CLOSE_DISABLED)

    async def test_upstream_failure_tells_the_browser_to_fall_back(self):
        self.opened.side_effect = OSError('down')
        socket = communicator('/ws/voice/tts/')
        await socket.connect()
        await socket.send_json_to({'type': 'speak', 'text': 'Hello', 'language': 'hi'})
        self.assertEqual(await socket.receive_json_from(), {'type': 'error', 'code': 'unavailable'})
