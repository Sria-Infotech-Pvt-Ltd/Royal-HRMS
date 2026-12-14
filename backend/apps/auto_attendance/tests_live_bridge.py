"""LIVE bridge phase 1 (IN only): every stop rule, idempotency, and that nothing else is touched. Synthetic data only."""
import datetime
from unittest import mock

from django.test import TestCase, override_settings

from apps.attendance.models import AttendanceFaceVerificationRules, AttendancePunch, AttendanceRecord, AttendanceSettings
from apps.auto_attendance.models import AutoAttendanceSettings, AutoDailySummary, AutoOfficialLink, EmployeeAutoEligibility
from apps.auto_attendance.services import aggregation, live_bridge
from apps.auto_attendance.services.errors import AutoApiError
from apps.auto_attendance.services.eligibility import set_eligibility
from apps.auto_attendance.tests_aggregation import DayFixture
from apps.auto_attendance.tests_support import CONFIGURED
from apps.payroll.models import PayrollCycle

APPLICABLE = mock.patch('apps.auto_attendance.services.live_bridge.not_applicable_reason', return_value=None)


def switch_live(on=True):
    config = AutoAttendanceSettings.load()
    config.live_enabled = on
    config.save()


def set_face_flag(on=True):
    settings = AttendanceSettings.objects.first() or AttendanceSettings.objects.create()
    AttendanceFaceVerificationRules.objects.update_or_create(settings=settings, defaults={'daily_verification_covers_auto': on})


@CONFIGURED
class BridgeBase(DayFixture):
    def setUp(self):
        super().setUp()
        self.admin_patch = APPLICABLE.start()
        self.addCleanup(APPLICABLE.stop)
        switch_live()
        set_face_flag()
        row = set_eligibility(self.user, is_enabled=True, branch=self.branch, changed_by=None, reason='t', mode='live')
        EmployeeAutoEligibility.objects.filter(pk=row.pk).update(effective_from=self.at(0, 1) - datetime.timedelta(days=30))
        self.build_example()
        aggregation.drain()

    def official(self):
        return AttendancePunch.objects.filter(employee=self.user)


class WriteTests(BridgeBase):
    def test_writes_one_geo_in_punch_and_a_record(self):
        result = live_bridge.write_in_punch(self.user, self.day)
        self.assertEqual(result.outcome, 'WRITTEN')
        punch = self.official().get()
        self.assertEqual((punch.source, punch.punch_type, punch.face_verified, punch.is_inside_geofence), ('geo', 'IN', True, True))
        self.assertEqual(punch.branch_id, self.branch.pk)
        self.assertTrue(AttendanceRecord.objects.filter(employee=self.user, date=self.day).exists())
        link = AutoOfficialLink.objects.get()
        self.assertEqual(link.punch_id, punch.pk)
        self.assertEqual(link.summary_hash, AutoDailySummary.objects.get().result_hash)

    def test_in_time_is_arrival_when_verified_within_the_window(self):
        live_bridge.write_in_punch(self.user, self.day)
        self.assertEqual(self.official().get().punched_at, self.at(8, 50))     # arrived 08:50, verified 09:00

    def test_in_time_is_arrival_even_when_verified_late_by_default(self):
        with override_settings(AUTO_ATTENDANCE_LIVE_ARRIVAL_WINDOW_MINUTES=5):
            live_bridge.write_in_punch(self.user, self.day)
        self.assertEqual(self.official().get().punched_at, self.at(8, 50))     # owner decision D1: counts from arrival

    def test_window_mode_uses_verification_time_when_verified_late(self):
        from apps.auto_attendance.models import AutoAttendanceRules
        from apps.auto_attendance.services import rules
        self.addCleanup(rules.clear_cache)
        AutoAttendanceRules.objects.update_or_create(pk=1, defaults={'values': {'live_in_time_mode': 'arrival_within_window', 'live_arrival_window_minutes': 5}})
        rules.clear_cache()
        live_bridge.write_in_punch(self.user, self.day)
        self.assertEqual(self.official().get().punched_at, self.at(9, 0))

    def test_second_run_changes_nothing(self):
        first = live_bridge.write_in_punch(self.user, self.day)
        second = live_bridge.write_in_punch(self.user, self.day)
        self.assertEqual(second.outcome, 'ALREADY_WRITTEN')
        self.assertEqual(second.punch_id, first.punch_id)
        self.assertEqual((self.official().count(), AutoOfficialLink.objects.count()), (1, 1))


class StopRuleTests(BridgeBase):
    def assert_skipped(self, reason, day=None):
        result = live_bridge.write_in_punch(self.user, day or self.day)
        self.assertEqual((result.outcome, result.reason), ('SKIPPED', reason))
        self.assertEqual((self.official().filter(source='geo').count(), AutoOfficialLink.objects.count()), (0, 0))

    def test_live_master_switch_off(self):
        switch_live(False)
        self.assert_skipped('LIVE_OFF')

    def test_feature_off(self):
        config = AutoAttendanceSettings.load()
        config.is_enabled = False
        config.save()
        self.assert_skipped('LIVE_OFF')

    def test_shadow_employee_is_never_written(self):
        set_eligibility(self.user, is_enabled=True, branch=self.branch, changed_by=None, reason='back', mode='shadow')
        self.assert_skipped('NOT_LIVE_EMPLOYEE')

    def test_face_policy_off(self):
        set_face_flag(False)
        self.assert_skipped('FACE_POLICY_OFF')

    def test_day_not_applicable(self):
        with mock.patch('apps.auto_attendance.services.live_bridge.not_applicable_reason', return_value='HOLIDAY'):
            self.assert_skipped('DAY_NOT_APPLICABLE')

    def test_manual_punch_wins(self):
        AttendancePunch.objects.create(employee=self.user, punch_type='IN', punched_at=self.at(9, 30), source='web')
        self.assert_skipped('MANUAL_WINS')

    def test_approved_correction_wins(self):
        from apps.attendance.models import AttendanceCorrection
        with mock.patch('apps.auto_attendance.services.live_bridge.AttendanceCorrection') as correction:
            correction.STATUS_APPROVED = 'approved'
            correction.objects.filter.return_value.exists.return_value = True
            self.assert_skipped('MANUAL_WINS')
        self.assertTrue(AttendanceCorrection.STATUS_APPROVED)

    def test_hr_edit_wins(self):
        from apps.attendance.models import AttendanceAuditLog
        from apps.attendance.services_audit_log import write_audit_log
        write_audit_log(employee=self.user, date=self.day, event=AttendanceAuditLog.EVENT_MANUALLY_EDITED, action='edit')
        self.assert_skipped('MANUAL_WINS')

    def test_review_required_day(self):
        AutoDailySummary.objects.update(review_required=True)
        self.assert_skipped('REVIEW_REQUIRED')

    def test_no_face_verification(self):
        # Evidence is immutable, so use a day that has no face-verified authorization at all.
        self.assert_skipped('NO_FACE_VERIFICATION', day=self.day - datetime.timedelta(days=1))

    def test_no_summary(self):
        AutoDailySummary.objects.all().delete()
        self.assert_skipped('NO_SUMMARY')

    def test_payroll_period_locked(self):
        PayrollCycle.objects.create(
            cycle_start=self.day - datetime.timedelta(days=5), cycle_end=self.day + datetime.timedelta(days=5),
            pay_date=self.day + datetime.timedelta(days=10), created_by=self.user, status=PayrollCycle.STATUS_ATTENDANCE_APPROVED,
        )
        self.assert_skipped('PAYROLL_LOCKED')

    def test_inactive_employee(self):
        self.user.is_active = False
        self.user.save(update_fields=['is_active'])
        self.assert_skipped('NOT_LIVE_EMPLOYEE')


class EligibilityGuardTests(TestCase):
    def setUp(self):
        from apps.auto_attendance.tests_support import make_employee
        self.user, self.branch = make_employee('guard@example.com')

    def refused(self, code):
        with self.assertRaises(AutoApiError) as caught:
            set_eligibility(self.user, is_enabled=True, branch=self.branch, changed_by=None, reason='t', mode='live')
        self.assertEqual(caught.exception.code, code)

    def test_live_refused_without_master_switch(self):
        set_face_flag()
        self.refused('LIVE_NOT_ENABLED')

    def test_live_refused_without_face_flag(self):
        switch_live()
        self.refused('LIVE_FACE_POLICY_OFF')

    def test_unknown_mode_refused(self):
        with self.assertRaises(AutoApiError):
            set_eligibility(self.user, is_enabled=True, branch=self.branch, changed_by=None, reason='t', mode='bogus')

    def test_back_to_shadow_is_always_allowed(self):
        switch_live()
        set_face_flag()
        set_eligibility(self.user, is_enabled=True, branch=self.branch, changed_by=None, reason='t', mode='live')
        switch_live(False)
        row = set_eligibility(self.user, is_enabled=True, branch=self.branch, changed_by=None, reason='t', mode='shadow')
        self.assertEqual(row.mode, 'shadow')
        self.assertEqual(EmployeeAutoEligibility.objects.filter(employee=self.user).count(), 3)

    def test_defaults_are_off(self):
        self.assertFalse(AutoAttendanceSettings.load().live_enabled)
        self.assertEqual(EmployeeAutoEligibility.objects.get(employee=self.user).mode, 'shadow')
