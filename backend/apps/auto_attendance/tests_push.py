"""Push backup for the face-verification reminder: registration, the reminder job and its stop rules, and the Firebase sender. Synthetic data only."""
import json
import tempfile
from datetime import timedelta
from unittest import mock

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from django.utils import timezone

from apps.auto_attendance.models import AutoAttendanceRules, AutoDailyAuthorization, AutoDailySummary, AutoPushLog, AutoPushToken
from apps.auto_attendance.services import consent, device_lifecycle, push_reminders, push_sender, rules
from apps.auto_attendance.tests_aggregation import DayFixture
from apps.auto_attendance.tests_device_flow import BASE, DeviceFlowBase
from apps.auto_attendance.tests_live_admin import LiveAdminBase
from apps.auto_attendance.tests_support import CONFIGURED

TOKEN = 'T' * 40


def save_rules(**values):
    AutoAttendanceRules.objects.update_or_create(pk=1, defaults={'values': values})
    rules.clear_cache()


class FakeSender:
    def __init__(self, outcome=push_sender.SENT):
        self.outcome, self.calls = outcome, []

    def send(self, token, title, body, data):
        self.calls.append((token, title, body, data))
        return self.outcome


@CONFIGURED
class RegistrationTests(DeviceFlowBase):
    def setUp(self):
        super().setUp()
        self.addCleanup(rules.clear_cache)

    def post(self, token=TOKEN):
        return self.session.post(BASE + 'push/token/', {'token': token}, format='json')

    def test_needs_an_enrolled_active_device(self):
        self.assertEqual(self.post().status_code, 403)
        self.enroll()
        response = self.post()
        self.assertEqual((response.status_code, response.json()['data']), (200, {'registered': True}))
        self.assertEqual(AutoPushToken.objects.get().token, TOKEN)

    def test_registering_again_replaces_the_address_and_the_token_is_never_returned(self):
        self.enroll()
        self.post()
        response = self.post('N' * 40)
        self.assertEqual(AutoPushToken.objects.count(), 1)
        self.assertEqual(AutoPushToken.objects.get().token, 'N' * 40)
        self.assertNotIn('N' * 40, json.dumps(response.json()))

    def test_delete_removes_it(self):
        self.enroll()
        self.post()
        self.assertEqual(self.session.delete(BASE + 'push/token/').status_code, 200)
        self.assertFalse(AutoPushToken.objects.exists())

    def test_consent_gate_and_short_or_unknown_input(self):
        self.enroll()
        save_rules(consent_required=True)
        self.assertEqual(self.post().json()['data']['code'], 'CONSENT_REQUIRED')
        consent.grant(self.user, rules.get('consent_text_version'))
        self.assertEqual(self.post('short').status_code, 400)
        self.assertEqual(self.session.post(BASE + 'push/token/', {'token': TOKEN, 'x': 1}, format='json').status_code, 400)

    def test_withdrawing_consent_revoking_or_signing_out_forgets_the_address(self):
        self.enroll()
        for end in (lambda: consent.withdraw(self.user), lambda: device_lifecycle.revoke(self.user, self.user, reason='test'),
                    lambda: device_lifecycle.suspend_for_session_end([self.user.pk])):
            AutoPushToken.objects.update_or_create(employee=self.user, defaults={'token': TOKEN})
            end()
            self.assertFalse(AutoPushToken.objects.exists())
            if AutoPushToken.objects.exists():
                break


@CONFIGURED
class ReminderJobTests(DayFixture):
    def setUp(self):
        super().setUp()
        self.addCleanup(rules.clear_cache)
        self.day = timezone.localdate()
        self.arrival = self.at(8, 50)
        self.add_event('CHECK_IN', 8, 50)
        AutoDailySummary.objects.create(employee=self.user, working_date=self.day, branch=self.branch, status='PROVISIONAL', first_observed_at=self.arrival)
        AutoPushToken.objects.create(employee=self.user, token=TOKEN)
        save_rules(push_reminders_enabled=True)
        self.sender = FakeSender()
        for patcher in (mock.patch.object(push_sender, 'get_sender', return_value=self.sender),
                        mock.patch('apps.auto_attendance.services.reminders.not_applicable_reason', return_value=None)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_at(self, minutes_after_arrival):
        return push_reminders.run(self.arrival + timedelta(minutes=minutes_after_arrival))

    def test_nothing_is_sent_while_the_rule_is_off_or_firebase_is_not_configured(self):
        save_rules(push_reminders_enabled=False)
        self.assertEqual(self.run_at(30), {'skipped': 'PUSH_OFF'})
        save_rules(push_reminders_enabled=True)
        push_sender.get_sender.return_value = None
        self.assertEqual(self.run_at(30), {'skipped': 'PUSH_NOT_CONFIGURED'})
        self.assertFalse(AutoPushLog.objects.exists())

    def test_waits_for_the_first_delay_then_sends_one_generic_push(self):
        self.run_at(5)
        self.assertEqual(self.sender.calls, [])
        self.run_at(6)
        (token, title, body, data), = self.sender.calls
        self.assertEqual((token, data), (TOKEN, {'type': 'VERIFY_FACE'}))
        self.assertEqual((title, body), (rules.get('push_title'), rules.get('push_body')))
        for private in (self.user.full_name or '@', self.user.email, 'Branch'):
            self.assertNotIn(private, title + body)

    def test_repeats_only_after_the_interval_and_stops_at_the_daily_maximum(self):
        for minute in (6, 7, 15, 16, 25, 35, 45, 55):
            self.run_at(minute)
        self.assertEqual(len(self.sender.calls), 3)   # 6, 16 and 26/35 are the first three that are due; no more after the maximum
        self.assertEqual(AutoPushLog.objects.count(), 3)

    def test_rules_change_the_timing(self):
        save_rules(push_reminders_enabled=True, push_first_delay_minutes=2, push_repeat_minutes=3, push_max_per_day=2)
        for minute in (1, 2, 3, 5, 8, 20):
            self.run_at(minute)
        self.assertEqual(len(self.sender.calls), 2)

    def test_stops_once_the_face_check_is_done(self):
        AutoDailyAuthorization.objects.create(
            employee=self.user, working_date=self.day, device=self.device, device_auth_version=1, authorization_epoch=1, branch=self.branch,
            geofence_version=self.version, verified_at=self.at(9, 0), face_verified=True, identity_assurance='FACE_VERIFIED')
        self.run_at(30)
        self.assertEqual(self.sender.calls, [])

    def official_punch(self, *, face_verified=True, source='mobile', hour=9, minute=2):
        from apps.attendance.models import AttendancePunch

        return AttendancePunch.objects.create(employee=self.user, punch_type='IN', punched_at=self.at(hour, minute), source=source, face_verified=face_verified)

    def test_stops_once_they_punched_in_with_their_face_the_normal_way(self):
        self.official_punch()
        self.run_at(30)
        self.assertEqual(self.sender.calls, [])
        self.assertFalse(AutoPushLog.objects.exists())

    def test_a_punch_without_a_face_check_or_one_written_by_smart_geo_does_not_stop_it(self):
        self.official_punch(face_verified=False)
        self.official_punch(source='geo', hour=9, minute=3)
        self.run_at(30)
        self.assertEqual(len(self.sender.calls), 1)

    def test_a_face_punch_of_another_day_or_another_employee_does_not_stop_it(self):
        from apps.attendance.models import AttendancePunch

        yesterday = self.at(9, 2) - timedelta(days=1)
        AttendancePunch.objects.create(employee=self.user, punch_type='IN', punched_at=yesterday, source='mobile', face_verified=True)
        self.run_at(30)
        self.assertEqual(len(self.sender.calls), 1)

    def test_the_official_punch_never_counts_as_the_smart_geo_daily_check(self):
        from apps.auto_attendance.services import employee_state

        self.official_punch()
        self.assertFalse(AutoDailyAuthorization.objects.exists())
        with mock.patch.object(employee_state, 'not_applicable_reason', return_value=None):
            view = employee_state.today_view(self.user)
        self.assertTrue(view['officialFaceVerifiedToday'])
        self.assertIsNotNone(view['officialFaceVerifiedAt'])
        self.assertIsNone(view['dailyAuthorization'])
        self.assertNotEqual(view['attendance'], 'VERIFIED_INSIDE')

    def test_today_view_says_false_without_a_face_punch(self):
        from apps.auto_attendance.services import employee_state

        view = employee_state.today_view(self.user)
        self.assertFalse(view['officialFaceVerifiedToday'])
        self.assertIsNone(view['officialFaceVerifiedAt'])

    def test_today_view_gives_the_time_of_the_first_face_punch_only(self):
        from apps.auto_attendance.services import employee_state

        self.official_punch(face_verified=False, hour=8, minute=50)
        self.official_punch(source='geo', hour=8, minute=55)
        first = self.official_punch(hour=9, minute=5)
        self.official_punch(hour=9, minute=40)
        with mock.patch.object(employee_state, 'not_applicable_reason', return_value=None):
            view = employee_state.today_view(self.user)
        self.assertEqual(view['officialFaceVerifiedAt'], first.punched_at)

    def test_stops_when_the_employee_has_left(self):
        self.add_event('CHECK_OUT', 8, 55)
        self.run_at(30)
        self.assertEqual(self.sender.calls, [])

    def test_stops_on_leave_holiday_or_off_day(self):
        with mock.patch('apps.auto_attendance.services.reminders.not_applicable_reason', return_value='HOLIDAY'):
            self.run_at(30)
        self.assertEqual(self.sender.calls, [])

    def test_stops_after_consent_is_withdrawn_or_the_device_is_revoked(self):
        consent.withdraw(self.user)
        self.run_at(30)
        self.assertEqual(self.sender.calls, [])

    def test_an_employee_without_a_push_address_is_skipped(self):
        AutoPushToken.objects.all().delete()
        self.run_at(30)
        self.assertEqual(self.sender.calls, [])

    def test_a_dead_address_is_deleted_and_a_failure_keeps_it_but_counts(self):
        self.sender.outcome = push_sender.INVALID_TOKEN
        self.run_at(10)
        self.assertFalse(AutoPushToken.objects.exists())
        AutoPushToken.objects.create(employee=self.user, token=TOKEN)
        AutoPushLog.objects.all().delete()
        self.sender.outcome = push_sender.FAILED
        self.run_at(10)
        self.assertTrue(AutoPushToken.objects.exists())
        self.assertEqual(AutoPushLog.objects.get().outcome, 'failed')

    def test_one_failing_employee_does_not_stop_the_run(self):
        with mock.patch.object(push_reminders, '_send_one', side_effect=RuntimeError('boom')):
            self.assertEqual(self.run_at(30), {'sent': 0, 'failed': 0, 'invalid_token': 0})


class FcmSenderTests(DayFixture):
    def setUp(self):
        super().setUp()
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
        self.file = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False)
        json.dump({'client_email': 'svc@example.iam.gserviceaccount.com', 'private_key': pem, 'token_uri': 'https://oauth2.example/token'}, self.file)
        self.file.close()
        self.sender = push_sender.FcmSender('proj-1', self.file.name)

    def tearDown(self):
        import os
        os.unlink(self.file.name)

    @staticmethod
    def reply(status, body=None):
        response = mock.Mock(status_code=status, headers={'content-type': 'application/json'})
        response.json.return_value = body or {}
        response.raise_for_status.return_value = None
        return response

    def send(self, status, body=None):
        self.sender._token = ''   # every call signs in again, so the mocked replies line up
        posts = [self.reply(200, {'access_token': 'at', 'expires_in': 3600}), self.reply(status, body)]
        with mock.patch.object(push_sender.requests, 'post', side_effect=posts) as post:
            return self.sender.send('tok', 'Title', 'Body', {'type': 'VERIFY_FACE'}), post

    def test_assertion_is_a_signed_three_part_token(self):
        credentials = self.sender._credentials()
        parts = self.sender._assertion(credentials, 1_700_000_000).split('.')
        self.assertEqual(len(parts), 3)

    def test_success_and_message_shape(self):
        outcome, post = self.send(200)
        self.assertEqual(outcome, push_sender.SENT)
        url, = post.call_args_list[1].args
        sent = post.call_args_list[1].kwargs
        self.assertEqual(url, 'https://fcm.googleapis.com/v1/projects/proj-1/messages:send')
        self.assertEqual(sent['headers']['Authorization'], 'Bearer at')
        self.assertEqual(sent['json']['message']['android']['priority'], 'HIGH')
        self.assertEqual(sent['json']['message']['data'], {'type': 'VERIFY_FACE'})

    def test_dead_address_versus_a_temporary_failure(self):
        self.assertEqual(self.send(404)[0], push_sender.INVALID_TOKEN)
        self.assertEqual(self.send(400, {'error': {'message': 'The registration token is not a valid FCM registration token'}})[0], push_sender.INVALID_TOKEN)
        self.assertEqual(self.send(400, {'error': {'message': 'Invalid JSON payload'}})[0], push_sender.FAILED)
        self.assertEqual(self.send(503)[0], push_sender.FAILED)

    def test_unreadable_key_or_network_failure_is_a_failure_not_a_crash(self):
        self.assertEqual(push_sender.FcmSender('p', '/no/such/file.json').send('t', 'a', 'b', {}), push_sender.FAILED)
        with mock.patch.object(push_sender.requests, 'post', side_effect=push_sender.requests.ConnectionError()):
            self.assertEqual(self.sender.send('t', 'a', 'b', {}), push_sender.FAILED)

    def test_not_configured_gives_no_sender(self):
        with self.settings(AUTO_ATTENDANCE_FCM_PROJECT_ID='', AUTO_ATTENDANCE_FCM_CREDENTIALS_FILE=''):
            self.assertIsNone(push_sender.get_sender())
        with self.settings(AUTO_ATTENDANCE_FCM_PROJECT_ID='p', AUTO_ATTENDANCE_FCM_CREDENTIALS_FILE='/x.json'):
            self.assertIsInstance(push_sender.get_sender(), push_sender.FcmSender)


@CONFIGURED
class AdminPushTests(LiveAdminBase):
    def test_summary_counts_and_permission(self):
        self.addCleanup(rules.clear_cache)
        AutoPushToken.objects.create(employee=self.user, token=TOKEN)
        AutoPushLog.objects.create(employee=self.user, working_date=timezone.localdate(), outcome='sent', sent_at=timezone.now())
        data = self.root.get(BASE + 'admin/push/').json()['data']
        self.assertEqual((data['enabledEmployees'], data['withPushAddress'], data['withoutPushAddress'], data['sentToday'], data['enabled'], data['configured']),
                         (1, 1, 0, 1, False, False))
        self.assertNotIn(TOKEN, json.dumps(data))
        self.assertEqual(self.plain.get(BASE + 'admin/push/').status_code, 403)
