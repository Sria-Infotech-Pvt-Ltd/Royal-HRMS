"""LIVE bridge phase 2: day-close OUT, drift flags and the periodic pass. Synthetic data only."""
import datetime
from unittest import mock

from apps.attendance.models import AttendancePunch, AttendanceRecord
from apps.auto_attendance.models import AutoDailySummary, AutoOfficialLink
from apps.auto_attendance.services import live_bridge, live_close
from apps.auto_attendance.tests_live_bridge import BridgeBase, switch_live

HOUR = datetime.timedelta(hours=1)


class CloseTests(BridgeBase):
    def setUp(self):
        super().setUp()
        live_bridge.write_in_punch(self.user, self.day)

    def geo(self, kind):
        return self.official().filter(source='geo', punch_type=kind)

    def skipped(self, reason):
        result = live_close.close_day(self.user, self.day)
        self.assertEqual((result.outcome, result.reason), ('SKIPPED', reason))
        self.assertFalse(self.geo('OUT').exists())

    def test_writes_out_at_the_last_confirmed_exit_and_builds_the_record(self):
        result = live_close.close_day(self.user, self.day)
        self.assertEqual(result.outcome, 'WRITTEN')
        out = self.geo('OUT').get()
        self.assertEqual((out.punched_at, out.source, out.face_verified), (self.at(18, 0), 'geo', False))
        record = AttendanceRecord.objects.get(employee=self.user, date=self.day)
        self.assertIsNotNone(record.first_punch_in)
        self.assertIsNotNone(record.last_punch_out)
        self.assertEqual(AutoOfficialLink.objects.filter(punch_type='OUT').count(), 1)

    def test_second_run_changes_nothing(self):
        first = live_close.close_day(self.user, self.day)
        second = live_close.close_day(self.user, self.day)
        self.assertEqual(second.outcome, 'ALREADY_WRITTEN')
        self.assertEqual(second.punch_id, first.punch_id)
        self.assertEqual(self.geo('OUT').count(), 1)

    def test_no_in_link_no_out(self):
        AutoOfficialLink.objects.all().delete()
        self.skipped('NO_IN_LINK')

    def test_same_day_not_closed_before_shift_end(self):
        now = datetime.datetime.combine(self.day, datetime.time(14, 0), tzinfo=self.at(0).tzinfo)
        with mock.patch.object(live_close, 'shift_end', return_value=datetime.time(18, 0)), \
             mock.patch.object(live_close.timezone, 'localtime', return_value=now):
            self.assertFalse(live_close._day_closed(self.day, now))
            self.assertTrue(live_close._day_closed(self.day, now.replace(hour=18, minute=1)))
        with mock.patch.object(live_close, 'shift_end', return_value=None), \
             mock.patch.object(live_close.timezone, 'localtime', return_value=now):
            self.assertFalse(live_close._day_closed(self.day, now))

    def test_past_day_is_closed(self):
        self.assertTrue(live_close._day_closed(self.day, self.at(12) + datetime.timedelta(days=2)))

    def test_still_inside_gets_no_out(self):
        summary = AutoDailySummary.objects.get()
        AutoDailySummary.objects.update(result={**summary.result, 'presence': {'state': 'INSIDE'}})
        self.skipped('NO_EXIT')

    def test_never_exited_gets_no_out(self):
        AutoDailySummary.objects.update(latest_out_at=None)
        self.skipped('NO_EXIT')

    def test_exit_before_the_in_is_refused(self):
        AutoDailySummary.objects.update(latest_out_at=self.at(8, 0))
        self.skipped('OUT_NOT_AFTER_IN')

    def test_review_day_gets_no_out(self):
        AutoDailySummary.objects.update(review_required=True)
        self.skipped('REVIEW_REQUIRED')

    def test_punch_cap_of_one_blocks_the_pair(self):
        with mock.patch('apps.attendance.services_attendance.PunchService.daily_punch_cap', return_value=1):
            self.skipped('PUNCH_CAP')

    def test_cap_of_two_allows_the_pair(self):
        with mock.patch('apps.attendance.services_attendance.PunchService.daily_punch_cap', return_value=2):
            self.assertEqual(live_close.close_day(self.user, self.day).outcome, 'WRITTEN')

    def test_manual_punch_out_wins(self):
        AttendancePunch.objects.create(employee=self.user, punch_type='OUT', punched_at=self.at(17, 0), source='web')
        self.skipped('MANUAL_WINS')

    def test_switch_off_stops_the_close(self):
        switch_live(False)
        self.skipped('LIVE_OFF')


class DriftTests(BridgeBase):
    def setUp(self):
        super().setUp()
        live_bridge.write_in_punch(self.user, self.day)
        live_close.close_day(self.user, self.day)

    def test_matching_summary_has_no_drift(self):
        self.assertEqual(live_close.detect_drift(self.user, self.day), 0)
        self.assertEqual(live_close.drift_rows(), [])

    def test_changed_exit_is_flagged_and_clears_when_it_matches_again(self):
        AutoDailySummary.objects.update(latest_out_at=self.at(19, 0))
        self.assertEqual(live_close.detect_drift(self.user, self.day), 1)
        rows = live_close.drift_rows()
        self.assertEqual((rows[0]['punchType'], rows[0]['note']), ('OUT', 'OUT_TIME_CHANGED'))
        self.assertEqual(AttendancePunch.objects.filter(source='geo', punch_type='OUT').get().punched_at, self.at(18, 0))   # never rewritten
        AutoDailySummary.objects.update(latest_out_at=self.at(18, 0))
        self.assertEqual(live_close.detect_drift(self.user, self.day), 0)
        self.assertEqual(live_close.drift_rows(), [])

    def test_changed_arrival_is_flagged_on_the_in(self):
        AutoDailySummary.objects.update(first_observed_at=self.at(8, 40))
        self.assertEqual(live_close.detect_drift(self.user, self.day), 1)
        self.assertEqual(live_close.drift_rows()[0]['note'], 'IN_TIME_CHANGED')

    def test_return_after_out_is_flagged(self):
        summary = AutoDailySummary.objects.get()
        AutoDailySummary.objects.update(result={**summary.result, 'presence': {'state': 'INSIDE'}})
        live_close.detect_drift(self.user, self.day)
        self.assertEqual({row['note'] for row in live_close.drift_rows()}, {'RETURNED_AFTER_OUT'})


class PassTests(BridgeBase):
    def now(self):
        return self.at(12, 0) + datetime.timedelta(days=1)   # "today" is the day after the fixture day, so the fixture day is yesterday

    def test_pass_writes_in_and_out_then_is_quiet(self):
        first = live_close.run_pass(self.now())
        self.assertEqual((first['written_in'], first['written_out'], first['errors']), (1, 1, 0))
        second = live_close.run_pass(self.now())
        self.assertEqual((second['written_in'], second['written_out'], second['errors']), (0, 0, 0))
        self.assertEqual(AttendancePunch.objects.filter(source='geo').count(), 2)

    def test_pass_does_nothing_while_live_is_off(self):
        switch_live(False)
        self.assertEqual(live_close.run_pass(self.now()), {'skipped': 'LIVE_OFF'})
        self.assertFalse(AttendancePunch.objects.filter(source='geo').exists())

    def test_one_failure_does_not_stop_the_pass(self):
        with mock.patch.object(live_bridge, 'write_in_punch', side_effect=RuntimeError('boom')):
            result = live_close.run_pass(self.now())
        self.assertGreaterEqual(result['errors'], 1)

    def test_shadow_employees_are_never_touched(self):
        from apps.auto_attendance.models import EmployeeAutoEligibility
        EmployeeAutoEligibility.objects.update(mode='shadow')
        result = live_close.run_pass(self.now())
        self.assertEqual((result['written_in'], result['written_out']), (0, 0))

    def test_task_is_registered_and_runs(self):
        from apps.auto_attendance import tasks
        switch_live(False)
        self.assertEqual(tasks.run_live_bridge(), {'skipped': 'LIVE_OFF'})
