"""The absence-job guard: a day that is present by verified automatic attendance is never turned into an absence. Synthetic data only."""
import datetime
from unittest import mock

from apps.attendance.models import AttendancePunch, AttendanceRecord
from apps.attendance.services_absence import _count_consecutive_absent_days, finalize_missing_attendance
from apps.auto_attendance.models import AutoAttendanceSettings, AutoDailySummary, EmployeeAutoEligibility
from apps.auto_attendance.services import live_catch_up
from apps.auto_attendance.tests_live_bridge import BridgeBase, switch_live


class GuardBase(BridgeBase):
    def setUp(self):
        super().setUp()
        # `self.day` is two days ago, so it is closed. Treat the day as a normal working day for the official job too.
        patcher = mock.patch('apps.attendance.services_attendance.AttendanceProcessorService._is_weekly_off', return_value=False)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.cfg = mock.patch('apps.attendance.services_attendance._get_settings', return_value=None)
        self.cfg.start()
        self.addCleanup(self.cfg.stop)

    def finalize(self):
        return finalize_missing_attendance(self.day)

    def record(self):
        return AttendanceRecord.objects.filter(employee=self.user, date=self.day).first()


class FinalizeTests(GuardBase):
    def test_bridge_catches_up_instead_of_marking_absent(self):
        # Nothing has been written yet; the close-out runs first and the live day is recorded as present, not absent.
        self.finalize()
        record = self.record()
        self.assertIsNotNone(record)
        self.assertNotEqual(record.status, 'absent')
        self.assertEqual(AttendancePunch.objects.filter(employee=self.user, source='geo').count(), 2)

    def test_review_day_is_held_not_declared_absent(self):
        AutoDailySummary.objects.update(review_required=True)
        result = self.finalize()
        self.assertIsNone(self.record())
        self.assertEqual(result.get('held_for_review'), 1)

    def test_shadow_employee_with_no_record_is_still_marked_absent(self):
        EmployeeAutoEligibility.objects.update(mode='shadow')
        result = self.finalize()
        self.assertEqual(self.record().status, 'absent')
        self.assertNotIn('held_for_review', result)

    def test_live_switch_off_changes_nothing_for_the_official_job(self):
        switch_live(False)
        self.finalize()
        self.assertEqual(self.record().status, 'absent')
        self.assertFalse(AttendancePunch.objects.filter(source='geo').exists())

    def test_live_employee_with_no_automatic_presence_is_absent_as_before(self):
        AutoDailySummary.objects.update(first_verified_in_at=None, review_required=True)
        self.finalize()
        self.assertEqual(self.record().status, 'absent')

    def test_existing_record_is_never_touched(self):
        AttendanceRecord.objects.create(employee=self.user, date=self.day, status='present')
        self.finalize()
        self.assertEqual(self.record().status, 'present')
        self.assertFalse(AttendancePunch.objects.filter(source='geo').exists())

    def test_a_failure_in_the_guard_falls_back_to_the_old_behaviour(self):
        with mock.patch.object(live_catch_up, 'resolve_before_absent', side_effect=RuntimeError('boom')):
            self.finalize()
        self.assertEqual(self.record().status, 'absent')

    def test_result_shape_is_unchanged_when_nothing_is_held(self):
        EmployeeAutoEligibility.objects.update(mode='shadow')
        self.assertEqual(set(self.finalize()), {'created', 'skipped', 'reason'})


class AbsenceAlertTests(GuardBase):
    def setUp(self):
        super().setUp()
        from collections import defaultdict
        # No weekly off, whatever weekday the test runs on (the day under test may be a Saturday or Sunday).
        patcher = mock.patch('apps.attendance.services_absence._get_weekly_off_days', return_value=defaultdict(set))
        patcher.start()
        self.addCleanup(patcher.stop)

    def count(self):
        return _count_consecutive_absent_days(self.user, self.day + datetime.timedelta(days=1), 1)

    def test_verified_automatic_day_without_a_record_does_not_count_as_absent(self):
        self.assertEqual(self.count(), 0)

    def test_without_live_the_missing_record_still_counts_as_absent(self):
        switch_live(False)
        self.assertEqual(self.count(), 1)

    def test_an_official_absent_record_still_counts(self):
        AttendanceRecord.objects.create(employee=self.user, date=self.day, status='absent')
        self.assertEqual(self.count(), 1)


class HelperTests(GuardBase):
    def test_not_live_means_no_effect(self):
        other_summary_days = live_catch_up.automatic_presence_days(self.user, self.day, self.day)
        self.assertEqual(other_summary_days, {self.day})
        EmployeeAutoEligibility.objects.update(mode='shadow')
        self.assertEqual(live_catch_up.automatic_presence_days(self.user, self.day, self.day), set())
        self.assertIsNone(live_catch_up.resolve_before_absent(self.user, self.day))

    def test_reading_does_not_create_the_settings_row(self):
        AutoAttendanceSettings.objects.all().delete()
        self.assertFalse(live_catch_up.is_live_employee(self.user.pk))
        self.assertFalse(AutoAttendanceSettings.objects.exists())
