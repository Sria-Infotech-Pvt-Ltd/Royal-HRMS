"""Parity report: late mark, loss of pay and overtime compared through the official rules. Synthetic data only."""
import datetime
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock

from apps.attendance.models import AttendancePunch, AttendanceRecord
from apps.attendance.services_attendance import AttendanceProcessorService
from apps.auto_attendance.models import AutoDailySummary
from apps.auto_attendance.services import live_parity
from apps.auto_attendance.services.errors import AutoApiError
from apps.auto_attendance.tests_live_admin import BASE, LiveAdminBase


def make_cfg(ot_hours=9, grace=10, forgive=True, start=datetime.time(9, 0)):
    return SimpleNamespace(
        working_hours=SimpleNamespace(shift_start=start, shift_end=datetime.time(18, 0), grace_period_minutes=grace, break_duration_minutes=60),
        punch_rules=SimpleNamespace(min_hours_full_day=8, min_hours_half_day=4, short_hours_as_half_day=False, early_exit_grace_minutes=30),
        overtime_rules=SimpleNamespace(ot_threshold_hours=ot_hours),
        late_mark_rules=SimpleNamespace(forgive_late_when_full_hours=forgive),
    )


class FormulaTests(LiveAdminBase):
    def test_day_lop(self):
        self.assertEqual([str(live_parity.day_lop(s)) for s in ('absent', 'half_day', 'present', 'late', 'on_leave')], ['1', '0.5', '0', '0', '0'])

    def test_lop_for_totals_matches_the_payroll_formula(self):
        self.assertEqual(live_parity.lop_for_totals(1, 2, 7, 3, Decimal('1')), Decimal('4'))      # 1 + 1 + (7 // 3) x 1
        self.assertEqual(live_parity.lop_for_totals(0, 1, 5, 2, Decimal('0.5')), Decimal('1.5'))   # 0.5 + 2 x 0.5
        self.assertEqual(live_parity.lop_for_totals(2, 0, 9, 0, Decimal('0')), Decimal('2'))       # late-mark LOP off


class ComparisonTests(LiveAdminBase):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(live_parity, '_get_settings', return_value=make_cfg())
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher_att = mock.patch('apps.attendance.services_attendance._get_settings', return_value=make_cfg())
        patcher_att.start()
        self.addCleanup(patcher_att.stop)

    def report(self):
        data = live_parity.parity_report(self.day, self.day)
        return data, data['rows'][0]

    def official(self, **values):
        defaults = {'employee': self.user, 'date': self.day, 'status': 'present', 'first_punch_in': datetime.time(8, 50), 'last_punch_out': datetime.time(18, 0),
                    'total_working_minutes': 490, 'overtime_minutes': 0, 'is_late': False}
        return AttendanceRecord.objects.create(**{**defaults, **values})

    def test_real_manual_punches_with_the_same_times_agree_on_everything(self):
        for kind, at in (('IN', self.at(8, 50)), ('OUT', self.at(18, 0))):
            AttendancePunch.objects.create(employee=self.user, punch_type=kind, punched_at=at, source='web')
        AttendanceProcessorService.process_day(self.user, self.day)
        data, row = self.report()
        self.assertEqual((row['statusMatch'], row['exactStatusMatch'], row['lateMatch'], row['lopMatch'], row['workedMatch'], row['overtimeMatch']), (True,) * 6)
        for key in ('presenceMatchPercent', 'lateMarkMatchPercent', 'lopDayMatchPercent', 'workedTimeMatchPercent', 'overtimeMatchPercent'):
            self.assertEqual(data[key], 100.0, key)

    def test_late_mark_disagreement(self):
        self.official(status='late', is_late=True, first_punch_in=datetime.time(9, 30), total_working_minutes=450)
        data, row = self.report()
        self.assertEqual((row['autoLate'], row['officialLate'], row['lateMatch']), (False, True, False))
        self.assertEqual(data['lateMarkMatchPercent'], 0.0)

    def test_automatic_arrival_after_grace_counts_as_a_late_mark(self):
        AutoDailySummary.objects.update(first_observed_at=None)   # no earlier arrival, so the 09:00 verification time is used
        self.official()
        with mock.patch.object(live_parity, '_get_settings', return_value=make_cfg(forgive=False, grace=0, start=datetime.time(8, 30))):
            _, row = self.report()
        self.assertEqual((row['autoStatus'], row['autoLate']), ('late', True))

    def test_loss_of_pay_disagreement(self):
        self.official(status='absent', first_punch_in=None, last_punch_out=None, total_working_minutes=0)
        _, row = self.report()
        self.assertEqual((row['autoLop'], row['officialLop'], row['lopMatch'], row['statusMatch']), ('0', '1', False, False))

    def test_overtime_comes_from_the_overtime_rule(self):
        self.official()
        with mock.patch.object(live_parity, '_get_settings', return_value=make_cfg(ot_hours=7)):
            _, row = self.report()
        self.assertEqual((row['autoOvertimeMinutes'], row['officialOvertimeMinutes'], row['overtimeMatch']), (70, 0, False))

    def test_worked_time_within_tolerance_matches(self):
        self.official(total_working_minutes=480)   # automatic 490, gap 10 <= 15
        self.assertTrue(self.report()[1]['workedMatch'])
        AttendanceRecord.objects.update(total_working_minutes=440)  # gap 50
        self.assertFalse(self.report()[1]['workedMatch'])

    def test_review_day_is_simulated_as_absent(self):
        AutoDailySummary.objects.update(review_required=True)
        self.official()
        _, row = self.report()
        self.assertEqual((row['autoStatus'], row['reviewRequired'], row['statusMatch']), ('absent', True, False))

    def test_still_inside_is_an_open_session(self):
        summary = AutoDailySummary.objects.get()
        AutoDailySummary.objects.update(result={**summary.result, 'presence': {'state': 'INSIDE'}})
        self.official()
        self.assertEqual(self.report()[1]['autoStatus'], 'present')

    def test_no_official_record_counts_as_absent_officially(self):
        _, row = self.report()
        self.assertEqual((row['officialStatus'], row['officialLop'], row['statusMatch']), (None, '1', False))

    def test_off_and_leave_days_are_skipped(self):
        self.official(status='on_leave', first_punch_in=None, last_punch_out=None, total_working_minutes=0)
        self.assertEqual(live_parity.parity_report(self.day, self.day)['days'], 0)

    def test_employee_totals_use_the_late_mark_rule(self):
        self.official(status='late', is_late=True, first_punch_in=datetime.time(9, 30))
        with mock.patch.object(live_parity, 'late_mark_rule', return_value=(1, Decimal('1'))):
            data = live_parity.parity_report(self.day, self.day)
        total = data['employeeTotals'][0]
        self.assertEqual((total['officialLateMarks'], total['autoLateMarks'], Decimal(total['officialLopDays']), Decimal(total['autoLopDays'])), (1, 0, Decimal('1'), Decimal('0')))

    def test_range_validation(self):
        for start, end in ((self.day + datetime.timedelta(days=1), self.day), (self.day - datetime.timedelta(days=200), self.day)):
            with self.assertRaises(AutoApiError):
                live_parity.parity_report(start, end)

    def test_report_changes_nothing(self):
        self.official()
        before = (AttendanceRecord.objects.count(), AttendancePunch.objects.count(), AutoDailySummary.objects.count())
        self.report()
        self.assertEqual((AttendanceRecord.objects.count(), AttendancePunch.objects.count(), AutoDailySummary.objects.count()), before)


class EndpointTests(LiveAdminBase):
    def get(self, client, **query):
        params = {'from': self.day, 'to': self.day, **query}
        return client.get(BASE + 'parity/', params)

    def test_endpoint_returns_the_new_measures_and_pages_the_rows(self):
        data = self.get(self.root).json()['data']
        for key in ('presenceMatchPercent', 'lateMarkMatchPercent', 'lopDayMatchPercent', 'overtimeMatchPercent', 'workedTimeMatchPercent', 'employeeTotals', 'note'):
            self.assertIn(key, data)
        self.assertNotIn('rows', data)
        self.assertEqual(data['rowsPage']['count'], 1)

    def test_permission_and_validation(self):
        self.assertEqual(self.get(self.plain).status_code, 403)
        self.assertEqual(self.get(self.root, to=self.day - datetime.timedelta(days=1)).status_code, 400)
        self.assertEqual(self.root.get(BASE + 'parity/').status_code, 400)

    def test_branch_scope_filters_days(self):
        from apps.auto_attendance.tests_support import make_branch
        self.assertEqual(live_parity.parity_report(self.day, self.day, make_branch('GEO08').pk)['days'], 0)
        self.assertEqual(live_parity.parity_report(self.day, self.day, self.branch.pk)['days'], 1)
