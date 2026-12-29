"""Smart Geo attendance notices (arrival, departure, automatic check-in / check-out). Synthetic people only; no real push is sent."""
import time
from datetime import timedelta
from unittest import mock

from django.db import transaction
from django.utils import timezone

from apps.auto_attendance.models import AutoAttendanceEvent, AutoAttendanceRules
from apps.auto_attendance.services import attendance_notices, live_bridge, live_close, rules
from apps.auto_attendance.tests_device_flow import DeviceFlowBase
from apps.auto_attendance.tests_live_bridge import BridgeBase
from apps.notifications.models import Notification

PUSH = 'apps.notifications.tasks.send_phone_push_task.apply_async'
KICK = 'apps.auto_attendance.services.aggregation_work.kick_worker'  # starts a background thread; not wanted when callbacks run in a test


def save_rules(**values):
    AutoAttendanceRules.objects.update_or_create(pk=1, defaults={'values': values})
    rules.clear_cache()


def notices(user):
    return Notification.objects.filter(user=user, module='attendance', reference_id__startswith='geo-')


class IngestNoticeTests(DeviceFlowBase):
    def setUp(self):
        super().setUp()
        self.addCleanup(rules.clear_cache)
        self.enroll()
        self.push = mock.patch(PUSH).start()
        mock.patch(KICK).start()
        self.addCleanup(mock.patch.stopall)

    def run_ingest(self, events):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.ingest(events)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()['data']['results']

    def backdate_device(self):
        from apps.auto_attendance.models import AutoDevice
        AutoDevice.objects.filter(registry__employee=self.user).update(registered_at=timezone.now() - timedelta(days=60))

    def minutes_ago(self, minutes):
        return int((time.time() - minutes * 60) * 1000)

    def test_rule_is_off_by_default_and_nothing_is_created(self):
        self.assertFalse(rules.get('attendance_notifications_enabled'))
        self.run_ingest([self.ev()])
        self.assertEqual(AutoAttendanceEvent.objects.count(), 1)
        self.assertEqual(notices(self.user).count(), 0)
        self.push.assert_not_called()

    def test_arrival_notice_when_on_and_text_names_no_place(self):
        save_rules(attendance_notifications_enabled=True)
        self.run_ingest([self.ev(kind='CHECK_IN')])
        notice = notices(self.user).get()
        self.assertEqual(notice.title, 'Office arrival')
        self.assertIn('You arrived at the office at', notice.message)
        self.assertNotIn(self.branch.branch_name, notice.message)
        self.push.assert_called_once()

    def test_departure_notice(self):
        save_rules(attendance_notifications_enabled=True)
        self.run_ingest([self.ev(kind='CHECK_IN', detected_ms=self.minutes_ago(10)), self.ev(kind='CHECK_OUT', detected_ms=self.minutes_ago(2))])
        self.assertEqual(sorted(notices(self.user).values_list('title', flat=True)), ['Office arrival', 'Office departure'])

    def test_replaying_the_same_event_never_notifies_twice(self):
        save_rules(attendance_notifications_enabled=True)
        event = self.ev()
        self.run_ingest([event])
        self.run_ingest([event, dict(event)])
        self.assertEqual(notices(self.user).count(), 1)

    def test_rejected_event_creates_no_notice(self):
        save_rules(attendance_notifications_enabled=True)
        self.run_ingest([self.ev(detected_ms=int(time.time() * 1000) + 3_600_000)])
        self.assertEqual(notices(self.user).count(), 0)

    def test_repeated_arrival_is_stored_but_announced_once(self):
        save_rules(attendance_notifications_enabled=True)
        self.run_ingest([self.ev(kind='CHECK_IN', detected_ms=self.minutes_ago(5)), self.ev(kind='CHECK_IN', detected_ms=self.minutes_ago(4))])
        self.assertEqual(AutoAttendanceEvent.objects.count(), 2)
        self.assertEqual(notices(self.user).count(), 1)

    def test_stale_event_from_an_offline_phone_is_not_announced(self):
        self.backdate_device()  # an event from before the phone was registered would be refused, not late
        save_rules(attendance_notifications_enabled=True, attendance_notice_max_delay_minutes=30)
        self.run_ingest([self.ev(kind='CHECK_IN', detected_ms=self.minutes_ago(120))])
        self.assertEqual(AutoAttendanceEvent.objects.count(), 1)
        self.assertEqual(notices(self.user).count(), 0)

    def test_rolled_back_transaction_sends_no_notice(self):
        save_rules(attendance_notifications_enabled=True)
        with self.captureOnCommitCallbacks(execute=True):
            try:
                with transaction.atomic():
                    self.ingest([self.ev()])
                    raise RuntimeError('rollback')
            except RuntimeError:
                pass
        self.assertEqual(notices(self.user).count(), 0)

    def test_push_failure_does_not_undo_attendance(self):
        save_rules(attendance_notifications_enabled=True)
        self.push.side_effect = RuntimeError('firebase down')
        self.run_ingest([self.ev()])
        self.assertEqual(AutoAttendanceEvent.objects.count(), 1)
        self.assertEqual(notices(self.user).count(), 1)

    def test_notice_failure_does_not_undo_attendance(self):
        save_rules(attendance_notifications_enabled=True)
        with mock.patch('apps.notifications.signals._notify', side_effect=RuntimeError('boom')):
            self.run_ingest([self.ev()])
        self.assertEqual(AutoAttendanceEvent.objects.count(), 1)


class PunchNoticeTests(BridgeBase):
    def setUp(self):
        super().setUp()
        self.addCleanup(rules.clear_cache)
        mock.patch(PUSH).start()
        mock.patch(KICK).start()
        self.addCleanup(mock.patch.stopall)

    def run_in(self):
        with self.captureOnCommitCallbacks(execute=True):
            return live_bridge.write_in_punch(self.user, self.day)

    def test_off_by_default_no_notice_but_punch_written(self):
        self.assertEqual(self.run_in().outcome, 'WRITTEN')
        self.assertEqual(notices(self.user).count(), 0)

    def test_automatic_check_in_notice_once(self):
        save_rules(attendance_notifications_enabled=True)
        self.assertEqual(self.run_in().outcome, 'WRITTEN')
        self.assertEqual(self.run_in().outcome, 'ALREADY_WRITTEN')  # a second run is not a new action
        notice = notices(self.user).get()
        self.assertEqual(notice.title, 'Automatic check-in recorded')
        self.assertTrue(notice.reference_id.startswith('geo-punch-'))

    def test_automatic_check_out_notice_once(self):
        save_rules(attendance_notifications_enabled=True)
        self.run_in()
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(live_close.close_day(self.user, self.day).outcome, 'WRITTEN')
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(live_close.close_day(self.user, self.day).outcome, 'ALREADY_WRITTEN')
        self.assertEqual(sorted(notices(self.user).values_list('title', flat=True)), ['Automatic check-in recorded', 'Automatic check-out recorded'])

    def test_notice_error_does_not_undo_the_punch(self):
        save_rules(attendance_notifications_enabled=True)
        with mock.patch('apps.notifications.signals._notify', side_effect=RuntimeError('boom')):
            self.assertEqual(self.run_in().outcome, 'WRITTEN')
        self.assertEqual(self.official().count(), 1)

    def test_helper_never_raises_for_a_missing_row(self):
        save_rules(attendance_notifications_enabled=True)
        self.assertFalse(attendance_notices.notice_for_event('00000000-0000-0000-0000-000000000000'))
        self.assertFalse(attendance_notices.notice_for_punch('00000000-0000-0000-0000-000000000000', True))


class CatalogTests(DeviceFlowBase):
    def test_switch_is_listed_and_defaults_off(self):
        from apps.auto_attendance.notification_switches import NOTICES_KEY, smart_geo_switches
        self.assertIn(NOTICES_KEY, [switch.key for switch in smart_geo_switches()])
        self.assertFalse(rules.get('attendance_notifications_enabled'))
        self.assertEqual(rules.get('attendance_notice_max_delay_minutes'), 30)
