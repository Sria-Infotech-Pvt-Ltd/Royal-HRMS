"""
Mid-month salary revision (increment effective inside the payroll month): each
revision is paid for its own days, as the wage register does
(old salary / month days x days before the increment + new salary / month days x
days from it). Fixture structure: Basic 40% of CTC, HRA 50% of Basic, Special
Allowance 5,000 fixed.
"""
from __future__ import annotations

import datetime
from decimal import Decimal

from django.test import TestCase

from apps.payroll.models import EmployeePayslip, EmployeeSalaryConfig
from apps.payroll.services_salary_components import revision_segments
from apps.payroll.tests_salary_components import SalaryFixtureMixin
from apps.payroll.views.cycles import payslip_day_breakdown, process_payroll_cycle

D = Decimal


class MidMonthRevisionTests(SalaryFixtureMixin, TestCase):
    def setUp(self):
        self.make_fixtures()
        # 300,000 a year: Basic 10,000 + HRA 5,000 + SA 5,000 = 20,000 a month.
        self.assertEqual(self.assign(self.emp_a, ctc='300000', effective='2026-01-01').status_code, 201)

    def increment(self, effective, ctc='360000'):
        # 360,000 a year: Basic 12,000 + HRA 6,000 + SA 5,000 = 23,000 a month.
        resp = self.assign(self.emp_a, ctc=ctc, effective=effective)
        self.assertEqual(resp.status_code, 201, getattr(resp, 'data', None))

    def process(self, month):
        cycle = self.cycle(month)
        process_payroll_cycle(cycle)
        return EmployeePayslip.objects.get(cycle=cycle, employee=self.emp_a)

    def test_increment_from_the_16th_pays_each_salary_for_its_own_days(self):
        self.increment('2026-11-16')
        p = self.process(11)                                     # November: 30 days, 15 + 15
        self.assertEqual((p.basic, p.hra, p.special_allowance), (D('11000.00'), D('5500.00'), D('5000.00')))
        self.assertEqual(p.monthly_gross, D('21500.00'))     # 20,000 x 15/30 + 23,000 x 15/30
        self.assertEqual(p.gross_earnings, D('21500.00'))
        self.assertEqual(p.net_pay, p.gross_earnings - p.total_deductions)
        self.assertEqual(p.annual_ctc, D('360000'))         # the revision in force at the month end, as before
        split = payslip_day_breakdown(p)['salary_split']
        self.assertEqual([(s['from'], s['to'], s['days'], s['monthly_gross']) for s in split],
                         [('2026-11-01', '2026-11-15', 15, '20000.00'), ('2026-11-16', '2026-11-30', 15, '23000.00')])

    def test_pt_is_on_the_combined_salary(self):
        # Slab: 200 above 15,000. Neither half alone is over 15,000; the month (21,500) is.
        self.increment('2026-11-16')
        self.assertEqual(self.process(11).pt_deduction, D('200.00'))

    def test_months_before_and_after_are_unchanged(self):
        self.increment('2026-11-16')
        october, december = self.process(10), self.process(12)
        self.assertEqual((october.monthly_gross, december.monthly_gross), (D('20000.00'), D('23000.00')))
        for p in (october, december):
            self.assertIsNone(payslip_day_breakdown(p)['salary_split'])

    def test_increment_from_the_first_is_not_split(self):
        self.increment('2026-11-01')
        p = self.process(11)
        self.assertEqual(p.monthly_gross, D('23000.00'))
        self.assertIsNone(payslip_day_breakdown(p)['salary_split'])

    def test_a_corrected_revision_replaces_the_one_it_corrects(self):
        # Two saves on the 16th: the later one replaces the earlier; still one split, old + latest.
        self.increment('2026-11-16', ctc='330000')
        self.increment('2026-11-16', ctc='360000')
        p = self.process(11)
        self.assertEqual(p.monthly_gross, D('21500.00'))

    def test_first_salary_starting_mid_month_is_not_split(self):
        # A salary that starts inside the month with no earlier one: unchanged, the
        # whole month on it (days before joining are handled as not employed).
        self.assertEqual(self.assign(self.emp_b, ctc='360000', effective='2026-11-16').status_code, 201)
        cycle = self.cycle(11)
        process_payroll_cycle(cycle)
        p = EmployeePayslip.objects.get(cycle=cycle, employee=self.emp_b)
        self.assertEqual(p.monthly_gross, D('23000.00'))
        self.assertIsNone(payslip_day_breakdown(p)['salary_split'])
        revisions = list(EmployeeSalaryConfig.objects.filter(employee=self.emp_b))
        nov = (datetime.date(2026, 11, 1), datetime.date(2026, 11, 30))
        self.assertEqual([(c.pk, a, b) for c, a, b in revision_segments(revisions, *nov)], [(revisions[0].pk, *nov)])

    def test_segments(self):
        revisions = list(EmployeeSalaryConfig.objects.filter(employee=self.emp_a).order_by('created_at'))
        nov = (datetime.date(2026, 11, 1), datetime.date(2026, 11, 30))
        self.assertEqual([(c.pk, a, b) for c, a, b in revision_segments(revisions, *nov)],
                         [(revisions[0].pk, *nov)])
        self.increment('2026-11-10')
        revisions = list(EmployeeSalaryConfig.objects.filter(employee=self.emp_a).order_by('created_at'))
        self.assertEqual([(a.day, b.day) for _c, a, b in revision_segments(revisions, *nov)], [(1, 9), (10, 30)])
