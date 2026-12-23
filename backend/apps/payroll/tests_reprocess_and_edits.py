"""
Payroll Phase 1 fixes (no calculation-policy change):
1. Re-processing a cycle keeps the reimbursements / bonus HR entered in the
   wizard (it used to reset them to 0 while keeping the bonus breakdown).
2. Editing LOP on a draft payslip charges LOP on the salary components only
   (not on a bonus already added to gross) and re-evaluates the employee ESI
   share, the only statutory figure that depends on LOP days.
3. Re-processing never duplicates payslips or adjustments.
"""
from __future__ import annotations

from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from apps.payroll.models import EmployeePayslip, PayrollAdjustment, PayrollSettings, StatutoryConfig
from apps.payroll.tests_salary_components import SalaryFixtureMixin
from apps.payroll.views.cycles import process_payroll_cycle

D = Decimal
CENT = D('0.01')


class Fixture(SalaryFixtureMixin, TestCase):
    def setUp(self):
        self.make_fixtures()
        PayrollSettings.objects.get_or_create(defaults={'enable_bonuses': True, 'enable_reimbursements': True})

    def run_cycle(self, ctc='600000'):
        self.assertEqual(self.assign(self.emp_a, ctc=ctc).status_code, 201)
        cycle = self.cycle(1)
        process_payroll_cycle(cycle)
        return cycle

    def set_lop(self, cycle, employee, days):
        """Phase 2: LOP entered in Payroll Days (approvals reset → re-approved), then Recompute."""
        from apps.payroll.models import PayrollCycle
        resp = self.api.put(reverse('payroll-days-detail', args=[cycle.pk, employee.pk]),
                            {'lop_days': str(days), 'reason': 'Test: LOP days entered by HR'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        PayrollCycle.objects.filter(pk=cycle.pk).update(status=PayrollCycle.STATUS_ATTENDANCE_APPROVED)
        cycle.refresh_from_db()
        process_payroll_cycle(cycle)

    def edit(self, payslip, body):
        return self.api.patch(reverse('payslip-reimb-bonus', kwargs={'pk': payslip.pk}), body, format='json')

    def components(self, p):
        return p.basic + p.hra + p.special_allowance + sum((D(str(v)) for v in p.other_earnings.values()), D('0'))


class ReprocessKeepsWizardEntriesTests(Fixture):
    def test_bonus_and_reimbursements_survive_reprocessing(self):
        cycle = self.run_cycle()
        slip = self.payslip(cycle, self.emp_a)
        resp = self.edit(slip, {'reimbursements': '1000', 'bonus_breakdown': [{'type': 'Annual', 'amount': '5000'}]})
        self.assertEqual(resp.status_code, 200, resp.data)
        before = self.payslip(cycle, self.emp_a)

        cycle.refresh_from_db()
        process_payroll_cycle(cycle)
        after = self.payslip(cycle, self.emp_a)

        self.assertEqual((after.reimbursements, after.bonus), (D('1000.00'), D('5000.00')))
        self.assertEqual(after.bonus_breakdown, [{'type': 'Annual', 'amount': '5000'}])
        self.assertEqual(after.net_pay, before.net_pay)
        self.assertEqual(after.gross_earnings, before.gross_earnings)
        self.assertEqual(after.net_pay, after.gross_earnings - after.total_deductions)

    def test_reprocess_without_entries_is_unchanged(self):
        cycle = self.run_cycle()
        before = self.payslip(cycle, self.emp_a)
        cycle.refresh_from_db()
        process_payroll_cycle(cycle)
        after = self.payslip(cycle, self.emp_a)
        for field in ('gross_earnings', 'total_deductions', 'net_pay', 'pf_employee', 'esi_employee', 'pt_deduction'):
            self.assertEqual(getattr(after, field), getattr(before, field), field)
        self.assertEqual((after.bonus, after.reimbursements), (D('0'), D('0')))


class NoDuplicatesTests(Fixture):
    def test_reprocessing_twice_keeps_one_payslip_and_applies_adjustment_once(self):
        self.assertEqual(self.assign(self.emp_a).status_code, 201)
        cycle = self.cycle(1)
        PayrollAdjustment.objects.create(employee=self.emp_a, month=cycle.cycle_start, type='addition',
                                         label='Arrear', amount=D('750'))
        for _ in range(3):
            process_payroll_cycle(cycle)
            cycle.refresh_from_db()
        self.assertEqual(EmployeePayslip.objects.filter(cycle=cycle, employee=self.emp_a).count(), 1)
        self.assertEqual(PayrollAdjustment.objects.filter(employee=self.emp_a).count(), 1)
        self.assertEqual(self.payslip(cycle, self.emp_a).adjustments_earning, D('750.00'))


class LopEditTests(Fixture):
    def test_lop_is_charged_on_components_not_on_bonus(self):
        cycle = self.run_cycle()
        slip = self.payslip(cycle, self.emp_a)
        self.assertEqual(self.edit(slip, {'bonus': '10000'}).status_code, 200)
        self.set_lop(cycle, self.emp_a, 2)
        p = self.payslip(cycle, self.emp_a)
        expected = (self.components(p) / p.total_working_days * 2).quantize(CENT)
        self.assertEqual(p.lop_deduction, expected)
        self.assertEqual(p.net_pay, p.gross_earnings - p.total_deductions)

    def test_lop_does_not_push_an_exempt_employee_into_paying_esi(self):
        # Gross ≈ 16,667 a month ≈ 550-650 a day: under a 1,000/day threshold the
        # employee is exempt. The average daily wage is wages earned ÷ days paid,
        # which LOP does not change — it used to be gross ÷ (working days − LOP),
        # so 16 LOP days made the employee "earn" over 1,000 a day and pay ESI.
        StatutoryConfig.objects.filter(state=self.state).update(esi_daily_wage_exemption_threshold=D('1000'))
        cycle = self.run_cycle(ctc='200000')
        slip = self.payslip(cycle, self.emp_a)
        self.assertGreater(slip.esi_employer, 0)
        self.assertEqual(slip.esi_employee, D('0'))

        self.set_lop(cycle, self.emp_a, 16)
        p = self.payslip(cycle, self.emp_a)
        self.assertGreater(p.esi_employer, 0)
        self.assertEqual(p.esi_employee, D('0'))
        self.assertEqual(p.net_pay, p.gross_earnings - p.total_deductions)

    def test_employee_above_the_daily_wage_threshold_pays_esi_with_or_without_lop(self):
        StatutoryConfig.objects.filter(state=self.state).update(esi_daily_wage_exemption_threshold=D('176'))
        cycle = self.run_cycle(ctc='200000')
        statutory = StatutoryConfig.objects.get(state=self.state)
        for lop in (None, 16):
            if lop:
                self.set_lop(cycle, self.emp_a, lop)
            p = self.payslip(cycle, self.emp_a)
            self.assertEqual(p.esi_employee, (self.components(p) * statutory.esi_employee_rate / 100).quantize(CENT))
            self.assertEqual(p.net_pay, p.gross_earnings - p.total_deductions)

    def test_low_earner_with_few_working_days_is_exempt(self):
        # The reported case: ~1,100 a month (about 37 a day) with 3 working days
        # recorded and 0.5 LOP — 1,100 ÷ 2.5 = 440 a day used to charge ESI.
        from apps.payroll.views.cycles import esi_employee_share
        statutory = StatutoryConfig.objects.get(state=self.state)
        statutory.esi_daily_wage_exemption_threshold = D('176')
        slip = EmployeePayslip(basic=D('0'), hra=D('0'), special_allowance=D('0'),
                               other_earnings={'Incentive': '500', 'Conveyance': '600'},
                               total_working_days=3, lop_days=D('0.5'), esi_employer=D('35.75'),
                               identity_snapshot={'salary_days_basis': 'calendar_days', 'salary_days': 30})
        self.assertEqual(esi_employee_share(slip, statutory), D('0'))

    def test_pt_follows_the_earned_gross_not_the_monthly_rate(self):
        # Wage register: =IF(earned gross > 12,000, 200, 0). 15,000 a month is charged;
        # with 10 LOP days the salary earned falls under 12,000 and PT is 0.
        StatutoryConfig.objects.filter(state=self.state).update(pt_applicable=True, pt_slabs=[
            {'min': 0, 'max': 11999, 'amount': 0}, {'min': 12000, 'max': None, 'amount': 200}])
        cycle = self.run_cycle(ctc='180000')
        p = self.payslip(cycle, self.emp_a)
        self.assertGreaterEqual(p.earned_gross, D('12000'))
        self.assertEqual(p.pt_deduction, D('200'))

        self.set_lop(cycle, self.emp_a, 10)
        p = self.payslip(cycle, self.emp_a)
        self.assertGreaterEqual(self.components(p), D('12000'))      # the monthly rate is still over 12,000
        self.assertLess(p.earned_gross, D('12000'))
        self.assertEqual(p.pt_deduction, D('0'))
        self.assertEqual(p.net_pay, p.gross_earnings - p.total_deductions)

    def test_pt_on_the_monthly_gross_when_the_state_says_so(self):
        # Statutory config "PT calculated on: Monthly gross": the slab is looked up on the full
        # monthly gross, so LOP does not move an employee into a lower PT slab.
        StatutoryConfig.objects.filter(state=self.state).update(
            pt_applicable=True, pt_wages_on=StatutoryConfig.PT_ON_MONTHLY,
            pt_slabs=[{'min': 0, 'max': 11999, 'amount': 0}, {'min': 12000, 'max': None, 'amount': 200}])
        cycle = self.run_cycle(ctc='180000')
        self.set_lop(cycle, self.emp_a, 10)
        p = self.payslip(cycle, self.emp_a)
        self.assertLess(p.earned_gross, D('12000'))                  # earned would be the 0 slab
        self.assertEqual(p.pt_deduction, D('200'))                   # monthly gross is over 12,000
        self.assertEqual(p.net_pay, p.gross_earnings - p.total_deductions)

    def test_pf_pt_lwf_unchanged_by_lop_edit(self):
        cycle = self.run_cycle()
        slip = self.payslip(cycle, self.emp_a)
        self.set_lop(cycle, self.emp_a, 3)
        p = self.payslip(cycle, self.emp_a)
        self.assertEqual((p.pf_employee, p.pt_deduction, p.lwf_employee),
                         (slip.pf_employee, slip.pt_deduction, slip.lwf_employee))
