"""
AI voice assistant end to end (TEAM_CONTEXT plan Phase 2A-2C): the real handle_transcript / execute_intent / views,
with only Sarvam's tool-calling response mocked. Proves: nothing changes while the switch is off or the seat lacks
voice.assistant_tools; reads answer from the executors; changes are proposed and run only after a confirmation that
is single-use and bound to the user; hand-offs start the existing flow; shadow mode never changes the answer.
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from io import StringIO
from unittest.mock import patch

from asgiref.sync import async_to_sync
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog
from apps.hrms.models import LeaveRequest
from apps.voice_commands.conversation import handle_transcript
from apps.voice_commands.executor import INTENT_CHECK_LEAVE_BALANCE, execute_intent
from apps.voice_commands.models import VoiceAssistantEvent
from apps.voice_commands.views import VoiceParseView
from apps.voice_commands.views_assistant import VoiceAssistantDecisionView

factory = APIRequestFactory()
NO_MATCH_TEXT = 'zorblax quindle my thingamajig please'
CHAT = 'apps.voice_commands.assistant_planner.sarvam_client.chat_with_tools'
CONFIGURED = 'apps.voice_commands.sarvam_client.is_configured'


def _calls(*pairs) -> dict:
    return {'tool_calls': [{'type': 'function', 'function': {'name': name, 'arguments': json.dumps(args)}} for name, args in pairs]}


def _request(user, data=None):
    request = factory.post('/api/voice/parse/', data or {}, format='json')
    request.user = user
    return request


def _say(user, transcript: str) -> dict:
    return handle_transcript(_request(user), transcript, lang='en')


def _decide(user, proposal_id: str, decision: str = 'confirm'):
    request = factory.post('/api/voice/assistant/decision/', {'proposal_id': proposal_id, 'decision': decision}, format='json')
    force_authenticate(request, user=user)
    return VoiceAssistantDecisionView.as_view()(request)


class AssistantTestBase(TestCase):
    def setUp(self):
        cache.clear()
        self.user = make_user('assist-on@test.com', role=make_role('assistant_user', permission_codenames=['voice.assistant_tools']),
                              employee_id='EMP-AST-1')
        self.plain = make_user('assist-plain@test.com', employee_id='EMP-AST-2')
        patcher = patch(CONFIGURED, return_value=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        no_fallback = patch('apps.voice_commands.llm_fallback.sarvam_client.chat_completion', return_value=None)
        no_fallback.start()
        self.addCleanup(no_fallback.stop)

    def pending_leave(self, user):
        start = date.today() + timedelta(days=5)
        return LeaveRequest.objects.create(employee=user, leave_type='casual', start_date=start, end_date=start,
                                           total_days=1, reason='Family function at home')


class SwitchedOffTests(AssistantTestBase):
    @patch(CHAT)
    def test_off_mode_never_calls_the_planner(self, mock_chat):
        payload = _say(self.user, NO_MATCH_TEXT)
        mock_chat.assert_not_called()
        self.assertNotIn('assistant', payload)
        self.assertFalse(payload['success'])

    @override_settings(VOICE_TOOL_PLANNER='on')
    @patch(CHAT)
    def test_on_mode_without_the_seat_permission_changes_nothing(self, mock_chat):
        payload = _say(self.plain, NO_MATCH_TEXT)
        mock_chat.assert_not_called()
        self.assertNotIn('assistant', payload)

    @patch(CHAT)
    def test_decision_endpoint_is_404_when_off(self, _mock_chat):
        self.assertEqual(_decide(self.user, 'whatever').status_code, 404)


@override_settings(VOICE_TOOL_PLANNER='on')
class ReadAndRoutingTests(AssistantTestBase):
    @patch(CHAT, return_value=_calls(('check_leave_balance', {})))
    def test_read_answer_is_the_executors_own_message(self, mock_chat):
        payload = _say(self.user, NO_MATCH_TEXT)
        expected = execute_intent(INTENT_CHECK_LEAVE_BALANCE, _request(self.user)).message
        self.assertTrue(payload['assistant'])
        self.assertEqual(payload['intent'], INTENT_CHECK_LEAVE_BALANCE)
        self.assertEqual(payload['message'], expected)
        self.assertIsNone(payload['proposal'])
        self.assertTrue(VoiceAssistantEvent.objects.filter(event='answered', tool='check_leave_balance').exists())

    @patch(CHAT)
    def test_a_confident_single_rule_match_never_reaches_the_planner(self, mock_chat):
        payload = _say(self.user, 'check my leave balance')
        mock_chat.assert_not_called()
        self.assertEqual(payload['intent'], INTENT_CHECK_LEAVE_BALANCE)
        self.assertNotIn('assistant', payload)

    @patch(CHAT, return_value=_calls(('check_leave_balance', {}), ('check_leave_status', {})))
    def test_several_requests_in_one_sentence_go_to_the_planner(self, mock_chat):
        payload = _say(self.user, 'check my leave balance and then my leave status')
        mock_chat.assert_called_once()
        self.assertEqual(payload['intent'], 'assistant')
        request = _request(self.user)
        for intent in (INTENT_CHECK_LEAVE_BALANCE, 'check_leave_status'):
            self.assertIn(execute_intent(intent, request).message, payload['message'])

    @patch(CHAT, return_value=_calls(('check_team_attendance', {})))
    def test_a_tool_the_seat_may_not_use_is_never_offered_or_run(self, mock_chat):
        payload = _say(self.user, NO_MATCH_TEXT)
        offered = [tool['function']['name'] for tool in mock_chat.call_args[0][1]]
        self.assertNotIn('check_team_attendance', offered)
        self.assertNotIn('assistant', payload)  # nothing usable -> the existing no-match answer

    @patch(CHAT, return_value=None)
    def test_planner_outage_falls_back_to_the_existing_flow(self, _mock_chat):
        payload = _say(self.user, NO_MATCH_TEXT)
        self.assertNotIn('assistant', payload)
        self.assertFalse(payload['success'])

    @patch('apps.voice_commands.assistant_router.llm_fallback_allowed', return_value=False)
    @patch(CHAT)
    def test_rate_limit_skips_the_planner(self, mock_chat, _allowed):
        _say(self.user, NO_MATCH_TEXT)
        mock_chat.assert_not_called()

    @patch('apps.voice_commands.conversation._dispatch_matched_intent', return_value={'intent': 'clock_in', 'message': 'Look at the camera.'})
    @patch(CHAT, return_value=_calls(('punch_in', {})))
    def test_punch_in_is_handed_to_the_existing_face_flow(self, _mock_chat, mock_dispatch):
        payload = _say(self.user, NO_MATCH_TEXT)
        self.assertEqual(payload['intent'], 'clock_in')
        self.assertEqual(mock_dispatch.call_args[0][1], 'clock_in')
        self.assertTrue(VoiceAssistantEvent.objects.filter(event='handoff', tool='punch_in').exists())


@override_settings(VOICE_TOOL_PLANNER='on')
class ProposalTests(AssistantTestBase):
    def propose_cancel(self):
        with patch(CHAT, return_value=_calls(('cancel_leave', {}))):
            return _say(self.user, NO_MATCH_TEXT)

    def test_a_change_is_only_proposed_until_confirmed(self):
        leave = self.pending_leave(self.user)
        payload = self.propose_cancel()
        self.assertTrue(payload['awaiting_input'])
        self.assertEqual(payload['proposal']['tool'], 'cancel_leave')
        leave.refresh_from_db()
        self.assertEqual(leave.status, 'pending')

        confirmed = _say(self.user, 'yes')
        leave.refresh_from_db()
        self.assertEqual(leave.status, 'cancelled')
        self.assertTrue(confirmed['success'])
        events = set(VoiceAssistantEvent.objects.values_list('event', flat=True))
        self.assertTrue({'proposed', 'confirmed', 'executed'} <= events)
        self.assertEqual(AuditLog.objects.filter(action='voice_assistant').count(), 3)

    def test_no_cancels_and_changes_nothing(self):
        leave = self.pending_leave(self.user)
        self.propose_cancel()
        answer = _say(self.user, 'no')
        leave.refresh_from_db()
        self.assertEqual(leave.status, 'pending')
        self.assertIn('cancelled', answer['message'].lower())

    def test_a_new_command_drops_the_unconfirmed_proposal(self):
        leave = self.pending_leave(self.user)
        proposal_id = self.propose_cancel()['proposal']['id']
        _say(self.user, 'check my leave balance')
        self.assertEqual(_decide(self.user, proposal_id).data['data']['success'], False)
        leave.refresh_from_db()
        self.assertEqual(leave.status, 'pending')

    def test_confirm_button_is_single_use(self):
        leave = self.pending_leave(self.user)
        proposal_id = self.propose_cancel()['proposal']['id']
        first = _decide(self.user, proposal_id)
        second = _decide(self.user, proposal_id)
        self.assertTrue(first.data['data']['success'])
        self.assertFalse(second.data['data']['success'])
        leave.refresh_from_db()
        self.assertEqual(leave.status, 'cancelled')
        self.assertEqual(VoiceAssistantEvent.objects.filter(event='executed').count(), 1)

    def test_nobody_else_can_confirm_it(self):
        other = make_user('assist-other@test.com', role=make_role('assistant_other', permission_codenames=['voice.assistant_tools']),
                          employee_id='EMP-AST-3')
        leave = self.pending_leave(self.user)
        proposal_id = self.propose_cancel()['proposal']['id']
        self.assertFalse(_decide(other, proposal_id).data['data']['success'])
        leave.refresh_from_db()
        self.assertEqual(leave.status, 'pending')
        self.assertTrue(_decide(self.user, proposal_id).data['data']['success'])

    def test_bad_decision_payload_is_refused(self):
        self.assertEqual(_decide(self.user, 'x', decision='maybe').status_code, 400)

    @patch(CHAT, return_value=_calls(('apply_leave', {'leave_type': 'casual', 'start_date': '2099-01-01'})))
    def test_missing_arguments_ask_instead_of_proposing(self, _mock_chat):
        payload = _say(self.user, NO_MATCH_TEXT)
        self.assertIsNone(payload['proposal'])
        self.assertFalse(payload['awaiting_input'])
        self.assertFalse(VoiceAssistantEvent.objects.filter(event='proposed').exists())

    @patch(CHAT, return_value=_calls(('cancel_leave', {}), ('acknowledge_payslip', {})))
    def test_only_one_change_per_turn(self, _mock_chat):
        payload = _say(self.user, NO_MATCH_TEXT)
        self.assertEqual(payload['proposal']['tool'], 'cancel_leave')
        self.assertIn('one change at a time', payload['message'])


@override_settings(VOICE_TOOL_PLANNER='shadow')
class ShadowModeTests(AssistantTestBase):
    """The comparison itself (Celery runs eagerly in tests). The view wiring is covered by ShadowViewWiringTests."""

    def answer_and_compare(self, transcript: str, had_pending: bool = False) -> dict:
        """Runs the queued task body in-process: Celery's Django fix-up closes the DB connection at task start even
        in eager mode, which would break the test transaction (a real worker is outside any test transaction)."""
        from apps.voice_commands import assistant_shadow
        payload = _say(self.user, transcript)
        task = assistant_shadow.compare_with_planner
        with patch.object(task, 'apply_async', side_effect=lambda args, retry: task.run(*args)) as queued:
            assistant_shadow.schedule(_request(self.user), transcript, 'en', payload, had_pending)
        if queued.called:
            self.assertEqual(queued.call_args.kwargs, {'args': [str(self.user.pk), transcript, 'en', payload['intent']], 'retry': False})
        return payload

    def test_broker_failure_never_reaches_the_person(self):
        from apps.voice_commands import assistant_shadow
        with patch.object(assistant_shadow.compare_with_planner, 'apply_async', side_effect=ConnectionError('broker down')):
            assistant_shadow.schedule(_request(self.user), 'check my leave balance', 'en', {'intent': 'check_leave_balance'}, False)

    @patch(CHAT, return_value=_calls(('check_leave_balance', {})))
    def test_answer_is_unchanged_and_the_comparison_is_logged(self, _mock_chat):
        payload = self.answer_and_compare('check my leave balance')
        self.assertEqual(payload['intent'], INTENT_CHECK_LEAVE_BALANCE)
        self.assertNotIn('assistant', payload)
        event = VoiceAssistantEvent.objects.get(event='shadow')
        self.assertEqual(event.rule_intent, INTENT_CHECK_LEAVE_BALANCE)
        self.assertEqual(event.planner_tools, ['check_leave_balance'])
        self.assertTrue(event.agreed)
        self.assertEqual(len(event.transcript_hash), 64)

    @patch(CHAT, return_value=_calls(('check_my_payslip', {})))
    def test_disagreement_is_recorded(self, _mock_chat):
        self.answer_and_compare('check my leave balance')
        self.assertFalse(VoiceAssistantEvent.objects.get(event='shadow').agreed)

    @patch(CHAT, return_value=_calls(('check_leave_balance', {})))
    def test_answers_to_a_pending_question_are_not_compared(self, mock_chat):
        self.answer_and_compare('check my leave balance', had_pending=True)
        mock_chat.assert_not_called()

    @override_settings(VOICE_SHADOW_MAX_PER_DAY=0)
    @patch(CHAT, return_value=_calls(('check_leave_balance', {})))
    def test_daily_cost_cap(self, mock_chat):
        self.answer_and_compare('check my leave balance')
        mock_chat.assert_not_called()
        self.assertFalse(VoiceAssistantEvent.objects.exists())

    @patch(CHAT, return_value=None)
    def test_planner_outage_records_nothing(self, _mock_chat):
        self.answer_and_compare('check my leave balance')
        self.assertFalse(VoiceAssistantEvent.objects.exists())

    @override_settings(VOICE_TOOL_PLANNER='off')
    @patch(CHAT)
    def test_off_mode_never_compares(self, mock_chat):
        self.answer_and_compare('check my leave balance')
        mock_chat.assert_not_called()


class ShadowViewWiringTests(TestCase):
    """VoiceParseView hands each answer to assistant_shadow.schedule, and reads the pending state only in shadow mode."""

    def parse(self):
        from unittest.mock import MagicMock
        request = factory.post('/api/voice/parse/', {'transcript': 'check my leave balance'}, format='json')
        user = MagicMock()
        user.is_authenticated = True
        force_authenticate(request, user=user)
        return async_to_sync(VoiceParseView.as_view())(request)

    @patch('apps.voice_commands.views.assistant_shadow.schedule')
    @patch('apps.voice_commands.views.get_pending')
    @patch('apps.voice_commands.views.handle_transcript', return_value={'intent': 'check_leave_balance', 'message': 'ok'})
    def test_off_mode_never_reads_pending_state(self, _handle, mock_pending, mock_schedule):
        self.assertEqual(self.parse().status_code, 200)
        mock_pending.assert_not_called()
        self.assertFalse(mock_schedule.call_args[0][4])

    @override_settings(VOICE_TOOL_PLANNER='shadow')
    @patch('apps.voice_commands.views.assistant_shadow.schedule')
    @patch('apps.voice_commands.views.get_pending', return_value={'intent': 'apply_leave', 'slots': {}})
    @patch('apps.voice_commands.views.handle_transcript', return_value={'intent': 'apply_leave', 'message': 'ok'})
    def test_shadow_mode_passes_the_pending_flag(self, _handle, _pending, mock_schedule):
        self.parse()
        self.assertTrue(mock_schedule.call_args[0][4])


class EvalCommandTests(AssistantTestBase):
    @patch(CHAT)
    def test_scores_planner_against_the_rule_matcher(self, mock_chat):
        mock_chat.side_effect = lambda messages, tools: _calls(('check_leave_balance', {})) if 'balance' in messages[1]['content'] else {'tool_calls': []}
        path = self.tmp_golden()
        out = StringIO()
        call_command('voice_assistant_eval', '--employee', 'EMP-AST-1', '--file', path, stdout=out)
        self.assertIn('Planner beats the rule matcher', out.getvalue())
        self.assertNotIn('assist-on@test.com', out.getvalue())

    def tmp_golden(self) -> str:
        import tempfile
        handle = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8')
        json.dump({'cases': [
            {'text': 'check my leave balance', 'lang': 'en', 'expect': ['check_leave_balance']},
            {'text': 'tell me a joke', 'lang': 'en', 'expect': []},
        ]}, handle)
        handle.close()
        self.addCleanup(lambda: __import__('os').unlink(handle.name))
        return handle.name
