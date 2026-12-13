"""Phase 0 of LIVE mode: the new punch source, the face flag (default off) and the read-only guards. No behaviour change is tested here."""
import datetime

from django.test import TestCase

from apps.accounts.factories import make_user
from apps.attendance.models import AttendanceFaceVerificationRules, AttendancePunch, AttendanceSettings
from apps.auto_attendance.services import live_guards
from apps.payroll.models import PayrollCycle

DAY = datetime.date(2026, 11, 10)


class PunchSourceTests(TestCase):
    def test_geo_is_a_valid_source_and_old_ones_remain(self):
        values = {value for value, _ in AttendancePunch.SOURCE_CHOICES}
        self.assertIn('geo', values)
        self.assertTrue({'web', 'mobile', 'biometric', 'manual', 'system', 'voice'} <= values)
        self.assertEqual(AttendancePunch.SOURCE_GEO, 'geo')
        self.assertLessEqual(len('geo'), AttendancePunch._meta.get_field('source').max_length)


class FaceFlagTests(TestCase):
    def test_flag_defaults_off_and_no_row_means_off(self):
        self.assertFalse(live_guards.daily_verification_covers_auto())
        settings = AttendanceSettings.objects.create()
        rules = AttendanceFaceVerificationRules.objects.create(settings=settings)
        self.assertFalse(rules.daily_verification_covers_auto)
        self.assertFalse(live_guards.daily_verification_covers_auto())

    def test_flag_on_is_seen(self):
        settings = AttendanceSettings.objects.create()
        AttendanceFaceVerificationRules.objects.create(settings=settings, daily_verification_covers_auto=True)
        self.assertTrue(live_guards.daily_verification_covers_auto())


class PayrollLockTests(TestCase):
    def setUp(self):
        self.user = make_user('lock@example.com', employee_id='LCK0001')

    def _cycle(self, status, start=datetime.date(2026, 11, 1), end=datetime.date(2026, 11, 30)):
        return PayrollCycle.objects.create(
            cycle_start=start, cycle_end=end, pay_date=end + datetime.timedelta(days=5), created_by=self.user, status=status,
        )

    def test_no_cycle_is_not_locked(self):
        self.assertFalse(live_guards.payroll_period_locked(DAY))

    def test_open_states_do_not_lock(self):
        for status in (PayrollCycle.STATUS_DRAFT, PayrollCycle.STATUS_ATTENDANCE_PENDING, PayrollCycle.STATUS_CANCELLED):
            with self.subTest(status=status):
                PayrollCycle.objects.all().delete()
                self._cycle(status)
                self.assertFalse(live_guards.payroll_period_locked(DAY))

    def test_every_state_after_attendance_approval_locks(self):
        for status in live_guards.LOCKING_CYCLE_STATUSES:
            with self.subTest(status=status):
                PayrollCycle.objects.all().delete()
                self._cycle(status)
                self.assertTrue(live_guards.payroll_period_locked(DAY))

    def test_only_the_covered_dates_lock(self):
        self._cycle(PayrollCycle.STATUS_CLOSED)
        self.assertTrue(live_guards.payroll_period_locked(datetime.date(2026, 11, 1)))
        self.assertTrue(live_guards.payroll_period_locked(datetime.date(2026, 11, 30)))
        self.assertFalse(live_guards.payroll_period_locked(datetime.date(2026, 12, 1)))
        self.assertFalse(live_guards.payroll_period_locked(datetime.date(2026, 10, 31)))

    def test_locking_states_match_the_real_cycle_states(self):
        real = {value for value, _ in PayrollCycle.STATUS_CHOICES}
        self.assertTrue(set(live_guards.LOCKING_CYCLE_STATUSES) <= real)
