"""
PF on earned wages (branch option, monthly by default), PF rounding, and Performance
Allowance withholding / release (branch option, off by default). Test database only;
the sample grade is the one approved for review (Basic 15,000 / HRA 1,892 / PA 3,242 /
Bonus 1,250; 25 calculation days, 22 pay days, 3 LOP).
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog
from apps.payroll import services_pa_withholding as pa_ledger
from apps.payroll.models import (
    BranchPayrollConfig as BPC, EmployeePayslip, EmployeeSalaryComponent, EmployeeSalaryConfig, PayrollAdjustment,
    PayrollCycle, SalaryComponent,
)
from apps.payroll.serializers import EmployeePayslipSerializer
from apps.payroll.tests_client_payroll_parity import NOV, OCT
from apps.payroll.tests_salary_components import FIXED, _login, _row
from apps.payroll.tests_scheduled_days import ScheduledDaysFixture
from apps.payroll.views.cycles import payslip_amount_payable, process_payroll_cycle
from apps.payroll.views.ecr import build_payslip_pdf

D = Decimal
DEC = (date(2026, 12, 1), date(2026, 12, 31))
JAN = (date(2027, 1, 1), date(2027, 1, 31))
GRADE = {'Basic': D('15000'), 'HRA': D('1892'), 'Performance Allowance': D('3242'), 'Bonus': D('1250')}
SATURDAYS = (date(2026, 11, 7), date(2026, 11, 14), date(2026, 11, 21))   # working days (Sunday-only weekly off)
PA = SalaryComponent.ROLE_PERFORMANCE_ALLOWANCE


class PfPaFixture(ScheduledDaysFixture):

    def hyd(self, **extra):
        """Scheduled days, component-wise, round up; PF on earned wages, rounded up; PA withheld."""
        self.scheduled()
        BPC.objects.filter(branch=self.it_branch).update(**{
            'pf_wages_on': BPC.PF_WAGES_EARNED, 'pf_rounding': BPC.ROUND_UP,
            'withhold_performance_allowance': True, **extra})

    def emp(self, ref, comps=GRADE, pa_role=True, **kw):
        e = self.employee(ref, self.it_branch, comps, **kw)
        if pa_role:   # HR's per-employee revision mapping: Other -> Performance Allowance
            EmployeeSalaryComponent.objects.filter(salary_config__employee=e, name='Performance Allowance').update(role=PA)
        return e

    def go(self, span, *employees, absent=()):
        for e in employees:
            self.attendance(e, *span, statuses=self.statuses(*absent))
        return self.process(span, self.it_branch)

    def again(self, cycle):
        PayrollCycle.objects.filter(pk=cycle.pk).update(status=PayrollCycle.STATUS_ATTENDANCE_APPROVED)
        return process_payroll_cycle(PayrollCycle.objects.get(pk=cycle.pk))

    def finalise(self, cycle):
        PayrollCycle.objects.filter(pk=cycle.pk).update(status=PayrollCycle.STATUS_QUERY_WINDOW_OPEN)

    def release(self, e, month, amount, api=None):
        return (api or self.api).post(reverse('payroll-adjustment-list'), {
            'employee': str(e.pk), 'month': month, 'type': PayrollAdjustment.PA_RELEASE,
            'label': 'Performance Allowance release', 'amount': str(amount)}, format='json')


class SampleEmployeeTests(PfPaFixture):

    def test_expected_scenario(self):
        self.hyd()
        e = self.emp('PA-SAMPLE')
        cycle = self.go(NOV, e, absent=SATURDAYS)
        p = self.slip(cycle, e)
        self.assertEqual(self.days(p), (D('25'), D('0'), D('25'), D('22')))
        self.assertEqual(self.earned_of(p), {'Basic': D('13200'), 'HRA': D('1665'), 'Performance Allowance': D('2853'),
                                             'Bonus': D('1100')})
        self.assertEqual(p.earned_gross, D('18818.00'))
        self.assertEqual((p.pf_wage_base, p.pf_employee, p.pf_employer), (D('13200.00'), D('1584.00'), D('1716.00')))
        self.assertEqual(p.pf_employee + p.pf_employer, D('3300.00'))                    # Total PF
        self.assertEqual((p.pt_deduction, p.total_deductions), (D('200.00'), D('1784.00')))
        self.assertEqual((p.net_pay, p.earned_ctc), (D('17034.00'), D('20534.00')))
        self.assertEqual((p.pa_withheld, p.pa_released, p.final_payable), (D('2853.00'), D('0.00'), D('14181.00')))
        self.assertEqual((p.lop_deduction, p.gross_earnings), (D('0.00'), D('18818.00')))  # LOP inside earned only
        snap = p.identity_snapshot
        self.assertEqual((snap['pf_wages_on'], snap['pf_rounding'], snap['pa_withholding']), ('earned', 'up', True))
        self.assertEqual((snap['pa_outstanding_before'], snap['pa_outstanding_after']), ('0.00', '2853.00'))

    def test_review_register_transfer_and_payslips_show_net_withheld_and_final(self):
        self.hyd()
        e = self.emp('PA-SHOW')
        cycle = self.go(NOV, e, absent=SATURDAYS)
        p = self.slip(cycle, e)
        data = EmployeePayslipSerializer(p).data
        self.assertEqual((data['net_pay'], data['pa_withheld'], data['final_payable'], data['amount_payable'],
                          data['pa_outstanding']), ('17034.00', '2853.00', '14181.00', '14181.00', '2853.00'))
        reg = self.register_rows(cycle)['PA-SHOW']
        self.assertEqual((D(str(reg['Net Payable'])), D(str(reg['PA Withheld'])), D(str(reg['PA Outstanding'])),
                          D(str(reg['Final Payable']))), (D('17034'), D('2853'), D('2853'), D('14181')))
        self.assertEqual(self.confirm_transfer(cycle, [e])[e.pk], D('14181.00'))          # bank pays Final Payable
        for template in ('standard', 'wage_slip'):
            EmployeePayslip.objects.filter(pk=p.pk).update(template=template)
            self.assertTrue(build_payslip_pdf(EmployeePayslip.objects.get(pk=p.pk)).startswith(b'%PDF'))


class PfOptionTests(PfPaFixture):

    def test_default_branch_keeps_monthly_pf_and_pays_net(self):
        self.scheduled()                                    # no PF / PA options chosen
        e = self.emp('PF-DEFAULT')
        p = self.slip(self.go(NOV, e, absent=SATURDAYS), e)
        self.assertEqual((p.pf_wage_base, p.pf_employee, p.pf_employer), (D('15000.00'), D('1800.00'), D('1950.00')))
        self.assertEqual((p.pa_withheld, p.pa_released), (D('0.00'), D('0.00')))
        self.assertEqual(p.final_payable, p.net_pay)
        self.assertEqual(p.identity_snapshot['pf_wages_on'], 'monthly')

    def test_component_wise_alone_does_not_change_pf(self):
        self.scheduled()
        self.assertEqual(BPC.objects.get(branch=self.it_branch).pf_wages_on, BPC.PF_WAGES_MONTHLY)

    def test_earned_wages_with_gross_based_lop(self):
        self.scheduled(component=False)
        BPC.objects.filter(branch=self.it_branch).update(pf_wages_on=BPC.PF_WAGES_EARNED)
        e = self.emp('PF-GROSS')
        p = self.slip(self.go(NOV, e, absent=SATURDAYS), e)
        basic = self.earned_of(p)['Basic']
        self.assertEqual(p.pf_wage_base, basic)
        self.assertEqual(p.pf_employee, (basic * 12 / 100).quantize(D('0.01')))   # no rounding chosen: to the paisa

    def test_earned_wages_basic_plus_allowances_and_ceiling(self):
        self.hyd(pf_wage_basis=BPC.PF_WAGE_BASIC_PLUS_ALLOWANCES)
        e = self.emp('PF-ALLOW')
        p = self.slip(self.go(NOV, e, absent=SATURDAYS), e)
        self.assertEqual(p.pf_wage_base, D('15000.00'))     # 13200 + 2853 + 1100 = 17153, capped at the ceiling
        f = self.emp('PF-CEIL', comps={'Basic': D('25000'), 'HRA': D('5000')})
        q = self.slip(self.go(NOV, f, absent=SATURDAYS), f)
        self.assertEqual((q.pf_wage_base, q.pf_employee), (D('15000.00'), D('1800.00')))   # earned 22000 > ceiling

    def test_pf_rounding_options(self):
        self.hyd(withhold_performance_allowance=False)
        e = self.emp('PF-ROUND', comps={'Basic': D('15001'), 'HRA': D('1000')})
        self.attendance(e, *NOV, statuses=self.statuses(*SATURDAYS))
        # Earned Basic 15001 x 22 / 25 = 13200.88, rounded up to 13201; PF 12% = 1584.12.
        for rounding, expected in ((BPC.ROUND_UP, D('1585.00')), (BPC.ROUND_DOWN, D('1584.00')),
                                   (BPC.ROUND_NEAREST, D('1584.00')), (BPC.ROUND_NONE, D('1584.12'))):
            BPC.objects.filter(branch=self.it_branch).update(pf_rounding=rounding)
            cycle = self.period(*NOV, branch=self.it_branch)
            process_payroll_cycle(cycle)
            self.assertEqual(self.slip(cycle, e).pf_employee, expected, rounding)
            PayrollCycle.objects.filter(pk=cycle.pk).update(status=PayrollCycle.STATUS_CANCELLED)

    def test_pf_disabled_employee(self):
        self.hyd()
        e = self.emp('PF-OFF', pf=False)
        p = self.slip(self.go(NOV, e, absent=SATURDAYS), e)
        self.assertEqual((p.pf_employee, p.pf_employer), (D('0.00'), D('0.00')))
        self.assertEqual((p.net_pay, p.pa_withheld, p.final_payable), (D('18618.00'), D('2853.00'), D('15765.00')))


class WithholdingTests(PfPaFixture):

    def test_zero_pa_and_zero_lop(self):
        self.hyd()
        no_pa = self.emp('PA-NONE', comps={'Basic': D('15000'), 'HRA': D('1892')})
        full = self.emp('PA-FULL')
        cycle = self.go(NOV, no_pa, full)
        p, q = self.slip(cycle, no_pa), self.slip(cycle, full)
        self.assertEqual((p.pa_withheld, p.final_payable), (D('0.00'), p.net_pay))
        self.assertEqual(q.pa_withheld, D('3242.00'))                                # no LOP: the full PA
        self.assertEqual(q.final_payable, q.net_pay - D('3242.00'))

    def test_other_role_is_never_withheld(self):
        self.hyd()
        e = self.emp('PA-OTHER', pa_role=False)            # same name, role Other: not identified by name
        p = self.slip(self.go(NOV, e, absent=SATURDAYS), e)
        self.assertEqual((p.pa_withheld, p.final_payable), (D('0.00'), p.net_pay))

    def test_full_lop_and_never_a_negative_payable(self):
        self.hyd()
        e = self.emp('PA-ZERO')
        cycle = self.period(*NOV, branch=self.it_branch, status=PayrollCycle.STATUS_ATTENDANCE_PENDING)
        self.attendance(e, *NOV)
        resp = self.api.put(self.days_url(cycle, e), {'lop_days': '25', 'reason': 'Full LOP test'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.again(cycle)
        p = self.slip(cycle, e)
        self.assertEqual((p.earned_gross, p.pa_withheld), (D('0.00'), D('0.00')))
        f = self.emp('PA-CAP')
        self.adjust(f, NOV[0], PayrollAdjustment.DEDUCTION, 'Advance', D('17000'))
        q = self.slip(self.go(NOV, f, absent=SATURDAYS), f)
        self.assertEqual(q.net_pay, D('34.00'))                                      # 17034 - 17000
        self.assertEqual((q.pa_withheld, q.final_payable), (D('34.00'), D('0.00')))   # limited to what is payable

    def test_salary_revision_mapping_from_november(self):
        self.hyd()
        e = self.emp('PA-REV', pa_role=False)              # revision from 1 Jan: Other Allowance role Other
        ctc = EmployeeSalaryConfig.objects.get(employee=e, is_active=True).annual_ctc
        rows = [_row('Basic', FIXED, 15000, 'basic', order=1), _row('HRA', FIXED, 1892, 'hra', order=2),
                _row('Performance Allowance', FIXED, 3242, PA, order=3), _row('Bonus', FIXED, 1250, 'other', order=4)]
        resp = self.assign(e, ctc=str(ctc), effective='2026-11-01', components=rows)
        self.assertEqual(resp.status_code, 201, resp.data)
        new = EmployeeSalaryConfig.objects.filter(employee=e).order_by('-effective_from').first()
        self.assertEqual((new.annual_ctc, new.effective_from), (ctc, date(2026, 11, 1)))   # CTC preserved
        self.assertEqual(EmployeeSalaryConfig.objects.filter(employee=e).count(), 2)       # history kept
        oct_slip = self.slip(self.go(OCT, e), e)
        nov_slip = self.slip(self.go(NOV, e, absent=SATURDAYS), e)
        self.assertEqual(oct_slip.pa_withheld, D('0.00'))                                 # old revision: role Other
        self.assertEqual((nov_slip.pa_withheld, nov_slip.final_payable), (D('2853.00'), D('14181.00')))
        self.assertIn({'name': 'Performance Allowance', 'role': PA}, [
            {'name': r['name'], 'role': r['role']} for r in nov_slip.earned_components])   # kept in the snapshot


class LedgerTests(PfPaFixture):

    def test_recompute_partial_release_and_duplicates(self):
        self.hyd()
        e = self.emp('PA-LEDGER')
        nov = self.go(NOV, e, absent=SATURDAYS)
        for _ in range(2):                                   # Recompute: nothing counted twice
            self.again(nov)
            self.assertEqual(self.slip(nov, e).pa_withheld, D('2853.00'))
        self.assertEqual(pa_ledger.outstanding(e.id), D('0'))   # a draft run is not a balance yet
        self.assertEqual(self.release(e, '2026-12', 100).status_code, 400)   # nothing withheld in a finalised month
        self.finalise(nov)
        self.assertEqual(pa_ledger.outstanding(e.id), D('2853.00'))

        self.assertEqual(self.release(e, '2026-12', 1000).status_code, 201, 'partial release')
        resp = self.release(e, '2026-12', 2000)              # 1000 already entered: only 1853 left
        self.assertEqual(resp.status_code, 400)
        self.assertIn('1853', str(resp.data))
        self.assertTrue(AuditLog.objects.filter(action='payroll_pa_release_added').exists())

        dec = self.go(DEC, e)
        for _ in range(2):
            self.again(dec)
            p = self.slip(dec, e)
            self.assertEqual((p.pa_withheld, p.pa_released), (D('3242.00'), D('1000.00')))
            self.assertEqual(p.final_payable, p.net_pay - D('3242.00') + D('1000.00'))
            self.assertEqual((p.identity_snapshot['pa_outstanding_before'], p.identity_snapshot['pa_outstanding_after']),
                             ('2853.00', '5095.00'))
        self.finalise(dec)
        self.assertEqual(pa_ledger.balances([e.id])[e.id], {'withheld': D('6095.00'), 'released': D('1000.00'),
                                                            'outstanding': D('5095.00')})
        self.assertEqual(self.release(e, '2026-12', 500).status_code, 400)          # December already finalised
        self.assertEqual(pa_ledger.pending_releases(e.id), D('0'))                   # the Dec release was paid

        # A release entered outside the screen above the balance is refused at processing.
        PayrollAdjustment.objects.create(employee=e, month=JAN[0], type=PayrollAdjustment.PA_RELEASE,
                                         label='too much', amount=D('6000'))
        self.attendance(e, *JAN)
        jan = self.period(*JAN, branch=self.it_branch)
        result = process_payroll_cycle(jan)
        self.assertFalse(EmployeePayslip.objects.filter(cycle=jan, employee=e).exists())
        self.assertTrue(any('Performance Allowance release' in s for s in result['skipped']))

    def test_release_is_paid_only_into_final_payable(self):
        self.hyd()
        e = self.emp('PA-REL')
        self.finalise(self.go(NOV, e, absent=SATURDAYS))
        BPC.objects.filter(branch=self.it_branch).update(withhold_performance_allowance=False)
        self.assertEqual(self.release(e, '2026-12', 2853).status_code, 201)           # the whole balance
        p = self.slip(self.go(DEC, e), e)
        self.assertEqual((p.pa_withheld, p.pa_released), (D('0.00'), D('2853.00')))
        self.assertEqual(p.final_payable, p.net_pay + D('2853.00'))
        self.assertEqual(p.adjustments_earning, D('0.00'))                           # not in gross / Net Pay
        self.assertEqual(p.adjustment_items, [])
        self.assertEqual(payslip_amount_payable(p), p.final_payable)

    def test_release_permissions(self):
        self.hyd()
        e = self.emp('PA-PERM')
        self.finalise(self.go(NOV, e, absent=SATURDAYS))
        viewer = make_user('pa.viewer@test.com', role=make_role('pa_viewer', permission_codenames=['payroll.view']),
                           employee_id='PAV1', full_name='Viewer', branch=self.it_branch.branch_name)
        staff = APIClient()
        _login(staff, viewer.email)                           # payroll.view only: no payroll.edit
        self.assertEqual(self.release(e, '2026-12', 100, api=staff).status_code, 403)
        self.assertEqual(self.release(e, '2026-12', 0).status_code, 400)


class BranchConfigApiTests(PfPaFixture):

    def test_options_default_off_and_are_audited(self):
        cfg = BPC.objects.get(branch=self.it_branch)
        self.assertEqual((cfg.pf_wages_on, cfg.pf_rounding, cfg.withhold_performance_allowance),
                         (BPC.PF_WAGES_MONTHLY, BPC.ROUND_NONE, False))
        resp = self.api.put(reverse('branch-config-detail', args=[cfg.pk]), {
            'pf_wages_on': 'earned', 'pf_rounding': 'up', 'withhold_performance_allowance': True}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        log = AuditLog.objects.filter(action='payroll_branch_config_updated', object_id=str(cfg.pk)).latest('created_at')
        self.assertEqual(log.changes['pf_wages_on'], {'from': 'monthly', 'to': 'earned'})
        self.assertEqual(log.changes['withhold_performance_allowance'], {'from': False, 'to': True})
