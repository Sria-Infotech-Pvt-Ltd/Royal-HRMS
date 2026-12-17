"""
Scheduled working days basis and the Performance Allowance role (payroll 0026; test
database only, invented figures).

Scheduled working days (H2): Month Calculation Days = days in the payroll cycle less
the employee's scheduled weekly offs (weekly-off policy / assignment); holidays stay
paid days inside it. Eligible = that less days not employed; Pay Days = Eligible - LOP.
Attendance records never change the divisor: a missing day stays in it and is shown /
gated as unverified; an absence recorded on a weekly off or holiday is not attendance
LOP (listed for review; HR can enter Payroll Days). Other bases are unchanged.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from django.core.cache import cache

from apps.attendance.models import EmployeeWeeklyOffAssignment, WeeklyDayPolicy
from apps.payroll import services_attendance_gate as gate
from apps.payroll.models import (
    BranchPayrollConfig, EmployeeSalaryComponent, EmployeeSalaryConfig, PayrollCycle, SalaryComponent,
)
from apps.payroll.tests_client_payroll_parity import IT_GRADE, NOV, OCT
from apps.payroll.tests_payroll_phase2 import FEB, REASON, Phase2Fixture, earned
from apps.payroll.tests_salary_components import FIXED, _row
from apps.payroll.views.cycles import PRORATION_LABEL, payslip_day_breakdown, process_payroll_cycle

D = Decimal
SCHEDULED = BranchPayrollConfig.SALARY_DAYS_SCHEDULED


class ScheduledDaysFixture(Phase2Fixture):

    def scheduled(self, branch=None, rounding=BranchPayrollConfig.ROUND_UP, component=True):
        branch = branch or self.it_branch
        BranchPayrollConfig.objects.filter(branch=branch).update(salary_days_basis=SCHEDULED)
        if component:
            self.component_wise(branch, rounding)

    def days(self, p):
        b = payslip_day_breakdown(p)
        return D(b['salary_days']), D(b['not_employed_days']), D(b['eligible_days']), D(b['paid_days'])

    def assertEarned(self, p, pay, month, rounding='up', grade=IT_GRADE):
        self.assertEqual(self.earned_of(p), {k: earned(v, pay, month, rounding) for k, v in grade.items()})


class ScheduledDivisorTests(ScheduledDaysFixture):

    def test_full_month_is_cycle_days_less_weekly_offs(self):
        self.scheduled()
        e = self.it_employee('SD-FULL')
        self.attendance(e, *NOV)
        p = self.slip(self.process(NOV, self.it_branch), e)
        self.assertEqual(self.days(p), (D('25'), D('0'), D('25'), D('25')))     # 30 - 5 Sundays
        self.assertEqual(p.identity_snapshot['salary_days_basis'], SCHEDULED)
        self.assertEqual(p.earned_gross, sum(IT_GRADE.values(), D('0')))
        self.reconciles(p)

    def test_missing_attendance_keeps_the_divisor_and_is_gated_as_unverified(self):
        self.scheduled()
        e = self.it_employee('SD-GAP')
        gaps = tuple(date(2026, 11, d) for d in (23, 24, 25, 26, 27, 28, 30))   # 7 working days, no record
        self.attendance(e, *NOV, skip=gaps)
        cycle = self.period(*NOV, branch=self.it_branch, status=PayrollCycle.STATUS_ATTENDANCE_PENDING)
        snap = gate.snapshot(cycle)
        self.assertEqual({g['employee_uuid']: g['missing_count'] for g in snap['gaps']}, {str(e.id): 7})
        self.assertTrue(gate._blocking(snap))                      # approval held until resolved
        PayrollCycle.objects.filter(pk=cycle.pk).update(status=PayrollCycle.STATUS_ATTENDANCE_APPROVED)
        process_payroll_cycle(PayrollCycle.objects.get(pk=cycle.pk))
        p = self.slip(cycle, e)
        self.assertEqual(self.days(p)[0], D('25'))                 # not 18 (the records)
        self.assertEqual(p.identity_snapshot['day_counts']['no_record'], 7)   # shown as unverified
        self.assertEqual(p.lop_days, D('0'))                       # never invented as LOP either

    def test_working_days_basis_is_unchanged_for_the_same_gaps(self):
        e = self.it_employee('SD-WRK')
        self.attendance(e, *NOV, skip=tuple(date(2026, 11, d) for d in (23, 24, 25, 26, 27, 28, 30)))
        p = self.slip(self.process(NOV, self.it_branch), e)
        self.assertEqual(p.identity_snapshot['salary_days_basis'], BranchPayrollConfig.SALARY_DAYS_WORKING)
        self.assertEqual(self.days(p)[0], D('18'))                 # existing behaviour preserved

    def test_absence_recorded_on_a_weekly_off_does_not_change_the_divisor_or_lop(self):
        self.scheduled()
        e = self.it_employee('SD-SUN')
        self.attendance(e, *NOV, statuses=self.statuses(date(2026, 11, 3), date(2026, 11, 4), date(2026, 11, 15)))
        p = self.slip(self.process(NOV, self.it_branch), e)       # 15 Nov is a Sunday
        self.assertEqual((self.days(p)[0], p.lop_days), (D('25'), D('2')))
        self.assertEqual(p.identity_snapshot['off_day_absences_not_deducted'], ['2026-11-15'])
        self.assertEarned(p, 23, 25)

    def test_holidays_stay_paid_inside_the_divisor(self):
        self.scheduled()
        self.holiday(date(2026, 11, 10))
        e = self.it_employee('SD-HOL')
        self.attendance(e, *NOV, statuses={date(2026, 11, 10): 'holiday', date(2026, 11, 12): 'absent'})
        f = self.it_employee('SD-HOLABS')                          # absence typed on the holiday
        self.attendance(f, *NOV, statuses={date(2026, 11, 10): 'absent'})
        cycle = self.process(NOV, self.it_branch)
        p, q = self.slip(cycle, e), self.slip(cycle, f)
        self.assertEqual((self.days(p)[0], p.lop_days), (D('25'), D('1')))
        self.assertEarned(p, 24, 25)
        self.assertEqual((self.days(q)[0], q.lop_days), (D('25'), D('0')))
        self.assertEqual(q.identity_snapshot['off_day_absences_not_deducted'], ['2026-11-10'])

    def test_month_lengths(self):
        self.scheduled()
        e = self.it_employee('SD-LEN')
        for span, month_days in ((FEB, 24), (OCT, 27), (NOV, 25)):     # Sundays: Feb 4, Oct 4, Nov 5
            self.attendance(e, *span, statuses=self.statuses(span[0].replace(day=3)))
            p = self.slip(self.process(span, self.it_branch), e)
            self.assertEqual(self.days(p), (D(month_days), D('0'), D(month_days), D(month_days - 1)), span)
            self.assertEarned(p, month_days - 1, month_days)

    def test_weekly_off_assignment_of_the_employee(self):
        self.scheduled()
        two_off = WeeklyDayPolicy.objects.create(name='Sat-Sun off', policy_code='SDSATSUN')   # Sat + Sun off
        e = self.it_employee('SD-5DAY')
        EmployeeWeeklyOffAssignment.objects.create(employee=e, policy=two_off, effective_from=date(2026, 1, 1))
        cache.clear()
        self.attendance(e, *NOV, statuses=self.statuses(date(2026, 11, 3)))
        p = self.slip(self.process(NOV, self.it_branch), e)
        self.assertEqual(self.days(p), (D('21'), D('0'), D('21'), D('20')))   # 30 - 5 Sun - 4 Sat
        self.assertEarned(p, 20, 21)

    def test_half_day(self):
        self.scheduled()
        e = self.it_employee('SD-HALF')
        self.attendance(e, *NOV, statuses={date(2026, 11, 3): 'half_day'})
        p = self.slip(self.process(NOV, self.it_branch), e)
        self.assertEqual((p.lop_days, self.days(p)[3]), (D('0.5'), D('24.5')))
        self.assertEarned(p, D('24.5'), 25)

    def test_joining_mid_month(self):
        self.scheduled()
        e = self.it_employee('SD-DOJ', doj=date(2026, 11, 11))
        self.attendance(e, date(2026, 11, 11), NOV[1])
        p = self.slip(self.process(NOV, self.it_branch), e)
        self.assertEqual(self.days(p), (D('25'), D('8'), D('17'), D('17')))   # 1-10 Nov: 10 days - 2 Sundays
        self.assertEarned(p, 17, 25)
        self.assertNotIn(PRORATION_LABEL, p.other_deductions)

    def test_separation_mid_month(self):
        self.scheduled()
        e = self.it_employee('SD-LWD')
        self.attendance(e, NOV[0], date(2026, 11, 20))
        self.separate(e, date(2026, 11, 20))
        p = self.slip(self.process(NOV, self.it_branch), e)
        self.assertEqual(self.days(p), (D('25'), D('8'), D('17'), D('17')))   # 21-30 Nov: 10 days - 2 Sundays
        self.assertEarned(p, 17, 25)

    def test_gross_based_lop_on_the_scheduled_divisor(self):
        self.scheduled(component=False)
        e = self.it_employee('SD-GROSS')
        self.attendance(e, *NOV, statuses=self.statuses(date(2026, 11, 3), date(2026, 11, 4)))
        p = self.slip(self.process(NOV, self.it_branch), e)
        gross = sum(IT_GRADE.values(), D('0'))
        self.assertEqual(p.lop_deduction, (gross / 25 * 2).quantize(D('0.01')))

    def test_statutory_is_unchanged(self):
        # PF stays on the monthly Basic at the branch rates (consultant decision pending).
        self.scheduled()
        e = self.it_employee('SD-PF')
        self.attendance(e, *NOV, statuses=self.statuses(date(2026, 11, 3), date(2026, 11, 4), date(2026, 11, 5)))
        p = self.slip(self.process(NOV, self.it_branch), e)
        self.assertEqual((p.pf_employee, p.pf_employer, p.pt_deduction), (D('1680.00'), D('1820.00'), D('200.00')))
        self.assertEarned(p, 22, 25)
        self.reconciles(p)


class ScheduledPayrollDaysTests(ScheduledDaysFixture):

    def test_manual_ncp_and_recompute(self):
        self.scheduled()
        e = self.it_employee('SD-NCP')
        # Excel-style: 3 NCP, one of them a Sunday marked absent in attendance.
        self.attendance(e, *NOV, statuses=self.statuses(date(2026, 11, 3), date(2026, 11, 4), date(2026, 11, 15)))
        cycle = self.period(*NOV, branch=self.it_branch, status=PayrollCycle.STATUS_ATTENDANCE_PENDING)
        resp = self.api.put(self.days_url(cycle, e), {'lop_days': '3', 'reason': REASON}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        for _ in range(2):                                         # process, then Recompute
            PayrollCycle.objects.filter(pk=cycle.pk).update(status=PayrollCycle.STATUS_ATTENDANCE_APPROVED)
            process_payroll_cycle(PayrollCycle.objects.get(pk=cycle.pk))
            p = self.slip(cycle, e)
            self.assertEqual((self.days(p), p.lop_days), ((D('25'), D('0'), D('25'), D('22')), D('3')))
            self.assertEqual(p.identity_snapshot['lop_source'], 'manual')
            self.assertEarned(p, 22, 25)                           # Excel 22 / 25

    def test_payroll_days_list_uses_the_scheduled_divisor(self):
        self.scheduled()
        e = self.it_employee('SD-LIST')
        self.attendance(e, *NOV, skip=(date(2026, 11, 30),))
        cycle = self.period(*NOV, branch=self.it_branch, status=PayrollCycle.STATUS_ATTENDANCE_PENDING)
        rows = {r['employee_id']: r for r in self.api.get(self.days_url(cycle)).data['data']['results']}
        self.assertEqual((rows['SD-LIST']['salary_days_basis'], rows['SD-LIST']['salary_days']), (SCHEDULED, '25'))

    def test_original_rules_cycle_falls_back_to_working_days(self):
        self.scheduled()
        self.rules_from(date(2026, 12, 1))                        # November is before the new rules
        e = self.it_employee('SD-OLD')
        self.attendance(e, *NOV)
        p = self.slip(self.process(NOV, self.it_branch), e)
        self.assertEqual(p.identity_snapshot['salary_days_basis'], BranchPayrollConfig.SALARY_DAYS_WORKING)


class PerformanceAllowanceRoleTests(ScheduledDaysFixture):

    def pa_employee(self, ref):
        from apps.accounts.factories import make_user
        emp = make_user(f'{ref.lower()}@pa.test', role=self.emp_a.role, employee_id=ref, full_name=ref,
                        branch=self.it_branch.branch_name, date_of_joining=date(2026, 1, 1))
        rows = [_row('Basic', FIXED, 14000, 'basic', order=1), _row('HRA', FIXED, 8000, 'hra', order=2),
                _row('Other Allowance', FIXED, 3500, SalaryComponent.ROLE_PERFORMANCE_ALLOWANCE, order=3),
                _row('Bonus', FIXED, 1167, order=4)]
        self.assertEqual(self.assign(emp, ctc='336000', effective='2026-01-01', components=rows).status_code, 201)
        return emp, rows

    def test_calculates_like_other_and_keeps_name_role_and_ctc(self):
        self.scheduled()
        e, _ = self.pa_employee('PA-1')
        cfg = EmployeeSalaryConfig.objects.get(employee=e, is_active=True)
        self.assertEqual(cfg.annual_ctc, D('336000'))
        comp = EmployeeSalaryComponent.objects.get(salary_config=cfg, name='Other Allowance')
        self.assertEqual((comp.role, comp.monthly_amount), (SalaryComponent.ROLE_PERFORMANCE_ALLOWANCE, D('3500.00')))
        self.attendance(e, *NOV, statuses=self.statuses(date(2026, 11, 3), date(2026, 11, 4), date(2026, 11, 5)))
        p = self.slip(self.process(NOV, self.it_branch), e)
        self.assertEqual(p.other_earnings['Other Allowance'], 3500.0)          # not renamed, same as Other
        row = next(r for r in p.earned_components if r['name'] == 'Other Allowance')
        self.assertEqual((row['role'], D(row['earned'])), (SalaryComponent.ROLE_PERFORMANCE_ALLOWANCE,
                                                           earned(3500, 22, 25, 'up')))
        self.assertEqual(p.final_payable, p.net_pay)                           # nothing withheld
        self.reconciles(p)

    def test_role_is_kept_in_a_salary_revision(self):
        e, rows = self.pa_employee('PA-2')
        resp = self.assign(e, ctc='348000', effective='2026-10-01', components=rows)
        self.assertEqual(resp.status_code, 201, resp.data)
        cfg = EmployeeSalaryConfig.objects.filter(employee=e).order_by('-effective_from').first()
        self.assertEqual(EmployeeSalaryComponent.objects.get(salary_config=cfg, name='Other Allowance').role,
                         SalaryComponent.ROLE_PERFORMANCE_ALLOWANCE)

    def test_same_amounts_as_the_other_role(self):
        self.scheduled()
        e, _ = self.pa_employee('PA-3')
        f = self.it_employee('PA-OTHER', comps={'Basic': D('14000'), 'HRA': D('8000'),
                                                'Other Allowance': D('3500'), 'Bonus': D('1167')})
        for emp in (e, f):
            self.attendance(emp, *NOV, statuses=self.statuses(date(2026, 11, 3)))
        cycle = self.process(NOV, self.it_branch)
        p, q = self.slip(cycle, e), self.slip(cycle, f)
        for field in ('earned_gross', 'gross_earnings', 'pf_employee', 'pt_deduction', 'net_pay'):
            self.assertEqual(getattr(p, field), getattr(q, field), field)
