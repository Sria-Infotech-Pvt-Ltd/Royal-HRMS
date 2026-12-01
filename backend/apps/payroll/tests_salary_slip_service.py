"""Salary slips through the database (fictional data, April 2026 = 30 days): every scenario the Phase 2 review asked for."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone

from apps.accounts.factories import make_user
from apps.attendance.models import AttendanceRecord
from apps.hrms.models import DURATION_MORNING, REQ_APPROVED, SEP_APPROVED, Holiday, LeaveRequest, SeparationRequest
from apps.payroll.models import PayrollSettings
from apps.payroll.models_compensation import EmployeeCompensation
from apps.payroll.models_pay_component import PayComponent
from apps.payroll.models_pay_structure import PayStructure, PayStructureComponent
from apps.payroll.models_salary_slip import AdditionalSalary, SalarySlip
from apps.payroll.services_salary_masters import MastersError
from apps.payroll.services_salary_slip import create_slip, submit_slip, cancel_slip

D = Decimal
APR_1, APR_30 = date(2026, 4, 1), date(2026, 4, 30)
EARN, DED = PayComponent.CATEGORY_EARNING, PayComponent.CATEGORY_DEDUCTION


def component(code, category, formula='', prorated=False, **extra):
    return PayComponent.objects.create(code=code, name=code.title(), category=category, calculation_method='formula' if formula else 'fixed',
                                       formula=formula, depends_on_payment_days=prorated, status='published', **extra)


class SlipScenarioTests(TestCase):
    def setUp(self):
        cache.clear()
        self.settings, _ = PayrollSettings.objects.get_or_create()
        self.settings.payroll_based_on = 'leave'
        self.settings.payment_days_divisor = 'calendar_minus_holidays'     # these scenarios were written on real working days
        self.settings.save()
        self.admin = make_user('slip-admin@test.com')
        self.employee = make_user('slip-emp@test.com', employee_id='FX100', full_name='Fictional Person', branch='Hyderabad',
                                  date_of_joining=date(2025, 1, 1))
        component('BASIC', EARN, 'base * 0.5', prorated=True)
        component('HRA', EARN, 'BASIC * 0.4')
        component('SPECIAL', EARN, 'base * 0.3', prorated=True)
        component('PF', DED, 'round(min(BASIC, 15000) * 0.12)')
        component('CTC_STAT', EARN, 'base * 12', is_statistical=True)
        component('PT', DED, '200', condition='branch == "Pune"')
        component('BONUS', EARN)
        self.structure = self.structure_with(['BASIC', 'HRA', 'SPECIAL', 'PF', 'CTC_STAT', 'PT'])
        self.assign(date(2026, 1, 1), '30000')

    def structure_with(self, codes, code='STAFF'):
        structure = PayStructure.objects.create(code=code, name='Staff', status=PayStructure.STATUS_PUBLISHED)
        for order, item in enumerate(codes):
            PayStructureComponent.objects.create(structure=structure, component_code=item, order=order)
        return structure

    def assign(self, from_date, base, structure=None):
        return EmployeeCompensation.objects.create(
            employee=self.employee, pay_structure=structure or self.structure, annual_ctc=D(base) * 12, base=D(base),
            effective_from=from_date, status=EmployeeCompensation.STATUS_SUBMITTED, submitted_at=timezone.now(),
        )

    def slip(self, start=APR_1, end=APR_30):
        return create_slip(self.employee, start, end, self.admin)

    def line(self, slip, code):
        return slip.lines.get(component_code=code).amount

    # ── the full month and the basic rules ──────────────────────────────────
    def test_full_month(self):
        slip = self.slip()
        self.assertEqual((slip.total_working_days, slip.payment_days), (D('30'), D('30')))
        self.assertEqual((self.line(slip, 'BASIC'), self.line(slip, 'HRA'), self.line(slip, 'SPECIAL')), (D('15000'), D('6000'), D('9000')))
        self.assertEqual((slip.gross_pay, slip.total_deduction, slip.net_pay), (D('30000'), D('1800'), D('28200')))
        self.assertTrue(slip.is_shadow)

    def test_statistical_is_excluded_and_conditional_off_is_zero(self):
        slip = self.slip()
        self.assertEqual(self.line(slip, 'CTC_STAT'), D('360000'))   # on the slip, not in gross
        self.assertEqual(self.line(slip, 'PT'), D('0'))              # branch is not Pune
        self.assertEqual(slip.gross_pay, D('30000'))

    # ── who worked how much ────────────────────────────────────────────────
    def test_mid_month_joiner(self):
        self.employee.date_of_joining = date(2026, 4, 16)
        self.employee.save(update_fields=['date_of_joining'])
        slip = self.slip()
        self.assertEqual((slip.total_working_days, slip.payment_days), (D('30'), D('15')))
        self.assertEqual(self.line(slip, 'BASIC'), D('7500'))

    def test_mid_month_leaver(self):
        separation_type = SeparationRequest._meta.get_field('separation_type').choices[0][0]
        SeparationRequest.objects.create(employee=self.employee, separation_type=separation_type, request_date=date(2026, 3, 1),
                                         proposed_last_working_day=date(2026, 4, 10), status=SEP_APPROVED)
        slip = self.slip()
        self.assertEqual(slip.payment_days, D('10'))
        self.assertEqual(self.line(slip, 'BASIC'), D('5000'))

    def test_full_month_leave_without_pay_gives_zero_payment_days(self):
        LeaveRequest.objects.create(employee=self.employee, leave_type='LWP', start_date=APR_1, end_date=APR_30,
                                    total_days=D('30'), status=REQ_APPROVED, is_lwp=True)
        slip = self.slip()
        self.assertEqual((slip.payment_days, slip.leave_without_pay), (D('0'), D('30')))
        self.assertEqual((self.line(slip, 'BASIC'), self.line(slip, 'PF'), slip.gross_pay), (D('0'), D('0'), D('0')))

    def test_half_day_leaves_count_half(self):
        for day in (6, 7):
            LeaveRequest.objects.create(employee=self.employee, leave_type='LWP', start_date=date(2026, 4, day), end_date=date(2026, 4, day),
                                        total_days=D('0.5'), duration=DURATION_MORNING, status=REQ_APPROVED, is_lwp=True)
        slip = self.slip()
        self.assertEqual((slip.payment_days, slip.leave_without_pay), (D('29'), D('1')))
        self.assertEqual(self.line(slip, 'BASIC'), D('14500'))

    def test_holidays_excluded_or_included(self):
        Holiday.objects.create(name='Fictional holiday', date=date(2026, 4, 14))
        excluded = self.slip()
        self.assertEqual((excluded.total_working_days, excluded.payment_days), (D('29'), D('29')))
        self.assertEqual(self.line(excluded, 'BASIC'), D('15000'))   # a full month is still full pay
        self.settings.include_holidays_in_total_working_days = True
        self.settings.save()
        included = self.slip()                                        # recalculates the same draft
        self.assertEqual((included.total_working_days, included.payment_days), (D('30'), D('30')))

    def test_attendance_basis_absent_half_day_and_unmarked_rule(self):
        self.settings.payroll_based_on = 'attendance'
        self.settings.save()
        for day, status in ((2, AttendanceRecord.STATUS_ABSENT), (3, AttendanceRecord.STATUS_ABSENT), (4, AttendanceRecord.STATUS_HALF_DAY)):
            AttendanceRecord.objects.create(employee=self.employee, date=date(2026, 4, day), status=status)
        slip = self.slip()
        self.assertEqual((slip.payment_days, slip.absent_days), (D('27.5'), D('2.5')))   # unmarked days count as present

    # ── salary changes and one-off amounts ─────────────────────────────────
    def test_salary_revision_mid_month_uses_both_assignments(self):
        self.assign(date(2026, 4, 16), '36000')
        slip = self.slip()
        self.assertEqual(len(slip.segments), 2)
        self.assertEqual(self.line(slip, 'BASIC'), D('16500'))        # 15000 * 15/30 + 18000 * 15/30

    def test_additional_salary_add_and_overwrite(self):
        bonus = PayComponent.objects.get(code='BONUS')
        pf = PayComponent.objects.get(code='PF')
        for comp, amount, overwrite in ((bonus, '5000', False), (pf, '1000', True)):
            AdditionalSalary.objects.create(employee=self.employee, component=comp, amount=D(amount), payroll_date=date(2026, 4, 20),
                                            overwrite_existing=overwrite, status=AdditionalSalary.STATUS_SUBMITTED)
        AdditionalSalary.objects.create(employee=self.employee, component=bonus, amount=D('999'), payroll_date=date(2026, 5, 1),
                                        status=AdditionalSalary.STATUS_SUBMITTED)   # next month: not pulled in
        slip = self.slip()
        self.assertEqual((self.line(slip, 'BONUS'), self.line(slip, 'PF')), (D('5000'), D('1000')))
        self.assertEqual((slip.gross_pay, slip.net_pay), (D('35000'), D('34000')))

    def test_net_pay_rounding(self):
        AdditionalSalary.objects.create(employee=self.employee, component=PayComponent.objects.get(code='BONUS'), amount=D('0.60'),
                                        payroll_date=APR_30, status=AdditionalSalary.STATUS_SUBMITTED)
        slip = self.slip()
        self.assertEqual((slip.net_pay, slip.rounded_total), (D('28200.60'), D('28201')))
        self.assertTrue(slip.net_pay_in_words.startswith('Rupees Twenty Eight Thousand Two Hundred One'))

    # ── refusals ───────────────────────────────────────────────────────────
    def test_one_slip_per_employee_per_period(self):
        first = self.slip()
        self.assertEqual(self.slip().pk, first.pk)                     # same period again = recalculate the draft
        with self.assertRaisesMessage(MastersError, 'already has a draft slip'):
            self.slip(date(2026, 4, 15), date(2026, 5, 14))
        submit_slip(first, self.admin)
        with self.assertRaisesMessage(MastersError, 'already has a submitted slip'):
            self.slip()
        cancel_slip(first, self.admin)
        self.assertNotEqual(self.slip().pk, first.pk)                  # after cancelling, a new slip can be made
        self.assertEqual(SalarySlip.objects.filter(employee=self.employee).exclude(status='cancelled').count(), 1)

    def test_a_formula_failure_names_employee_component_and_formula(self):
        component('PERDAY', EARN, 'base / (payment_days - 30)')
        self.structure = self.structure_with(['BASIC', 'PERDAY'], code='BROKEN')
        self.assign(date(2026, 2, 1), '30000', structure=self.structure)
        with self.assertRaises(MastersError) as caught:
            self.slip()
        self.assertEqual(caught.exception.problems, ['FX100: Perday (PERDAY) formula "base / (payment_days - 30)" - It divides by zero.'])

    def test_no_assignment_is_a_clear_error(self):
        EmployeeCompensation.objects.update(status=EmployeeCompensation.STATUS_CANCELLED)
        with self.assertRaisesMessage(MastersError, 'no submitted salary structure assignment'):
            self.slip()
