"""
In-app AI voice assistant switches (models.VoiceAssistantSwitches, assistant_switches, views_switches).

Covers: off by default, which value counts (server override vs the app), the planner mode and the live-speech guard
following the app, the browser endpoint, who may read and change the switches, and the audit trail.
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

from django.core.cache import cache
from django.db import DatabaseError
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog
from apps.voice_commands import assistant_config, assistant_switches as switches
from apps.voice_commands import streaming_guard as guard
from apps.voice_commands.models import VoiceAssistantSwitches

BROWSER_URL = reverse('voice-switches')
ADMIN_URL = reverse('voice-switches-admin')


def _login(email: str) -> APIClient:
    client = APIClient()
    response = client.post(reverse('login'), {'email': email, 'password': 'TestPass123!'}, format='json')
    assert response.status_code == 200, response.data
    return client


def _set(**values) -> None:
    VoiceAssistantSwitches.objects.update_or_create(singleton=True, defaults=values)
    cache.delete(switches.CACHE_KEY)


@override_settings(VOICE_TOOL_PLANNER='', VOICE_STREAMING_ENABLED='')
class EffectiveValueTests(TestCase):
    def setUp(self):
        cache.delete(switches.CACHE_KEY)

    def test_everything_is_off_without_a_row(self):
        self.assertEqual(assistant_config.planner_mode(), 'off')
        self.assertFalse(switches.streaming_enabled())
        self.assertEqual(guard.refusal_code({'user': None}), guard.CLOSE_DISABLED)

    def test_the_app_decides_the_planner_mode(self):
        for stored, expected in [('shadow', 'shadow'), ('on', 'on'), ('off', 'off'), ('nonsense', 'off')]:
            with self.subTest(stored):
                _set(assistant_mode=stored)
                self.assertEqual(assistant_config.planner_mode(), expected)
        _set(assistant_mode='shadow')
        self.assertTrue(assistant_config.is_shadow_mode())

    def test_on_still_needs_the_seat_permission(self):
        _set(assistant_mode='on')
        employee = make_user('voice-switch-plain@test.com')
        pilot = make_user('voice-switch-pilot@test.com', role=make_role('voice_pilot', permission_codenames=['voice.assistant_tools']))
        self.assertFalse(assistant_config.is_planner_on_for(employee))
        self.assertTrue(assistant_config.is_planner_on_for(pilot))

    def test_live_speech_follows_the_app(self):
        _set(streaming=True)
        self.assertTrue(guard.streaming_enabled())
        self.assertEqual(guard.refusal_code({'user': None}), guard.CLOSE_UNAUTHENTICATED)   # past the switch

    def test_the_server_settings_override_the_app_both_ways(self):
        _set(assistant_mode='on', streaming=True)
        with override_settings(VOICE_TOOL_PLANNER='off', VOICE_STREAMING_ENABLED='False'):
            self.assertEqual(assistant_config.planner_mode(), 'off')
            self.assertFalse(switches.streaming_enabled())
        _set(assistant_mode='off', streaming=False)
        with override_settings(VOICE_TOOL_PLANNER='shadow', VOICE_STREAMING_ENABLED=True):
            self.assertEqual(assistant_config.planner_mode(), 'shadow')
            self.assertTrue(switches.streaming_enabled())

    def test_a_database_error_means_everything_off(self):
        _set(assistant_mode='on', streaming=True)
        cache.delete(switches.CACHE_KEY)
        with patch.object(VoiceAssistantSwitches.objects, 'filter', side_effect=DatabaseError('down')):
            self.assertEqual(assistant_config.planner_mode(), 'off')
            self.assertFalse(switches.streaming_enabled())


@override_settings(VOICE_TOOL_PLANNER='', VOICE_STREAMING_ENABLED='')
class EndpointTests(TestCase):
    def setUp(self):
        cache.delete(switches.CACHE_KEY)
        make_user('voice-switch-employee@test.com')
        make_user('voice-switch-viewer@test.com', role=make_role('voice_viewer', permission_codenames=['settings.view']))
        make_user('voice-switch-admin@test.com', role=make_role('voice_admin', permission_codenames=['settings.view', 'settings.edit']))
        self.employee = _login('voice-switch-employee@test.com')
        self.viewer = _login('voice-switch-viewer@test.com')
        self.admin = _login('voice-switch-admin@test.com')

    def test_every_signed_in_person_reads_only_the_live_speech_switch(self):
        _set(streaming=True, assistant_mode='on')
        response = self.employee.get(BROWSER_URL)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['data'], {'streaming': True})
        self.assertEqual(APIClient().get(BROWSER_URL).status_code, 401)

    def test_only_settings_view_reads_and_only_settings_edit_changes(self):
        self.assertEqual(self.employee.get(ADMIN_URL).status_code, 403)
        self.assertEqual(self.viewer.get(ADMIN_URL).status_code, 200)
        self.assertEqual(self.viewer.patch(ADMIN_URL, {'streaming': True}, format='json').status_code, 403)
        self.assertEqual(self.employee.patch(ADMIN_URL, {'assistant_mode': 'on'}, format='json').status_code, 403)
        self.assertEqual(assistant_config.planner_mode(), 'off')

    def test_a_change_takes_effect_at_once_and_is_audited(self):
        response = self.admin.patch(ADMIN_URL, {'assistant_mode': 'shadow', 'streaming': True}, format='json')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['data']['assistant_mode_effective'], 'shadow')
        self.assertTrue(assistant_config.is_shadow_mode())
        self.assertTrue(self.employee.get(BROWSER_URL).data['data']['streaming'])
        log = AuditLog.objects.get(action=switches.AUDIT_ACTION)
        self.assertEqual(log.changes, {'assistant_mode': ['off', 'shadow'], 'streaming': [False, True]})
        self.assertEqual(log.user.email, 'voice-switch-admin@test.com')

    def test_invalid_input_is_refused(self):
        for body in [{}, {'assistant_mode': 'maybe'}, {'streaming': 'perhaps'}]:
            with self.subTest(body):
                self.assertEqual(self.admin.patch(ADMIN_URL, body, format='json').status_code, 422)
        self.assertEqual(VoiceAssistantSwitches.objects.count(), 0)

    def test_a_reason_is_optional_trimmed_and_audited(self):
        _set(streaming=True, assistant_mode='on')
        response = self.admin.patch(ADMIN_URL, {'streaming': False, 'reason': '  Provider outage  '}, format='json')
        self.assertEqual(response.status_code, 200)  # no voice switch is a safeguard, so turning one off needs no reason
        log = AuditLog.objects.get(action=switches.AUDIT_ACTION)
        self.assertEqual(log.changes, {'streaming': [True, False], 'reason': 'Provider outage'})
        self.assertEqual(self.admin.patch(ADMIN_URL, {'assistant_mode': 'off'}, format='json').status_code, 200)
        self.assertNotIn('reason', AuditLog.objects.filter(action=switches.AUDIT_ACTION).first().changes)

    def test_a_reason_alone_or_too_long_is_refused(self):
        self.assertEqual(self.admin.patch(ADMIN_URL, {'reason': 'just because'}, format='json').status_code, 422)
        too_long = {'streaming': True, 'reason': 'x' * (switches.MAX_REASON_CHARS + 1)}
        self.assertEqual(self.admin.patch(ADMIN_URL, too_long, format='json').status_code, 422)

    def test_a_safeguard_switch_turned_off_needs_a_reason(self):
        _set(streaming=True)
        with patch.object(switches, 'SAFEGUARD_FIELDS', ('streaming',)):
            refused = self.admin.patch(ADMIN_URL, {'streaming': False, 'reason': '   '}, format='json')
            self.assertEqual(refused.status_code, 400)
            self.assertEqual(refused.data['message'], switches.REASON_REQUIRED_MESSAGE)
            self.assertEqual(self.admin.patch(ADMIN_URL, {'streaming': False, 'reason': 'Pilot over'}, format='json').status_code, 200)

    def test_the_admin_view_counts_pilot_seats_and_shows_server_overrides(self):
        make_user('voice-switch-pilot2@test.com', role=make_role('voice_pilot2', permission_codenames=['voice.assistant_tools']))
        with override_settings(VOICE_STREAMING_ENABLED='False'):
            data = self.admin.get(ADMIN_URL).data['data']
        self.assertEqual(data['assistant_seats'], 1)
        self.assertTrue(data['streaming_overridden_by_server'])
        self.assertFalse(data['assistant_mode_overridden_by_server'])


class AsyncSocketTests(TestCase):
    """The WebSocket consumers read the switch through sync_to_async - with the app switch off they refuse (4404)."""

    @override_settings(VOICE_STREAMING_ENABLED='')
    def test_the_socket_refuses_while_the_app_switch_is_off(self):
        from asgiref.sync import async_to_sync
        from channels.testing import WebsocketCommunicator

        from apps.voice_commands.consumers_tts import VoiceTtsConsumer

        cache.delete(switches.CACHE_KEY)
        user = SimpleNamespace(is_authenticated=True, is_active=True, pk=1)

        async def connect():
            communicator = WebsocketCommunicator(VoiceTtsConsumer.as_asgi(), '/ws/voice/tts/')
            communicator.scope['user'] = user
            connected, code = await communicator.connect()
            await communicator.disconnect()
            return connected, code

        connected, code = async_to_sync(connect)()
        self.assertFalse(connected)
        self.assertEqual(code, guard.CLOSE_DISABLED)
