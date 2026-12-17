"""
Payroll Step 1 (no migrations):
  1. Gross Earnings includes additions / arrears, counted once on every path.
  2. Gross Earnings - Total Deductions = Net Pay, to the paisa.
  3. A negative Net Pay blocks dispatch (finalisation), salary-transfer confirmation and Mark as Paid.
  4/6. Payroll-day breakdown under the branch's Salary Days Basis (calendar / fixed 30 / working days),
       shown in the Run, the register and the payslip documents.
Test database only; fixtures are invented (see tests_client_payroll_parity).
"""
from __future__ import annotations

import datetime
from datetime import date
from decimal import Decimal

from django.urls import reverse

from apps.accounts.models import EmployeeProfile
from apps.payroll.models import (
    BranchPayrollConfig, EmployeePayslip, PayrollAdjustment, PayrollCycle, SalaryTransferBatch,
)
from apps.payroll.tests_client_payroll_parity import IT_GRADE, INT_GRADE_B, NOV, OCT, SEP, ParityFixture
from apps.payroll.views.cycles import component_gross, payslip_day_breakdown, process_payroll_cycle
from apps.payroll.views.ecr import register_columns

D = Decimal


def _reconciles(test, p):
    test.assertEqual(p.net_pay, p.gross_earnings - p.total_deductions)
    for f in ('gross_earnings', 'total_deductions', 'net_pay', 'lop_deduction', 'pf_employee', 'esi_employee'):
        value = getattr(p, f)
        test.assertEqual(value, value.quantize(D('0.01')), f)


class GrossIncludesAdditionsTests(ParityFixture):

    def test_additions_and_arrears_are_counted_once_in_gross_on_every_path(self):
        e = self.it_employee('S1-ADD')
        self.attendance(e, *NOV)
        self.adjust(e, NOV[0], PayrollAdjustment.ADDITION, 'Travel Allowance', 500)
        self.adjust(e, NOV[0], PayrollAdjustment.ARREAR, 'Salary arrear', 1000)
        self.adjust(e, NOV[0], PayrollAdjustment.DEDUCTION, 'Uniform', 300)
        cycle = self.process(NOV, self.it_branch)
        p = self.slip(cycle, e)
        components = component_gross(p)
        self.assertEqual(components, sum(IT_GRADE.values(), D('0')))           # monthly structure unchanged
        self.assertEqual(p.adjustments_earning, D('1500.00'))
        self.assertEqual(p.gross_earnings, components + D('1500'))
        self.assertEqual(p.adjustments_deduction, D('300.00'))
        _reconciles(self, p)
        net_processed = p.net_pay

        # Reimbursement step: recompute_payslip_totals — additions stay in gross once, net moves by the reimbursement only.
        resp = self.api.patch(reverse('payslip-reimb-bonus', args=[p.pk]), {'reimbursements': '200'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        p.refresh_from_db()
        self.assertEqual(p.gross_earnings, components + D('1500') + D('200'))
        self.assertEqual(p.net_pay, net_processed + D('200'))
        _reconciles(self, p)

        # Recompute keeps the reimbursement, same totals.
        process_payroll_cycle(PayrollCycle.objects.get(pk=cycle.pk))
        p.refresh_from_db()
        self.assertEqual((p.gross_earnings, p.net_pay), (components + D('1700'), net_processed + D('200')))
        _reconciles(self, p)

    def test_fractional_lop_still_reconciles_to_the_paisa(self):
        # 26,667 over 31 calendar days: a per-day rate with more than two decimals.
        BranchPayrollConfig.objects.filter(branch=self.it_branch).update(
            salary_days_basis=BranchPayrollConfig.SALARY_DAYS_CALENDAR)
        e = self.it_employee('S1-PAISE')
        self.attendance(e, *OCT, statuses=self.statuses(date(2026, 10, 6), date(2026, 10, 7)))
        cycle = self.process(OCT, self.it_branch)
        p = self.slip(cycle, e)
        self.assertEqual(p.lop_days, D('2'))
        self.assertEqual(p.lop_deduction, D('1720.45'))                         # 26667 / 31 * 2 = 1720.4516…
        _reconciles(self, p)

    def test_lop_edit_keeps_totals_reconciled(self):
        e = self.it_employee('S1-LOPEDIT')
        self.attendance(e, *NOV)
        cycle = self.process(NOV, self.it_branch)
        p = self.slip(cycle, e)
        # LOP is changed in Payroll Days (Phase 2) and applied by Recompute.
        resp = self.api.put(reverse('payroll-days-detail', args=[cycle.pk, e.pk]),
                            {'lop_days': '1', 'reason': 'Test: LOP days entered by HR'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        PayrollCycle.objects.filter(pk=cycle.pk).update(status=PayrollCycle.STATUS_ATTENDANCE_APPROVED)   # approvals reset: re-approved
        cycle.refresh_from_db()
        process_payroll_cycle(cycle)
        p.refresh_from_db()
        self.assertEqual(p.lop_deduction, D('1066.68'))
        _reconciles(self, p)


class NegativeNetGateTests(ParityFixture):

    def setUp(self):
        super().setUp()
        self.e = self.it_employee('S1-NEG')
        absent = {d: 'absent' for d in (NOV[0] + datetime.timedelta(days=i) for i in range(30)) if d.weekday() != 6}
        self.attendance(self.e, *NOV, statuses=absent)
        self.cycle = self.period(*NOV, branch=self.it_branch)
        self.result = process_payroll_cycle(self.cycle)
        self.p = self.slip(self.cycle, self.e)

    def assertBlocked(self, resp):
        self.assertEqual(resp.status_code, 400, resp.data)
        self.assertIn('negative Net Pay', resp.data['message'])
        self.assertEqual(resp.data['data']['negative_net'], ['S1-NEG (S1-NEG)'])

    def test_processing_reports_negative_net(self):
        self.assertLess(self.p.net_pay, 0)
        _reconciles(self, self.p)
        self.assertEqual(self.result['negative_net'], ['S1-NEG (S1-NEG)'])

    def test_dispatch_is_refused(self):
        self.assertBlocked(self.api.post(reverse('payslip-dispatch', kwargs={'cycle_pk': self.cycle.pk})))
        self.cycle.refresh_from_db()
        self.assertEqual(self.cycle.status, PayrollCycle.STATUS_PAYSLIPS_GENERATED)
        self.assertEqual(self.slip(self.cycle, self.e).status, EmployeePayslip.STATUS_DRAFT)

    def test_salary_transfer_confirmation_is_refused(self):
        EmployeeProfile.objects.update_or_create(user=self.e, defaults={
            'account_number': '999900000001', 'ifsc_code': 'TEST0000001', 'account_holder_name': 'x', 'bank_name': 'Test'})
        PayrollCycle.objects.filter(pk=self.cycle.pk).update(status=PayrollCycle.STATUS_QUERY_WINDOW_OPEN)
        EmployeePayslip.objects.filter(cycle=self.cycle).update(status=EmployeePayslip.STATUS_ACKNOWLEDGED)
        self.assertBlocked(self.api.post(reverse('salary-transfer-confirm', kwargs={'cycle_pk': self.cycle.pk})))
        self.assertFalse(SalaryTransferBatch.objects.filter(
            cycle=self.cycle, status=SalaryTransferBatch.STATUS_CONFIRMED).exists())

    def test_mark_as_paid_is_refused(self):
        PayrollCycle.objects.filter(pk=self.cycle.pk).update(status=PayrollCycle.STATUS_QUERY_WINDOW_OPEN)
        self.assertBlocked(self.api.post(reverse('payroll-mark-paid', kwargs={'pk': self.cycle.pk})))
        self.cycle.refresh_from_db()
        self.assertEqual(self.cycle.status, PayrollCycle.STATUS_QUERY_WINDOW_OPEN)

    def test_correcting_the_payslip_clears_the_gate(self):
        # An addition covering the deductions, then Recompute.
        PayrollAdjustment.objects.create(employee=self.e, month=NOV[0], type=PayrollAdjustment.ADDITION,
                                         label='Correction', amount=D('5000'))
        result = process_payroll_cycle(PayrollCycle.objects.get(pk=self.cycle.pk))
        self.assertEqual(result['negative_net'], [])
        from apps.payroll.services_payslip_checks import payment_blocker
        self.assertIsNone(payment_blocker(PayrollCycle.objects.get(pk=self.cycle.pk)))


class DayBreakdownTests(ParityFixture):

    def paid_days_in_register(self, cycle, p):
        col = next(c for c in register_columns([p]) if c[1] == 'Paid Days')
        return col[3](p)

    def test_calendar_basis_mid_month_joiner(self):
        BranchPayrollConfig.objects.filter(branch=self.it_branch).update(
            salary_days_basis=BranchPayrollConfig.SALARY_DAYS_CALENDAR)
        e = self.it_employee('S1-CAL', doj=date(2026, 11, 11))
        self.attendance(e, date(2026, 11, 11), NOV[1], statuses=self.statuses(date(2026, 11, 12), date(2026, 11, 13)))
        cycle = self.process(NOV, self.it_branch)
        p = self.slip(cycle, e)
        d = payslip_day_breakdown(p)
        self.assertEqual((d['salary_days_basis'], d['salary_days'], d['not_employed_days'], d['eligible_days'],
                          d['lop_days'], d['paid_days']),
                         ('calendar_days', '30', '10', '20', '2', '18'))
        att = d['attendance']
        self.assertEqual((att['present'], att['absent'], att['weekly_off'], att['no_record']), (15, 2, 3, 0))
        self.assertEqual(self.paid_days_in_register(cycle, p), D('18'))
        # Served to the Run / payslip screens.
        api = self.api.get(reverse('payslip-detail', args=[p.pk])).data['data']
        self.assertEqual(api['day_breakdown']['paid_days'], '18')

    def test_fixed_30_basis(self):
        e = self.int_employee('S1-F30', comps=INT_GRADE_B, esi=False)
        self.attendance(e, *SEP, statuses=self.statuses(date(2026, 9, 9)))
        cycle = self.process(SEP, self.int_branch)
        d = payslip_day_breakdown(self.slip(cycle, e))
        self.assertEqual((d['salary_days'], d['eligible_days'], d['lop_days'], d['paid_days']), ('30', '30', '1', '29'))

    def test_working_days_basis_and_paid_leave(self):
        e = self.it_employee('S1-WRK')
        self.attendance(e, *NOV, statuses={date(2026, 11, 3): 'absent', date(2026, 11, 2): 'on_leave'})
        self.leave(e, date(2026, 11, 2), date(2026, 11, 2), leave_type='casual')
        cycle = self.process(NOV, self.it_branch)
        d = payslip_day_breakdown(self.slip(cycle, e))
        self.assertEqual((d['salary_days_basis'], d['salary_days'], d['paid_days']), ('working_days', '25', '24'))
        self.assertEqual((d['attendance']['on_leave'], d['attendance']['paid_leave']), (1, '1'))

    def test_lop_recorded_not_deducted_keeps_paid_days(self):
        BranchPayrollConfig.objects.filter(branch=self.int_branch).update(lop_deduction_enabled=False)
        e = self.int_employee('S1-NOLOP', comps=INT_GRADE_B, esi=False)
        self.attendance(e, *SEP, statuses=self.statuses(date(2026, 9, 9)))
        cycle = self.process(SEP, self.int_branch)
        d = payslip_day_breakdown(self.slip(cycle, e))
        self.assertEqual((d['lop_days'], d['lop_deducted'], d['paid_days']), ('1', False, '30'))

    def test_older_payslip_without_saved_details_falls_back(self):
        e = self.it_employee('S1-OLD')
        self.attendance(e, *NOV, statuses=self.statuses(date(2026, 11, 3)))
        cycle = self.process(NOV, self.it_branch)
        EmployeePayslip.objects.filter(cycle=cycle).update(identity_snapshot={})
        p = self.slip(cycle, e)
        d = payslip_day_breakdown(p)
        self.assertEqual((d['salary_days_basis'], d['salary_days'], d['paid_days'], d['attendance']),
                         ('working_days', '25', '24', None))
        self.assertEqual(self.paid_days_in_register(cycle, p), D('24'))
