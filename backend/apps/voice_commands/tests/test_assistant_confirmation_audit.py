"""
AI voice assistant: a spoken confirmation must be a short yes-only/no-only answer and never a low-confidence one
(audit finding L3); the audit trail carries the evidence of each step and the confirmation row is written before a
change runs, failing closed (F3); old metrics rows are deleted after the retention period (F7).
"""
from __future__ import annotations

from datetime import timedelta
from unittest.mock import patch

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from apps.accounts.factories import make_user
from apps.accounts.models import AuditLog
from apps.voice_commands.approval_extractor import mentions_yes_or_no, parse_short_yes_no
from apps.voice_commands.assistant_events import created_record_id
from apps.voice_commands.assistant_retention import purge_old_events, purge_old_voice_assistant_events
from apps.voice_commands.conversation import handle_transcript
from apps.voice_commands.executor_result import ExecutionResult
from apps.voice_commands.models import VoiceAssistantEvent
from apps.voice_commands.tests.test_assistant_flow import CHAT, NO_MATCH_TEXT, AssistantTestBase, _calls, _decide, _request, _say


class ShortAnswerParsingTests(SimpleTestCase):
    def test_short_yes_or_no_answers(self):
        for answer in ('yes', 'Yes.', 'haan ji', 'theek hai', 'go ahead please', 'हाँ', 'हाँ जी', 'ठीक है'):
            with self.subTest(answer):
                self.assertTrue(parse_short_yes_no(answer))
        for answer in ('no', 'no thanks', 'nahi', 'नहीं।', 'do not'):
            with self.subTest(answer):
                self.assertFalse(parse_short_yes_no(answer))

    def test_anything_more_than_a_plain_answer_is_not_one(self):
        for answer in ('yes, but make it sick leave', 'right now', 'not sure', 'yes no', 'yes yes yes yes', 'okay', ''):
            with self.subTest(answer):
                self.assertIsNone(parse_short_yes_no(answer))
        self.assertTrue(mentions_yes_or_no('yes, but make it sick leave'))
        self.assertFalse(mentions_yes_or_no('check my leave balance'))

    def test_record_id_is_taken_only_from_a_plain_id(self):
        self.assertEqual(created_record_id({'id': 'abc'}), 'abc')
        self.assertEqual(created_record_id({'id': 7}), '7')
        self.assertEqual(created_record_id({'id': True}), '')
        self.assertEqual(created_record_id(None), '')


@override_settings(VOICE_TOOL_PLANNER='on')
class SpokenConfirmationTests(AssistantTestBase):
    def setUp(self):
        super().setUp()
        self.user.branch = 'Pune'
        self.user.save(update_fields=['branch'])
        self.leave = self.pending_leave(self.user)

    def propose(self) -> dict:
        with patch(CHAT, return_value=_calls(('cancel_leave', {}))):
            return _say(self.user, NO_MATCH_TEXT)

    def assert_still_pending(self):
        self.leave.refresh_from_db()
        self.assertEqual(self.leave.status, 'pending')

    def test_yes_inside_a_longer_sentence_re_asks_and_keeps_the_proposal(self):
        proposal_id = self.propose()['proposal']['id']
        answer = _say(self.user, 'yes, but make it sick leave')
        self.assertTrue(answer['awaiting_input'])
        self.assertEqual(answer['proposal']['id'], proposal_id)
        self.assertIn('clear "yes" or "no"', answer['message'])
        self.assert_still_pending()
        self.assertTrue(_decide(self.user, proposal_id).data['data']['success'])

    def test_a_low_confidence_yes_never_confirms(self):
        self.propose()
        for kwargs in ({'stt_language_probability': 0.2}, {'stt_used_language_hint': True}):
            with self.subTest(kwargs):
                answer = handle_transcript(_request(self.user), 'haan', lang='en', **kwargs)
                self.assertTrue(answer['awaiting_input'])
                self.assert_still_pending()
        self.assertFalse(VoiceAssistantEvent.objects.filter(event='confirmed').exists())

    def test_a_low_confidence_no_still_cancels(self):
        self.propose()
        answer = handle_transcript(_request(self.user), 'no', lang='en', stt_language_probability=0.2)
        self.assertIn('cancelled', answer['message'].lower())
        self.assert_still_pending()

    def test_a_confident_short_yes_confirms_with_full_evidence(self):
        proposal = self.propose()['proposal']
        _say(self.user, 'yes')
        self.leave.refresh_from_db()
        self.assertEqual(self.leave.status, 'cancelled')
        rows = {row.changes['event']: row for row in AuditLog.objects.filter(action='voice_assistant')}
        self.assertEqual(set(rows), {'proposed', 'confirmed', 'executed'})
        confirmed = rows['confirmed'].changes
        self.assertEqual(confirmed['proposal_id'], proposal['id'])
        self.assertEqual(confirmed['summary'], proposal['summary'])
        self.assertEqual(confirmed['arguments'], {})
        self.assertEqual(confirmed['confirmation_method'], 'voice')
        self.assertEqual(rows['executed'].changes['proposal_id'], proposal['id'])
        self.assertTrue(all(row.branch == 'Pune' for row in rows.values()))
        self.assertTrue(all(NO_MATCH_TEXT not in str(row.changes) for row in rows.values()))

    def test_the_button_is_recorded_as_the_method(self):
        _decide(self.user, self.propose()['proposal']['id'])
        confirmed = AuditLog.objects.get(action='voice_assistant', changes__event='confirmed')
        self.assertEqual(confirmed.changes['confirmation_method'], 'button')

    def test_a_new_command_records_the_dropped_proposal_and_why(self):
        proposal_id = self.propose()['proposal']['id']
        _say(self.user, 'check my leave balance')
        cancelled = AuditLog.objects.get(action='voice_assistant', changes__event='cancelled')
        self.assertEqual(cancelled.changes['proposal_id'], proposal_id)
        self.assertEqual(cancelled.changes['reason'], 'replaced_by_new_command')

    def test_a_failed_confirmation_audit_write_runs_nothing(self):
        proposal_id = self.propose()['proposal']['id']
        with patch('apps.voice_commands.audit.write_strict', side_effect=RuntimeError('db down')):
            answer = _decide(self.user, proposal_id).data['data']
        self.assertFalse(answer['success'])
        self.assertIn('nothing was changed', answer['message'])
        self.assert_still_pending()
        self.assertFalse(VoiceAssistantEvent.objects.filter(event__in=['confirmed', 'executed']).exists())

    def test_the_created_record_id_is_audited(self):
        proposal_id = self.propose()['proposal']['id']
        with patch('apps.voice_commands.assistant_router.execute_intent', return_value=ExecutionResult(True, 'Done.', data={'id': 'rec-1'})):
            _decide(self.user, proposal_id)
        executed = AuditLog.objects.get(action='voice_assistant', changes__event='executed')
        self.assertEqual(executed.changes['record_id'], 'rec-1')


class RetentionTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = make_user('assist-retention@test.com', employee_id='EMP-AST-R')

    def event(self, days_old: int) -> VoiceAssistantEvent:
        row = VoiceAssistantEvent.objects.create(user=self.user, event='answered')
        VoiceAssistantEvent.objects.filter(pk=row.pk).update(created_at=timezone.now() - timedelta(days=days_old))
        return row

    def test_rows_past_the_retention_period_are_deleted_in_batches(self):
        old = [self.event(91) for _ in range(5)]
        recent = self.event(89)
        self.assertEqual(purge_old_events(batch_size=2), 5)
        self.assertFalse(VoiceAssistantEvent.objects.filter(pk__in=[row.pk for row in old]).exists())
        self.assertTrue(VoiceAssistantEvent.objects.filter(pk=recent.pk).exists())

    @override_settings(VOICE_ASSISTANT_EVENT_RETENTION_DAYS=10)
    def test_the_period_comes_from_settings_and_the_task_runs_it(self):
        self.event(11)
        kept = self.event(5)
        self.assertEqual(purge_old_voice_assistant_events.run(), 1)
        self.assertEqual(list(VoiceAssistantEvent.objects.values_list('pk', flat=True)), [kept.pk])

    def test_the_task_is_on_the_daily_beat_schedule(self):
        from django.conf import settings
        entry = settings.CELERY_BEAT_SCHEDULE['purge-old-voice-assistant-events']
        self.assertEqual(entry['task'], purge_old_voice_assistant_events.name)
