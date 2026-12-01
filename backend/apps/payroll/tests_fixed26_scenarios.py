"""The real-days scenarios of tests_salary_slip_service, repeated on the fixed-26 basis (the owner's chosen divisor). Every figure is
worked out by hand from a base of 30,000 (basic = half = 15,000) in April 2026 (30 days), with no rounding on the components."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from apps.attendance.models import AttendanceRecord
from apps.hrms.models import DURATION_MORNING, REQ_APPROVED, SEP_APPROVED, Holiday, LeaveRequest, SeparationRequest
from apps.payroll.tests_payment_days_divisor import DivisorTestBase

D = Decimal


class FixedTwentySixScenarioTests(DivisorTestBase):
    divisor = 'fixed_26'

    def test_leaver_on_the_10th_is_paid_ten_thirtieths_of_26(self):
        kind = SeparationRequest._meta.get_field('separation_type').choices[0][0]
        SeparationRequest.objects.create(employee=self.employee, separation_type=kind, request_date=date(2026, 3, 1),
                                         proposed_last_working_day=date(2026, 4, 10), status=SEP_APPROVED)
        slip = self.slip()
        self.assertEqual(slip.payment_days, D('8.6667'))                              # 26 * 10 / 30, kept to four decimals
        self.assertAlmostEqual(float(self.line(slip, 'BASIC')), 5000.0, delta=0.05)   # 15000 * 10/30; cents off from the 4-decimal days

    def test_two_half_day_leaves_without_pay_take_one_day_off(self):
        for day in (6, 7):
            LeaveRequest.objects.create(employee=self.employee, leave_type='LWP', start_date=date(2026, 4, day), end_date=date(2026, 4, day),
                                        total_days=D('0.5'), duration=DURATION_MORNING, status=REQ_APPROVED, is_lwp=True)
        slip = self.slip()
        self.assertEqual((slip.payment_days, slip.leave_without_pay), (D('25'), D('1')))
        self.assertEqual(self.line(slip, 'BASIC'), D('14423.08'))                     # 15000 * 25 / 26

    def test_a_holiday_does_not_change_a_full_month_and_each_leave_day_is_still_one_26th(self):
        Holiday.objects.create(name='Fictional holiday', date=date(2026, 4, 14))
        full = self.slip()
        self.assertEqual((full.payment_days, self.line(full, 'BASIC')), (D('26'), D('15000')))
        self.leave_without_pay(date(2026, 4, 6), date(2026, 4, 6), 1)
        one_day_off = self.slip()
        self.assertEqual((one_day_off.payment_days, self.line(one_day_off, 'BASIC')), (D('25'), D('14423.08')))

    def test_attendance_basis_two_absent_days_and_a_half_day(self):
        self.settings.payroll_based_on = 'attendance'
        self.settings.save()
        for day, status in ((2, AttendanceRecord.STATUS_ABSENT), (3, AttendanceRecord.STATUS_ABSENT), (4, AttendanceRecord.STATUS_HALF_DAY)):
            AttendanceRecord.objects.create(employee=self.employee, date=date(2026, 4, day), status=status)
        slip = self.slip()
        self.assertEqual(slip.payment_days, D('23.5'))                                # 26 - 2 - 0.5
        self.assertEqual(self.line(slip, 'BASIC'), D('13557.69'))                     # 15000 * 23.5 / 26

    def test_revision_on_the_16th_pays_each_assignment_its_own_days(self):
        self.assign(date(2026, 4, 16), '36000')
        slip = self.slip()
        self.assertEqual([part['payment_days'] for part in slip.segments], ['13.0000', '13.0000'])    # 26 * 15/30 each
        self.assertEqual(self.line(slip, 'BASIC'), D('16500'))                        # 15000*13/26 + 18000*13/26 = 7500 + 9000
