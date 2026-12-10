"""
AI voice assistant (TEAM_CONTEXT plan Phase 2A-2C) - the pure parts: switches, tool catalogue, argument validation,
summaries, tool-call parsing and the planner's fail-soft contract. No database.
"""
from __future__ import annotations

import json
from datetime import date, time, timedelta
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from apps.voice_commands import assistant_config as config
from apps.voice_commands.assistant_planner import parse_tool_calls, plan
from apps.voice_commands.assistant_tool_args import (
    ToolArgumentError, proposal_summary, to_execution_slots, validate_apply_leave, validate_attendance_correction,
    validate_no_args, validate_payslip_query,
)
from apps.voice_commands.assistant_tools import KIND_HANDOFF, TOOLS, TOOLS_BY_NAME, function_schemas
from apps.voice_commands.language import set_current_language

FUTURE = (date.today() + timedelta(days=10)).isoformat()
FUTURE_2 = (date.today() + timedelta(days=11)).isoformat()
PAST = (date.today() - timedelta(days=2)).isoformat()


def _call(name: str, arguments) -> dict:
    return {'type': 'function', 'function': {'name': name, 'arguments': arguments if isinstance(arguments, str) else json.dumps(arguments)}}


class PlannerModeTests(SimpleTestCase):
    def test_off_unless_exactly_shadow_or_on(self):
        # A set server value overrides the in-app switch; unset ('' / None) means the app decides - covered with a
        # database in test_assistant_switches.
        for value, expected in [('off', 'off'), ('yes', 'off'), ('ON', 'on'), (' shadow ', 'shadow')]:
            with self.subTest(value=value), override_settings(VOICE_TOOL_PLANNER=value):
                self.assertEqual(config.planner_mode(), expected)

    @override_settings(VOICE_TOOL_PLANNER='shadow')
    def test_shadow_mode_never_turns_the_planner_on_for_anyone(self):
        class Anyone:
            is_authenticated = True
        self.assertFalse(config.is_planner_on_for(Anyone()))
        self.assertTrue(config.is_shadow_mode())

    @override_settings(VOICE_TOOL_PLANNER='on')
    def test_on_mode_still_needs_a_signed_in_user(self):
        class Anonymous:
            is_authenticated = False
        self.assertFalse(config.is_planner_on_for(Anonymous()))

    def test_transcript_hash_is_keyed_and_normalised(self):
        self.assertEqual(config.transcript_hash('Leave  Balance'), config.transcript_hash('leave balance'))
        self.assertNotIn('leave', config.transcript_hash('leave balance'))
        self.assertEqual(len(config.transcript_hash('x')), 64)


class ToolCatalogueTests(SimpleTestCase):
    def test_every_tool_maps_to_a_real_intent_once(self):
        from apps.voice_commands import executor
        intents = {value for name, value in vars(executor).items() if name.startswith('INTENT_')}
        for tool in TOOLS:
            self.assertIn(tool.intent, intents, tool.name)
        self.assertEqual(len(TOOLS_BY_NAME), len(TOOLS))

    def test_punching_is_only_ever_a_handoff(self):
        self.assertEqual(TOOLS_BY_NAME['punch_in'].kind, KIND_HANDOFF)
        self.assertEqual(TOOLS_BY_NAME['punch_out'].kind, KIND_HANDOFF)

    def test_function_schemas_are_openai_shaped(self):
        schema = function_schemas([TOOLS_BY_NAME['apply_leave']])[0]
        self.assertEqual(schema['type'], 'function')
        self.assertEqual(schema['function']['name'], 'apply_leave')
        self.assertFalse(schema['function']['parameters']['additionalProperties'])


class ApplyLeaveArgumentTests(SimpleTestCase):
    def setUp(self):
        set_current_language('en')

    def _args(self, **overrides):
        args = {'leave_type': 'casual', 'start_date': FUTURE, 'end_date': FUTURE_2, 'reason': 'Family function at home'}
        args.update(overrides)
        return args

    def test_valid_arguments(self):
        self.assertEqual(validate_apply_leave(self._args()), {
            'leave_type': 'casual', 'start_date': FUTURE, 'end_date': FUTURE_2, 'reason': 'Family function at home',
        })

    def test_spoken_leave_type_synonym(self):
        self.assertEqual(validate_apply_leave(self._args(leave_type='sick leave'))['leave_type'], 'sick')

    def test_missing_value_asks_the_same_question_as_the_spoken_flow(self):
        from apps.voice_commands.slot_extractor import question_for_slot
        with self.assertRaises(ToolArgumentError) as caught:
            validate_apply_leave(self._args(reason=''))
        self.assertEqual(caught.exception.message, question_for_slot('reason'))

    def test_short_reason_refused(self):
        with self.assertRaises(ToolArgumentError):
            validate_apply_leave(self._args(reason='tired'))

    def test_end_before_start_refused(self):
        with self.assertRaises(ToolArgumentError):
            validate_apply_leave(self._args(start_date=FUTURE_2, end_date=FUTURE))

    def test_very_long_range_refused(self):
        with self.assertRaises(ToolArgumentError):
            validate_apply_leave(self._args(end_date=(date.today() + timedelta(days=100)).isoformat()))

    def test_unknown_leave_type_refused(self):
        with self.assertRaises(ToolArgumentError):
            validate_apply_leave(self._args(leave_type='holiday in goa'))

    def test_extra_key_refused(self):
        with self.assertRaises(ToolArgumentError):
            validate_apply_leave(self._args(employee_id='someone-else'))

    def test_non_text_value_refused(self):
        with self.assertRaises(ToolArgumentError):
            validate_apply_leave(self._args(reason={'nested': 'object'}))

    def test_oversized_text_refused(self):
        with self.assertRaises(ToolArgumentError):
            validate_apply_leave(self._args(reason='x' * 501))

    def test_garbage_date_refused(self):
        with self.assertRaises(ToolArgumentError):
            validate_apply_leave(self._args(start_date='not a date at all'))


class CorrectionArgumentTests(SimpleTestCase):
    def setUp(self):
        set_current_language('en')

    def test_valid_in_correction(self):
        result = validate_attendance_correction({'date': PAST, 'punch_type': 'IN', 'correct_in_time': '09:30', 'reason': 'forgot'})
        self.assertEqual(result['date'], PAST)
        self.assertEqual(result['punch_type'], 'IN')
        self.assertEqual(result['correct_in_time'], '09:30')
        self.assertNotIn('correct_out_time', result)

    def test_both_needs_both_times(self):
        from apps.voice_commands.correction_slot_extractor import question_for_slot
        with self.assertRaises(ToolArgumentError) as caught:
            validate_attendance_correction({'date': PAST, 'punch_type': 'BOTH', 'correct_in_time': '09:30', 'reason': 'forgot'})
        self.assertEqual(caught.exception.message, question_for_slot('correct_out_time'))

    def test_future_date_refused(self):
        with self.assertRaises(ToolArgumentError):
            validate_attendance_correction({'date': FUTURE, 'punch_type': 'IN', 'correct_in_time': '09:30', 'reason': 'forgot'})

    def test_unknown_reason_refused(self):
        with self.assertRaises(ToolArgumentError):
            validate_attendance_correction({'date': PAST, 'punch_type': 'IN', 'correct_in_time': '09:30', 'reason': 'felt like it'})

    def test_bad_time_refused(self):
        with self.assertRaises(ToolArgumentError):
            validate_attendance_correction({'date': PAST, 'punch_type': 'IN', 'correct_in_time': '25:99', 'reason': 'forgot'})


class OtherArgumentTests(SimpleTestCase):
    def setUp(self):
        set_current_language('en')

    def test_payslip_query(self):
        self.assertEqual(validate_payslip_query({'description': 'Overtime is missing'}), {'description': 'Overtime is missing'})
        with self.assertRaises(ToolArgumentError):
            validate_payslip_query({'description': 'hm'})

    def test_no_argument_tools_refuse_any_argument(self):
        self.assertEqual(validate_no_args({}), {})
        with self.assertRaises(ToolArgumentError):
            validate_no_args({'leave_id': 'abc'})

    def test_execution_slots_have_the_spoken_flow_types(self):
        leave = to_execution_slots('apply_leave', {'leave_type': 'casual', 'start_date': FUTURE, 'end_date': FUTURE, 'reason': 'x' * 12})
        self.assertIsInstance(leave['start_date'], date)
        correction = to_execution_slots('request_attendance_correction', {'date': PAST, 'punch_type': 'IN', 'reason': 'forgot', 'correct_in_time': '09:30'})
        self.assertEqual(correction['correct_in_time'], time(9, 30))
        self.assertIsInstance(correction['date'], date)

    def test_summaries_come_from_validated_values_in_both_languages(self):
        stored = {'leave_type': 'casual', 'start_date': FUTURE, 'end_date': FUTURE_2, 'reason': 'Family function'}
        set_current_language('en')
        self.assertIn('Casual Leave', proposal_summary('apply_leave', stored))
        self.assertIn(FUTURE, proposal_summary('apply_leave', stored))
        set_current_language('hi')
        self.assertIn(FUTURE_2, proposal_summary('apply_leave', stored))
        set_current_language('en')


class ParseToolCallsTests(SimpleTestCase):
    offered = {name: TOOLS_BY_NAME[name] for name in ('check_leave_balance', 'apply_leave', 'check_my_payslip', 'check_leave_status', 'greeting')}

    def test_keeps_offered_tools_in_order(self):
        calls = parse_tool_calls({'tool_calls': [_call('check_leave_balance', {}), _call('apply_leave', {'leave_type': 'casual'})]}, self.offered)
        self.assertEqual([c.tool.name for c in calls], ['check_leave_balance', 'apply_leave'])
        self.assertEqual(calls[1].arguments, {'leave_type': 'casual'})

    def test_drops_tools_that_were_not_offered(self):
        calls = parse_tool_calls({'tool_calls': [_call('approve_leave', {}), _call('delete_everything', {})]}, self.offered)
        self.assertEqual(calls, [])

    def test_drops_malformed_arguments_and_duplicates(self):
        message = {'tool_calls': [
            _call('check_leave_balance', '{not json'), _call('check_my_payslip', '[1, 2]'),
            _call('greeting', {}), _call('greeting', {}), {'function': None}, 'junk',
        ]}
        self.assertEqual([c.tool.name for c in parse_tool_calls(message, self.offered)], ['greeting'])

    def test_caps_calls_per_turn(self):
        message = {'tool_calls': [_call(name, {}) for name in self.offered] + [_call('check_leave_balance', {'x': 1})]}
        self.assertEqual(len(parse_tool_calls(message, self.offered)), config.MAX_TOOL_CALLS_PER_TURN)

    def test_no_tool_calls_is_an_empty_plan(self):
        self.assertEqual(parse_tool_calls({'content': 'Sure! Your balance is 99 days.'}, self.offered), [])
        self.assertEqual(parse_tool_calls(None, self.offered), [])


class PlannerFailSoftTests(SimpleTestCase):
    @patch('apps.voice_commands.assistant_planner.sarvam_client.is_configured', return_value=False)
    @patch('apps.voice_commands.assistant_planner.sarvam_client.chat_with_tools')
    def test_no_key_no_call(self, mock_chat, _configured):
        self.assertIsNone(plan(object(), 'leave balance', 'en'))
        mock_chat.assert_not_called()

    @patch('apps.voice_commands.assistant_planner.tools_for_user', return_value=[TOOLS_BY_NAME['greeting']])
    @patch('apps.voice_commands.assistant_planner.sarvam_client.is_configured', return_value=True)
    @patch('apps.voice_commands.assistant_planner.sarvam_client.chat_with_tools', return_value=None)
    def test_outage_returns_none(self, mock_chat, _configured, _tools):
        self.assertIsNone(plan(object(), 'hello', 'en'))
        mock_chat.assert_called_once()

    @patch('apps.voice_commands.assistant_planner.tools_for_user', return_value=[TOOLS_BY_NAME['greeting']])
    @patch('apps.voice_commands.assistant_planner.sarvam_client.is_configured', return_value=True)
    @patch('apps.voice_commands.assistant_planner.sarvam_client.chat_with_tools')
    def test_prompt_carries_the_date_and_caps_the_transcript(self, mock_chat, _configured, _tools):
        mock_chat.return_value = {'tool_calls': [_call('greeting', {})]}
        result = plan(object(), 'a' * 5000, 'en', today=date(2026, 12, 3))
        messages, tools = mock_chat.call_args[0]
        self.assertIn('2026-12-03', messages[0]['content'])
        self.assertEqual(len(messages[1]['content']), config.MAX_TRANSCRIPT_CHARS)
        self.assertEqual([t['function']['name'] for t in tools], ['greeting'])
        self.assertEqual([c.tool.name for c in result.calls], ['greeting'])
