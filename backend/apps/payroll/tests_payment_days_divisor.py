"""
The payment days divisor (Payroll Settings): fixed 26, fixed 30, calendar days, calendar days minus holidays; payment days never
below 0; and the revision rules that go with it. Fictional data. March 2026 has 31 days, April 2026 has 30.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from apps.accounts.factories import make_user
from apps.hrms.models import REQ_APPROVED, Holiday, LeaveRequest
from apps.payroll.models import PayrollSettings
from apps.payroll.models_compensation import EmployeeCompensation
from apps.payroll.models_pay_structure import PayStructure, PayStructureComponent
from apps.payroll.services_salary_slip import create_slip
from apps.payroll.tests_salary_slip_service import DED, EARN, component

D = Decimal
MAR_1, MAR_31 = date(2026, 3, 1), date(2026, 3, 31)
APR_1, APR_30 = date(2026, 4, 1), date(2026, 4, 30)


class DivisorTestBase(TestCase):
    divisor = 'fixed_26'

    def setUp(self):
        cache.clear()
        self.settings, _ = PayrollSettings.objects.get_or_create()
        self.settings.payroll_based_on, self.settings.payment_days_divisor = 'leave', self.divisor
        self.settings.save()
        self.admin = make_user('div-admin@test.com')
        self.employee = make_user('div-emp@test.com', employee_id='DV100', full_name='Fictional Person', branch='Hyderabad',
                                  date_of_joining=date(2025, 1, 1))
        Holiday.objects.all().delete()                      # the demo calendar has a holiday in March: these figures assume none
        component('BASIC', EARN, 'base * 0.5', prorated=True, rounding_mode='none')     # no whole-rupee rounding, so paise show
        component('HRA', EARN, 'BASIC * 0.4', rounding_mode='none')
        component('SPECIAL', EARN, 'base * 0.3', prorated=True, rounding_mode='none')
        component('PF', DED, 'round(min(BASIC, 15000) * 0.12)')
        component('PF_FULL', DED, 'BASIC * 0.12')
        component('CAR', EARN, default_value=D('2000'))
        self.structure = self.structure_with(['BASIC', 'HRA', 'SPECIAL', 'PF', 'PF_FULL'])
        self.assign(date(2026, 1, 1), '30000')

    def structure_with(self, codes, code='STAFF'):
        structure = PayStructure.objects.create(code=code, name=code.title(), status=PayStructure.STATUS_PUBLISHED)
        for order, item in enumerate(codes):
            PayStructureComponent.objects.create(structure=structure, component_code=item, order=order)
        return structure

    def assign(self, from_date, base, structure=None):
        return EmployeeCompensation.objects.create(
            employee=self.employee, pay_structure=structure or self.structure, annual_ctc=D(base) * 12, base=D(base),
            effective_from=from_date, status=EmployeeCompensation.STATUS_SUBMITTED, submitted_at=timezone.now(),
        )

    def leave_without_pay(self, start, end, days):
        return LeaveRequest.objects.create(employee=self.employee, leave_type='LWP', start_date=start, end_date=end,
                                           total_days=D(days), status=REQ_APPROVED, is_lwp=True)

    def slip(self, start=APR_1, end=APR_30):
        return create_slip(self.employee, start, end, self.admin)

    def line(self, slip, code):
        return slip.lines.get(component_code=code).amount


class FixedTwentySixTests(DivisorTestBase):
    divisor = 'fixed_26'

    def test_a_full_month_is_26_of_26(self):
        slip = self.slip()
        self.assertEqual((slip.total_working_days, slip.payment_days), (D('26'), D('26')))
        self.assertEqual(self.line(slip, 'BASIC'), D('15000'))

    def test_a_31_day_month_is_still_26_of_26(self):
        slip = self.slip(MAR_1, MAR_31)
        self.assertEqual((slip.total_working_days, slip.payment_days), (D('26'), D('26')))
        self.assertEqual(self.line(slip, 'BASIC'), D('15000'))

    def test_each_day_of_leave_without_pay_takes_one_26th_off(self):
        self.leave_without_pay(date(2026, 3, 9), date(2026, 3, 10), 2)
        slip = self.slip(MAR_1, MAR_31)
        self.assertEqual((slip.payment_days, slip.leave_without_pay), (D('24'), D('2')))
        self.assertEqual(self.line(slip, 'BASIC'), D('13846.15'))                # 15000 * 24 / 26, as live payroll counts it
        self.assertEqual(self.line(slip, 'HRA'), D('5538.46'))                   # 40% of that basic

    def test_a_joiner_on_the_16th_is_paid_half_of_26(self):
        self.employee.date_of_joining = date(2026, 4, 16)
        self.employee.save(update_fields=['date_of_joining'])
        slip = self.slip()
        self.assertEqual(slip.payment_days, D('13'))
        self.assertEqual(self.line(slip, 'BASIC'), D('7500'))

    def test_heavy_leave_without_pay_in_a_31_day_month_never_goes_below_zero_days(self):
        # 28 days of leave without pay in a 31-day month on the 26-day basis: 26 - 28 = -2, clamped to 0.
        self.leave_without_pay(date(2026, 3, 1), date(2026, 3, 28), 28)
        slip = self.slip(MAR_1, MAR_31)
        self.assertEqual(slip.payment_days, D('0'))
        self.assertEqual(slip.leave_without_pay, D('28'))
        self.assertEqual(self.line(slip, 'BASIC'), D('0'))                       # a prorated line is zero, not negative
        self.assertEqual(self.line(slip, 'SPECIAL'), D('0'))
        for line in slip.lines.all():
            self.assertGreaterEqual(line.amount, D('0'), line.component_code)
        self.assertGreaterEqual(slip.gross_pay, D('0'))
        self.assertGreaterEqual(slip.net_pay, D('0'))

    def test_the_whole_month_as_leave_without_pay_is_also_zero_days(self):
        self.leave_without_pay(MAR_1, MAR_31, 31)
        slip = self.slip(MAR_1, MAR_31)
        self.assertEqual((slip.payment_days, self.line(slip, 'BASIC')), (D('0'), D('0')))


class OtherDivisorTests(DivisorTestBase):
    def run_with(self, divisor, with_holiday=False):
        self.settings.payment_days_divisor = divisor
        self.settings.save()
        if with_holiday:
            Holiday.objects.get_or_create(name='Fictional holiday', date=date(2026, 4, 14))
        self.leave_without_pay(date(2026, 4, 6), date(2026, 4, 6), 1)
        return self.slip()

    def test_fixed_30(self):
        slip = self.run_with('fixed_30')
        self.assertEqual((slip.total_working_days, slip.payment_days), (D('30'), D('29')))
        self.assertEqual(self.line(slip, 'BASIC'), D('14500'))                    # 15000 * 29 / 30

    def test_calendar_days_counts_holidays_as_days(self):
        slip = self.run_with('calendar_days', with_holiday=True)
        self.assertEqual((slip.total_working_days, slip.payment_days), (D('30'), D('29')))

    def test_calendar_days_minus_holidays_takes_the_holiday_out(self):
        slip = self.run_with('calendar_minus_holidays', with_holiday=True)
        self.assertEqual((slip.total_working_days, slip.payment_days), (D('29'), D('28')))
        self.assertEqual(self.line(slip, 'BASIC'), D('14482.76'))                 # 15000 * 28 / 29

    def test_the_shipped_default_is_fixed_26(self):
        self.assertEqual(PayrollSettings().payment_days_divisor, 'fixed_26')


class MidMonthRevisionTests(DivisorTestBase):
    divisor = 'calendar_minus_holidays'                     # real days, so the figures are easy to follow: 19 + 11 of 30

    def test_revision_on_the_20th_calculates_pf_on_the_combined_basic(self):
        self.assign(date(2026, 4, 20), '36000')
        slip = self.slip()
        self.assertEqual([part['payment_days'] for part in slip.segments], ['19.0000', '11.0000'])
        self.assertEqual(self.line(slip, 'BASIC'), D('16100'))                    # 15000*19/30 + 18000*11/30
        self.assertEqual(self.line(slip, 'PF_FULL'), D('1932'))                   # 12% of the combined basic (the last part alone gave 792)
        self.assertEqual(self.line(slip, 'PF'), D('1800'))                        # ceiling applied to the combined basic
        self.assertEqual(self.line(slip, 'HRA'), D('6440'))

    def test_an_allowance_added_mid_month_is_paid_once_in_full(self):
        richer = self.structure_with(['BASIC', 'HRA', 'SPECIAL', 'CAR', 'PF', 'PF_FULL'], code='STAFF2')
        self.assign(date(2026, 4, 20), '30000', structure=richer)
        slip = self.slip()
        self.assertEqual(self.line(slip, 'CAR'), D('2000'))                       # only the last assignment has it; fixed, so not prorated
        self.assertEqual(self.line(slip, 'BASIC'), D('15000'))

    def test_a_revision_the_other_way_drops_a_fixed_allowance_that_is_no_longer_in_force(self):
        richer = self.structure_with(['BASIC', 'HRA', 'SPECIAL', 'CAR', 'PF', 'PF_FULL'], code='STAFF2')
        EmployeeCompensation.objects.all().delete()
        self.assign(date(2026, 1, 1), '30000', structure=richer)
        self.assign(date(2026, 4, 20), '30000')
        self.assertEqual(self.line(self.slip(), 'CAR'), D('0'))                   # the salary in force at the end of the period has no CAR
