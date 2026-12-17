"""
Payroll Phase 2 (test database only, invented figures):
  * Payroll Days — manual LOP / pay days override and Excel import (persistence through
    Recompute, approval reset, audit, locks, branch scope, self-edit block, gap coverage).
  * Component-wise earned salary (Earned = Monthly x Pay Days / Month Calculation Days) with
    branch rounding, next to the unchanged default gross-based LOP deduction.
  * Monthly Gross / Earned Gross / Earned CTC / Final Payable, register and transfer reconciliation.
"""
from __future__ import annotations

import datetime
import io
from datetime import date
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

import openpyxl
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog, EmployeeProfile
from apps.attendance.models import AttendanceRecord
from apps.payroll import services_attendance_gate as gate
from apps.payroll import tests_salary_components as _existing
from apps.payroll.models import (
    BranchPayrollConfig, EmployeePayslip, EmployeeSalaryComponent, PayrollCycle, PayrollDaysOverride,
    SalaryTransferBatch, SalaryTransferItem,
)
from apps.payroll.services_payslip_checks import payment_blocker
from apps.payroll.tests_client_payroll_parity import INT_GRADE_A, INT_GRADE_B, IT_GRADE, NOV, OCT, SEP, ParityFixture
from apps.payroll.views.cycles import (
    PRORATION_LABEL, payslip_amount_payable, payslip_day_breakdown, process_payroll_cycle,
)
from apps.payroll.views.ecr import register_columns

D = Decimal
CENT = D('0.01')
FEB = (date(2026, 2, 1), date(2026, 2, 28))
REASON = 'NCP as per client attendance sheet'


def earned(monthly, pay, month, rounding='none'):
    value = D(monthly) * D(str(pay)) / D(str(month))
    if rounding == 'nearest':
        return value.quantize(D('1'), ROUND_HALF_UP).quantize(CENT)
    if rounding == 'up':
        return value.quantize(D('1'), ROUND_CEILING).quantize(CENT)
    return value.quantize(CENT, ROUND_HALF_UP)


class Phase2Fixture(ParityFixture):
    separate = _existing.LopAndProrationRulesTests.separate

    def component_wise(self, branch, rounding=BranchPayrollConfig.ROUND_NONE, **extra):
        BranchPayrollConfig.objects.filter(branch=branch).update(
            proration_method=BranchPayrollConfig.PRORATION_COMPONENT, earned_rounding=rounding, **extra)

    def reconciles(self, p):
        self.assertEqual(p.net_pay, p.gross_earnings - p.total_deductions)
        self.assertEqual(p.final_payable, p.net_pay)
        self.assertEqual(p.earned_ctc, p.earned_gross + p.pf_employer + p.esi_employer + p.lwf_employer)
        self.assertEqual(p.earned_gross, sum((D(r['earned']) for r in p.earned_components), D('0')))
        self.assertEqual(p.monthly_gross, sum((D(r['monthly']) for r in p.earned_components), D('0')))

    def earned_of(self, p):
        return {r['name']: D(r['earned']) for r in p.earned_components}

    def days_url(self, cycle, emp=None):
        return reverse('payroll-days-detail', args=[cycle.pk, emp.pk]) if emp else reverse('payroll-days', args=[cycle.pk])


# ── Earned salary ────────────────────────────────────────────────────────────

class GrossBasedDefaultTests(Phase2Fixture):
    """Existing branches (gross-based LOP, the default): amounts unchanged; earned amounts are reference only."""

    def test_default_branch_keeps_the_lop_line_and_shows_reference_earned_amounts(self):
        e = self.it_employee('P2-GROSS')
        self.attendance(e, *NOV, statuses=self.statuses(date(2026, 11, 3), date(2026, 11, 4), date(2026, 11, 5)))
        p = self.slip(self.process(NOV, self.it_branch), e)
        self.assertEqual((p.lop_days, p.lop_deduction), (D('3'), D('3200.04')))       # 26667 / 25 x 3, as before
        self.assertEqual(p.gross_earnings, D('26667.00'))
        self.assertEqual(p.net_pay, D('26667.00') - D('3200.04') - D('1680.00') - D('200.00'))
        self.assertEqual(p.earned_gross, D('26667.00') - D('3200.04'))
        self.assertEqual(p.monthly_gross, D('26667.00'))
        self.reconciles(p)

    def test_older_payslips_fall_back_to_net_pay_but_a_saved_zero_stays_zero(self):
        e = self.it_employee('P2-FALLBACK')
        self.attendance(e, *NOV)
        p = self.slip(self.process(NOV, self.it_branch), e)
        p.final_payable = None
        self.assertEqual(payslip_amount_payable(p), p.net_pay)
        p.final_payable = D('0')
        self.assertEqual(payslip_amount_payable(p), D('0'))


class ComponentWiseEarnedTests(Phase2Fixture):

    def test_internal_fixed_30_nearest_rupee(self):
        self.component_wise(self.int_branch, BranchPayrollConfig.ROUND_NEAREST)
        e = self.int_employee('P2-INT', comps=INT_GRADE_A)
        self.attendance(e, *SEP, statuses=self.statuses(date(2026, 9, 9)))
        p = self.slip(self.process(SEP, self.int_branch), e)
        self.assertEqual(self.earned_of(p), {k: earned(v, 29, 30, 'nearest') for k, v in INT_GRADE_A.items()})
        self.assertEqual(p.earned_gross, D('29000.00'))                     # 14500 + 8700 + 1208 + 4592
        self.assertEqual((p.lop_days, p.lop_deduction), (D('1'), D('0.00')))  # LOP shown, not deducted again
        self.assertNotIn(PRORATION_LABEL, p.other_deductions)
        self.assertEqual(p.gross_earnings, D('29000.00'))
        self.assertEqual(p.net_pay, D('28800.00'))                          # 29000 - PT 200
        self.assertEqual((p.basic, p.hra), (D('15000.00'), D('9000.00')))    # monthly components preserved
        self.reconciles(p)

    def test_it_working_days_round_up_keeps_statutory_on_existing_basis(self):
        self.component_wise(self.it_branch, BranchPayrollConfig.ROUND_UP)
        e = self.it_employee('P2-IT')
        self.attendance(e, *NOV, statuses=self.statuses(date(2026, 11, 3), date(2026, 11, 4), date(2026, 11, 5)))
        p = self.slip(self.process(NOV, self.it_branch), e)
        self.assertEqual(self.earned_of(p), {k: earned(v, 22, 25, 'up') for k, v in IT_GRADE.items()})
        self.assertEqual(p.earned_gross, D('23467.00'))                     # 12320 + 7040 + 3080 + 1027
        # Statutory unchanged pending consultant approval: PF on the full monthly Basic.
        self.assertEqual((p.pf_employee, p.pf_employer, p.pt_deduction), (D('1680.00'), D('1820.00'), D('200.00')))
        self.assertEqual(p.net_pay, D('23467.00') - D('1680.00') - D('200.00'))
        self.reconciles(p)

    def test_calendar_basis_mid_month_joiner_october(self):
        BranchPayrollConfig.objects.filter(branch=self.it_branch).update(
            salary_days_basis=BranchPayrollConfig.SALARY_DAYS_CALENDAR)
        self.component_wise(self.it_branch)
        e = self.it_employee('P2-CAL', doj=date(2026, 10, 11))
        self.attendance(e, date(2026, 10, 11), OCT[1], statuses=self.statuses(date(2026, 10, 12), date(2026, 10, 13)))
        p = self.slip(self.process(OCT, self.it_branch), e)
        self.assertEqual(self.earned_of(p), {k: earned(v, 19, 31) for k, v in IT_GRADE.items()})   # 31 - 10 - 2
        self.assertEqual((p.lop_deduction, p.other_deductions.get(PRORATION_LABEL)), (D('0.00'), None))
        self.reconciles(p)

    def test_february_calendar_month(self):
        BranchPayrollConfig.objects.filter(branch=self.int_branch).update(
            salary_days_basis=BranchPayrollConfig.SALARY_DAYS_CALENDAR)
        self.component_wise(self.int_branch, BranchPayrollConfig.ROUND_NEAREST)
        e = self.int_employee('P2-FEB', comps=INT_GRADE_A)
        self.attendance(e, *FEB, statuses=self.statuses(date(2026, 2, 10)))
        p = self.slip(self.process(FEB, self.int_branch), e)
        self.assertEqual(self.earned_of(p), {k: earned(v, 27, 28, 'nearest') for k, v in INT_GRADE_A.items()})
        self.reconciles(p)

    def test_half_day_and_multiple_lop_days(self):
        self.component_wise(self.it_branch)
        e = self.it_employee('P2-HALF')
        self.attendance(e, *NOV, statuses={date(2026, 11, 3): 'half_day', date(2026, 11, 4): 'absent',
                                           date(2026, 11, 5): 'absent'})
        p = self.slip(self.process(NOV, self.it_branch), e)
        self.assertEqual(p.lop_days, D('2.5'))
        self.assertEqual(self.earned_of(p), {k: earned(v, D('22.5'), 25) for k, v in IT_GRADE.items()})
        self.reconciles(p)

    def test_separation_mid_month(self):
        self.component_wise(self.int_branch, BranchPayrollConfig.ROUND_NEAREST)
        e = self.int_employee('P2-SEP', comps=INT_GRADE_A)
        self.attendance(e, SEP[0], date(2026, 9, 20))
        self.separate(e, date(2026, 9, 20))
        p = self.slip(self.process(SEP, self.int_branch), e)
        self.assertEqual(self.earned_of(p), {k: earned(v, 20, 30, 'nearest') for k, v in INT_GRADE_A.items()})
        self.assertNotIn(PRORATION_LABEL, p.other_deductions)
        self.reconciles(p)

    def test_full_month_absence_earns_nothing_and_is_blocked(self):
        self.component_wise(self.it_branch)
        e = self.it_employee('P2-ABS')
        absent = {d: 'absent' for d in (NOV[0] + datetime.timedelta(days=i) for i in range(30)) if d.weekday() != 6}
        self.attendance(e, *NOV, statuses=absent)
        cycle = self.process(NOV, self.it_branch)
        p = self.slip(cycle, e)
        self.assertEqual((p.earned_gross, p.gross_earnings), (D('0.00'), D('0.00')))
        self.assertLess(p.net_pay, 0)                     # PF / PT unchanged (consultant) → negative, blocked
        self.assertIsNotNone(payment_blocker(cycle))
        self.reconciles(p)

    def test_non_proratable_component_is_paid_in_full(self):
        self.component_wise(self.it_branch)
        e = self.it_employee('P2-NOPRO')
        EmployeeSalaryComponent.objects.filter(salary_config__employee=e, name='Performance Allowance').update(prorate=False)
        self.attendance(e, *NOV, statuses=self.statuses(date(2026, 11, 3), date(2026, 11, 4), date(2026, 11, 5)))
        p = self.slip(self.process(NOV, self.it_branch), e)
        got = self.earned_of(p)
        self.assertEqual(got['Performance Allowance'], D('3500.00'))
        self.assertEqual(got['Basic'], earned(14000, 22, 25))
        self.reconciles(p)

    def test_full_attendance_earns_the_monthly_amounts(self):
        self.component_wise(self.it_branch, BranchPayrollConfig.ROUND_UP)
        e = self.it_employee('P2-FULL')
        self.attendance(e, *NOV)
        p = self.slip(self.process(NOV, self.it_branch), e)
        self.assertEqual(self.earned_of(p), {k: v.quantize(CENT) for k, v in IT_GRADE.items()})
        self.assertEqual(p.earned_gross, p.monthly_gross)
        self.reconciles(p)

    def test_lop_not_deducted_setting_pays_eligible_days(self):
        self.component_wise(self.int_branch, BranchPayrollConfig.ROUND_NEAREST, lop_deduction_enabled=False)
        e = self.int_employee('P2-NOLOP', comps=INT_GRADE_A)
        self.attendance(e, *SEP, statuses=self.statuses(date(2026, 9, 9)))
        p = self.slip(self.process(SEP, self.int_branch), e)
        self.assertEqual(p.earned_gross, D('30000.00'))
        self.reconciles(p)

    def test_additions_reimbursement_and_recompute(self):
        self.component_wise(self.int_branch, BranchPayrollConfig.ROUND_NEAREST)
        e = self.int_employee('P2-ADD', comps=INT_GRADE_A)
        self.attendance(e, *SEP, statuses=self.statuses(date(2026, 9, 9)))
        self.adjust(e, SEP[0], 'addition', 'Extra Work Pay', 350)
        cycle = self.process(SEP, self.int_branch)
        p = self.slip(cycle, e)
        self.assertEqual(p.gross_earnings, D('29350.00'))
        self.assertEqual(p.earned_ctc, D('29000.00'))                       # additions shown separately
        resp = self.api.patch(reverse('payslip-reimb-bonus', args=[p.pk]), {'reimbursements': '200'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        p.refresh_from_db()
        self.assertEqual((p.gross_earnings, p.final_payable), (D('29550.00'), D('29350.00')))
        self.assertEqual(p.earned_ctc, D('29000.00'))                       # reimbursements kept separate
        process_payroll_cycle(PayrollCycle.objects.get(pk=cycle.pk))
        p.refresh_from_db()
        self.assertEqual((p.gross_earnings, p.net_pay), (D('29550.00'), D('29350.00')))

    def test_changing_the_method_asks_for_recompute(self):
        e = self.int_employee('P2-CHG', comps=INT_GRADE_A)
        self.attendance(e, *SEP)
        cycle = self.process(SEP, self.int_branch)
        self.component_wise(self.int_branch, BranchPayrollConfig.ROUND_NEAREST)
        issues = self.api.get(reverse('payroll-cycle-eligible-employees', args=[cycle.pk])).data['data']['salary_issues']
        self.assertIn('days_basis_changed', {i['reason'] for i in issues})

    def test_register_payslip_and_transfer_reconcile(self):
        self.component_wise(self.int_branch, BranchPayrollConfig.ROUND_NEAREST)
        e = self.int_employee('P2-REC', comps=INT_GRADE_A)
        self.attendance(e, *SEP, statuses=self.statuses(date(2026, 9, 9)))
        cycle = self.process(SEP, self.int_branch)
        p = self.slip(cycle, e)
        cols = {(c[0], c[1]): c[3] for c in register_columns([p])}
        got = [cols[k](p) for k in (('Earnings', 'Basic'), ('Earned (for pay days)', 'Basic'),
                                    ('Earned (for pay days)', 'Earned Gross'), ('CTC', 'Earned CTC'),
                                    ('Net', 'Final Payable'))]
        self.assertEqual(got, [D('15000.00'), D('14500.00'), D('29000.00'), D('29000.00'), D('28800.00')])
        api = self.api.get(reverse('payslip-detail', args=[p.pk])).data['data']
        self.assertEqual((api['earned_gross'], api['amount_payable'], api['proration_method']),
                         ('29000.00', '28800.00', 'component_earned'))
        EmployeeProfile.objects.update_or_create(user=e, defaults={
            'account_number': '999900000001', 'ifsc_code': 'TEST0000001', 'account_holder_name': 'x', 'bank_name': 'T'})
        PayrollCycle.objects.filter(pk=cycle.pk).update(status=PayrollCycle.STATUS_QUERY_WINDOW_OPEN)
        EmployeePayslip.objects.filter(cycle=cycle).update(status=EmployeePayslip.STATUS_ACKNOWLEDGED)
        resp = self.api.post(reverse('salary-transfer-confirm', kwargs={'cycle_pk': cycle.pk}))
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(SalaryTransferItem.objects.get(batch__cycle=cycle).amount, D('28800.00'))


# ── Payroll Days override ────────────────────────────────────────────────────

class PayrollDaysOverrideTests(Phase2Fixture):

    def setUp(self):
        super().setUp()
        self.e = self.it_employee('P2-OVR')
        self.attendance(self.e, *NOV, statuses=self.statuses(date(2026, 11, 3), date(2026, 11, 4), date(2026, 11, 5)))
        self.cycle = self.period(*NOV, branch=self.it_branch, status=PayrollCycle.STATUS_ATTENDANCE_PENDING)

    def put(self, emp=None, **body):
        return self.api.put(self.days_url(self.cycle, emp or self.e), {'reason': REASON, **body}, format='json')

    def approve_and_process(self):
        PayrollCycle.objects.filter(pk=self.cycle.pk).update(status=PayrollCycle.STATUS_ATTENDANCE_APPROVED)
        process_payroll_cycle(PayrollCycle.objects.get(pk=self.cycle.pk))
        return self.slip(self.cycle, self.e)

    def test_lop_override_replaces_the_attendance_lop_and_survives_recompute(self):
        records = AttendanceRecord.objects.filter(employee=self.e).count()
        resp = self.put(lop_days='1')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertFalse(resp.data['data']['approvals_reset'])            # nothing approved yet
        p = self.approve_and_process()
        self.assertEqual((p.lop_days, p.lop_deduction), (D('1'), D('1066.68')))   # not 3 + 1
        self.assertEqual((p.identity_snapshot['lop_source'], p.identity_snapshot['attendance_lop_total']),
                         ('manual', '3'))
        process_payroll_cycle(PayrollCycle.objects.get(pk=self.cycle.pk))      # Recompute
        p.refresh_from_db()
        self.assertEqual(p.lop_days, D('1'))
        self.assertEqual(AttendanceRecord.objects.filter(employee=self.e).count(), records)   # attendance untouched

    def test_pay_days_entry(self):
        self.assertEqual(self.put(pay_days='24.5').status_code, 200)
        self.assertEqual(self.approve_and_process().lop_days, D('0.5'))            # 25 eligible - 24.5

    def test_reset_returns_to_the_attendance_calculation_and_is_audited(self):
        self.put(lop_days='1')
        resp = self.api.delete(self.days_url(self.cycle, self.e), {'reason': 'Client corrected the sheet'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(self.approve_and_process().lop_days, D('3'))
        actions = list(AuditLog.objects.filter(object_id=str(self.cycle.pk), action__startswith='payroll_days_override')
                       .order_by('created_at').values_list('action', 'changes'))
        self.assertEqual([a for a, _ in actions], ['payroll_days_override_set', 'payroll_days_override_reset'])
        self.assertEqual((actions[0][1]['old'], actions[0][1]['new']['lop_days'], actions[0][1]['attendance_lop_days']),
                         (None, '1', '3'))
        self.assertEqual(actions[1][1]['old']['lop_days'], '1')

    def test_validation(self):
        for body, text in (({'lop_days': '0.3'}, 'half days'), ({'lop_days': '-1'}, 'negative'),
                           ({'lop_days': '26'}, 'exceed the eligible'), ({'pay_days': '30'}, 'exceed the eligible'),
                           ({'lop_days': '1', 'pay_days': '2'}, 'one of them'), ({}, 'one of them')):
            resp = self.put(**body)
            self.assertEqual(resp.status_code, 400, body)
            self.assertIn(text, resp.data['message'])
        resp = self.api.put(self.days_url(self.cycle, self.e), {'lop_days': '1', 'reason': 'short'}, format='json')
        self.assertIn('reason', resp.data['message'])
        self.assertFalse(PayrollDaysOverride.objects.exists())

    def test_change_after_processing_resets_approvals_once(self):
        self.approve_and_process()
        resp = self.put(lop_days='1')
        self.assertTrue(resp.data['data']['approvals_reset'])
        self.cycle.refresh_from_db()
        self.assertEqual(self.cycle.status, PayrollCycle.STATUS_ATTENDANCE_PENDING)
        self.assertTrue(AuditLog.objects.filter(object_id=str(self.cycle.pk), action=gate.ACTION_INVALIDATED,
                                                changes__reason='payroll_days_changed').exists())
        self.assertFalse(self.put(lop_days='1').data['data']['changed'])           # same value again: no-op

    def test_locked_once_sent_or_transfer_exists_or_paid(self):
        p = self.approve_and_process()
        EmployeePayslip.objects.filter(pk=p.pk).update(status=EmployeePayslip.STATUS_SENT)
        self.assertEqual(self.put(lop_days='1').status_code, 409)
        EmployeePayslip.objects.filter(pk=p.pk).update(status=EmployeePayslip.STATUS_DRAFT)
        SalaryTransferBatch.objects.create(cycle=self.cycle)
        self.assertEqual(self.put(lop_days='1').status_code, 409)
        SalaryTransferBatch.objects.filter(cycle=self.cycle).delete()
        PayrollCycle.objects.filter(pk=self.cycle.pk).update(status=PayrollCycle.STATUS_PAID)
        self.assertEqual(self.put(lop_days='1').status_code, 409)
        self.assertFalse(PayrollDaysOverride.objects.exists())

    def test_branch_scope_and_self_edit(self):
        # HR of the IT branch only: the Internal branch's run is not theirs.
        role = make_role('p2_branch_hr', permission_codenames=['payroll.view', 'payroll.edit'])
        branch_hr = make_user('p2.branchhr@parity.test', role=role, employee_id='P2-BHR', full_name='P2-BHR',
                              branch=self.it_branch.branch_name)
        other = self.period(*SEP, branch=self.int_branch, status=PayrollCycle.STATUS_ATTENDANCE_PENDING)
        api = APIClient()
        _existing._login(api, branch_hr.email)
        self.assertEqual(api.put(self.days_url(other, self.e), {'lop_days': '1', 'reason': REASON},
                                 format='json').status_code, 404)
        # The HR user is also a salaried employee of the run: no editing their own days.
        self.assign(self.hr, ctc='300000', effective='2026-01-01')
        self.attendance(self.hr, *NOV)
        resp = self.put(emp=self.hr, lop_days='0')
        self.assertEqual(resp.status_code, 403, resp.data)
        # No payroll.edit → refused.
        viewer = make_user('p2.viewer@parity.test', role=make_role('p2_viewer', permission_codenames=['payroll.view']),
                           employee_id='P2-VW', branch=self.it_branch.branch_name)
        api2 = APIClient()
        _existing._login(api2, viewer.email)
        self.assertEqual(api2.put(self.days_url(self.cycle, self.e), {'lop_days': '1', 'reason': REASON},
                                  format='json').status_code, 403)

    def test_override_covers_missing_attendance_gap(self):
        gap = self.it_employee('P2-GAP')
        self.attendance(gap, *NOV, skip=(date(2026, 11, 10), date(2026, 11, 11)))
        self.assertIn(str(gap.id), {g['employee_uuid'] for g in gate.snapshot(self.cycle)['gaps']})
        self.assertEqual(self.put(emp=gap, lop_days='2').status_code, 200)
        self.assertNotIn(str(gap.id), {g['employee_uuid'] for g in gate.snapshot(self.cycle)['gaps']})

    def test_list_shows_calculated_and_override_values(self):
        self.put(pay_days='22')
        rows = {r['employee_id']: r for r in self.api.get(self.days_url(self.cycle)).data['data']['results']}
        r = rows['P2-OVR']
        self.assertEqual((r['eligible_days'], r['attendance_lop_days'], r['payroll_lop_days'], r['pay_days'], r['source']),
                         ('25', '3', '3', '22', 'manual'))

    def test_processing_skips_an_override_that_no_longer_fits(self):
        self.put(pay_days='25')
        PayrollDaysOverride.objects.filter(employee=self.e).update(entered_value=D('26'))   # e.g. eligible days shrank
        PayrollCycle.objects.filter(pk=self.cycle.pk).update(status=PayrollCycle.STATUS_ATTENDANCE_APPROVED)
        result = process_payroll_cycle(PayrollCycle.objects.get(pk=self.cycle.pk))
        self.assertTrue(any('P2-OVR' in s and 'payroll days override' in s for s in result['skipped']))

    def test_reimbursement_endpoint_no_longer_changes_lop(self):
        p = self.approve_and_process()
        resp = self.api.patch(reverse('payslip-reimb-bonus', args=[p.pk]), {'lop_days': '1'}, format='json')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('Payroll Days', resp.data['message'])


class PayrollDaysImportTests(Phase2Fixture):

    def setUp(self):
        super().setUp()
        self.a, self.b = self.it_employee('P2-IMA'), self.it_employee('P2-IMB')
        for e in (self.a, self.b):
            self.attendance(e, *NOV)
        self.cycle = self.period(*NOV, branch=self.it_branch)            # attendance approved

    def upload(self, rows, dry_run, reason=REASON):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(['Employee Code', 'LOP Days', 'Pay Days', 'Reason'])
        for r in rows:
            ws.append(r)
        buf = io.BytesIO()
        wb.save(buf)
        f = SimpleUploadedFile('days.xlsx', buf.getvalue(),
                               content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        return self.api.post(reverse('payroll-days-import', args=[self.cycle.pk]),
                             {'file': f, 'dry_run': 'true' if dry_run else 'false', 'reason': reason}, format='multipart')

    def test_preview_saves_nothing_and_one_bad_row_blocks_the_file(self):
        resp = self.upload([['P2-IMA', '2', '', ''], ['P2-IMB', '', '30', '']], dry_run=True)
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data['data']['summary'], {'ready': 1, 'no_change': 0, 'error': 1})
        self.assertEqual(self.upload([['P2-IMA', '2', '', ''], ['P2-IMB', '', '30', '']], dry_run=False).status_code, 400)
        self.assertFalse(PayrollDaysOverride.objects.exists())

    def test_confirm_saves_all_rows_and_resets_approvals_once(self):
        resp = self.upload([['P2-IMA', '2', '', 'NCP'], ['P2-IMB', '', '24', ''], ['P2-UNKNOWN', '', '', '']], dry_run=True)
        self.assertEqual(resp.data['data']['summary']['error'], 1)          # unknown code
        resp = self.upload([['P2-IMA', '2', '', 'NCP'], ['P2-IMB', '', '24', '']], dry_run=False)
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(resp.data['data']['imported'], 2)
        self.assertTrue(resp.data['data']['approvals_reset'])
        self.assertEqual(AuditLog.objects.filter(object_id=str(self.cycle.pk), action=gate.ACTION_INVALIDATED).count(), 1)
        self.assertEqual({o.employee.employee_id: (o.lop_days, o.source) for o in PayrollDaysOverride.objects.all()},
                         {'P2-IMA': (D('2'), 'import'), 'P2-IMB': (D('1'), 'import')})

    def test_template_lists_the_run(self):
        resp = self.api.get(reverse('payroll-days-template', args=[self.cycle.pk]))
        self.assertEqual(resp.status_code, 200)
        ws = openpyxl.load_workbook(io.BytesIO(resp.content)).active
        codes = {row[0] for row in ws.iter_rows(min_row=2, values_only=True)}
        self.assertTrue({'P2-IMA', 'P2-IMB'} <= codes)


# ── Final verification (Phase 2 review) ──────────────────────────────────────

LOW_GRADE = {'Basic': D('12000'), 'HRA': D('3000')}        # 15,000: PF and ESI both apply (invented)


class FinalVerificationTests(Phase2Fixture):
    """Statutory export consistency, Earned CTC composition, backward compatibility and Final
    Payable. Statutory rules are NOT changed: differences are recorded (printed and, with
    PAYROLL_VERIFY_REPORT_DIR set, written to statutory_consistency.csv) for the consultant."""

    FINDINGS: list = []

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        import csv
        import os
        folder = os.environ.get('PAYROLL_VERIFY_REPORT_DIR')
        if folder and cls.FINDINGS:
            os.makedirs(folder, exist_ok=True)
            with open(os.path.join(folder, 'statutory_consistency.csv'), 'w', newline='', encoding='utf-8') as f:
                w = csv.DictWriter(f, fieldnames=list(cls.FINDINGS[0]))
                w.writeheader()
                w.writerows(cls.FINDINGS)

    def record(self, mode, check, payslip_value, export_value, note):
        same = D(str(payslip_value)) == D(str(export_value))
        self.FINDINGS.append({'Mode': mode, 'Check': check, 'Payroll value': payslip_value,
                              'Export value': export_value, 'Consistent': 'Yes' if same else 'No', 'Note': note})

    def exports(self, cycle):
        from apps.payroll.models import PayrollSettings
        from apps.payroll.views.ecr import _compute_ecr_rows
        from apps.payroll.views.esic import _compute_esic_rows
        return _compute_ecr_rows(cycle, PayrollSettings.objects.first()), _compute_esic_rows(cycle)

    def statutory_case(self, mode):
        if mode == 'component':
            self.component_wise(self.it_branch, BranchPayrollConfig.ROUND_UP)
        e = self.it_employee(f'P2-STAT-{mode}', comps=LOW_GRADE)
        self.attendance(e, *NOV, statuses=self.statuses(date(2026, 11, 3), date(2026, 11, 4), date(2026, 11, 5)))
        self.adjust(e, NOV[0], 'addition', 'Extra Work Pay', 500)
        cycle = self.process(NOV, self.it_branch)
        p = self.slip(cycle, e)
        (ecr,), (esic,) = self.exports(cycle)
        # Must hold: the exports carry the payslip's own contributions and LOP (no re-derivation).
        self.assertEqual(D(ecr['epf_contribution']), p.pf_employee.quantize(D('1'), ROUND_HALF_UP))
        self.assertEqual(ecr['ncp_days'], int(p.lop_days))
        self.assertEqual((esic['esi_employee'], esic['esi_employer']), (int(p.esi_employee), int(p.esi_employer)))
        self.assertEqual(p.pf_employee, (p.pf_wage_base * D('0.12')).quantize(CENT))
        # Recorded for the consultant: the wage bases behind each figure.
        earned_basic = self.earned_of(p)['Basic'] if p.earned_components else p.basic
        self.record(mode, 'ECR EPF = 12% of PF wage base', (p.pf_wage_base * D('0.12')).quantize(D('1')),
                    ecr['epf_contribution'], 'PF wage base = monthly Basic (capped); unchanged')
        self.record(mode, 'ECR Basic wages vs earned Basic', earned_basic.quantize(D('1')), ecr['basic_wages'],
                    'ECR reports the monthly Basic; PF is also on the monthly Basic')
        self.record(mode, 'ECR Gross wages vs earned gross (no additions)', (p.earned_gross or 0).quantize(D('1')),
                    ecr['gross_wages'], 'ECR gross = payslip Gross Earnings incl. additions')
        self.record(mode, 'ECR NCP days = payroll LOP days', int(p.lop_days), ecr['ncp_days'],
                    'Follows Payroll Days entries')
        esi_base = (p.esi_employer / D('0.0325')).quantize(D('1'))
        self.record(mode, 'ESIC wages vs ESI contribution base', esi_base, esic['earn_basic'],
                    'Contribution on monthly component gross; ESIC wages = Gross Earnings - LOP deduction')
        self.record(mode, 'ESIC days paid vs payslip paid days',
                    D(str(payslip_day_breakdown(p)['paid_days'])).quantize(D('1')), esic['days_paid'],
                    'ESIC days = working days - LOP (whole days)')
        return p, ecr, esic

    def test_statutory_exports_gross_based(self):
        p, ecr, esic = self.statutory_case('gross')
        self.assertEqual(ecr['basic_wages'], 12000)
        self.assertEqual(esic['earn_basic'], int(p.gross_earnings - p.lop_deduction))

    def test_statutory_exports_component_wise(self):
        p, ecr, esic = self.statutory_case('component')
        self.assertEqual(p.earned_gross, D('13200.00'))                      # 10560 + 2640 (22 / 25)
        self.assertEqual(ecr['gross_wages'], 13700)                          # + 500 addition
        self.assertEqual(ecr['basic_wages'], 12000)                          # monthly, not earned 10560
        self.assertEqual(esic['earn_basic'], 13700)
        self.assertEqual(p.esi_employer, D('487.50'))                        # 3.25% of 15,000 monthly

    def test_earned_ctc_has_the_salary_bonus_once_and_no_one_time_amounts(self):
        self.component_wise(self.it_branch, BranchPayrollConfig.ROUND_UP)
        e = self.it_employee('P2-CTC')
        self.attendance(e, *NOV)
        self.adjust(e, NOV[0], 'arrear', 'Arrear', 700)
        cycle = self.process(NOV, self.it_branch)
        p = self.slip(cycle, e)
        self.assertEqual(self.earned_of(p)['Bonus'], D('1167.00'))           # configured salary bonus component
        self.assertEqual(p.earned_ctc, D('26667.00') + p.pf_employer)        # components once + employer PF
        resp = self.api.patch(reverse('payslip-reimb-bonus', args=[p.pk]),
                              {'bonus': '1000', 'reimbursements': '300'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        p.refresh_from_db()
        self.assertEqual(p.gross_earnings, D('26667.00') + 700 + 1000 + 300)
        self.assertEqual(p.earned_ctc, D('26667.00') + p.pf_employer)        # arrear / one-time bonus / reimb. excluded
        self.reconciles(p)

    def test_existing_gross_branch_and_older_payslips_keep_working(self):
        e = self.it_employee('P2-OLD')
        self.attendance(e, *NOV, statuses=self.statuses(date(2026, 11, 3)))
        cycle = self.process(NOV, self.it_branch)
        p = self.slip(cycle, e)
        self.assertEqual((p.lop_deduction, p.gross_earnings), (D('1066.68'), D('26667.00')))   # unchanged method
        # A payslip from before Phase 2: none of the new values saved.
        snap = {k: v for k, v in p.identity_snapshot.items()
                if k not in ('proration_method', 'earned_rounding', 'lop_source', 'attendance_lop_total')}
        EmployeePayslip.objects.filter(pk=p.pk).update(
            earned_components=[], monthly_gross=None, earned_gross=None, earned_ctc=None, final_payable=None,
            identity_snapshot=snap)
        p.refresh_from_db()
        data = self.api.get(reverse('payslip-detail', args=[p.pk])).data['data']
        self.assertEqual((data['amount_payable'], data['proration_method'], data['final_payable']),
                         (str(p.net_pay), 'gross_lop', None))
        cols = {(c[0], c[1]): c[3] for c in register_columns([p])}
        self.assertEqual(cols[('Net', 'Final Payable')](p), p.net_pay)
        self.assertIsNone(cols[('CTC', 'Earned CTC')](p))
        self.assertEqual(cols[('Earnings', 'Monthly Gross (components)')](p), D('26667.00'))
        self.assertNotIn(('Earned (for pay days)', 'Basic'), cols)
        self.assertEqual(self.api.get(reverse('payroll-cycle-register', args=[cycle.pk])).status_code, 200)
        self.assertEqual(self.api.get(reverse('payslip-pdf', args=[p.pk])).status_code, 200)

    def test_bank_transfer_pays_final_payable_with_fallback(self):
        a, b = self.it_employee('P2-PAY-A'), self.it_employee('P2-PAY-B')
        for e in (a, b):
            self.attendance(e, *NOV)
        cycle = self.process(NOV, self.it_branch)
        EmployeePayslip.objects.filter(cycle=cycle, employee=b).update(final_payable=None)   # historical payslip
        PayrollCycle.objects.filter(pk=cycle.pk).update(status=PayrollCycle.STATUS_QUERY_WINDOW_OPEN)
        paid = self.confirm_transfer(cycle, [a, b])
        self.assertEqual(paid[a.pk], self.slip(cycle, a).final_payable)
        self.assertEqual(paid[b.pk], self.slip(cycle, b).net_pay)
        self.assertEqual(payslip_amount_payable(self.slip(cycle, b)), self.slip(cycle, b).net_pay)
