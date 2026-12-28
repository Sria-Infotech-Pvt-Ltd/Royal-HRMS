"""A payroll month follows each salary's own effective date: someone whose first salary starts after the month is left out of
it quietly (not a missing CTC), never gets a payslip for it, and never holds up everyone else's pay. Someone with no salary
at all is still reported and still blocks marking the payroll as paid."""
from __future__ import annotations

import datetime
from decimal import Decimal

from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog, User
from apps.payroll.models import EmployeePayslip, EmployeeSalaryConfig, PayrollCycle, SalaryComponent, SalaryStructure
from apps.payroll.services_salary_timeline import salary_starts_after
from apps.payroll.tests_salary_setup import _api

D = datetime.date
APRIL_END = D(2026, 4, 30)


class SalaryStartsLaterTests(TestCase):
    def setUp(self):
        cache.clear()
        call_command('seed_statutory_schemes')
        call_command('seed_tax_year_config')
        self.structure = SalaryStructure.objects.create(name='Starts later structure')
        SalaryComponent.objects.create(
            structure=self.structure, name='Basic', component_type=SalaryComponent.TYPE_EARNING,
            calculation_type=SalaryComponent.CALC_PCT_CTC, value=Decimal('100'), order=0,
        )
        self.role = make_role('starts_later_role', permission_codenames=['payroll.view_own'])
        self.admin = make_user('starts-later-admin@test.com', is_superuser=True)
        self.paid = self._employee('SLR001', salary_from=D(2025, 1, 1))
        self.later = self._employee('SLR002', salary_from=D(2026, 8, 3))
        self.cycle = self._cycle(D(2026, 4, 1), APRIL_END)
        self.api = _api(self.admin)

    def _employee(self, code, salary_from=None):
        employee = make_user(
            f'{code.lower()}@example.com', role=self.role, employee_id=code, full_name=f'Later {code}',
            onboarding_status=User.ONBOARDING_COMPLETE, date_of_joining=D(2025, 1, 1),
        )
        if salary_from:
            self._salary(employee, salary_from)
        return employee

    def _salary(self, employee, starts):
        return EmployeeSalaryConfig.objects.create(
            employee=employee, salary_structure=self.structure, annual_ctc=Decimal('120000'), effective_from=starts,
        )

    def _cycle(self, start, end):
        return PayrollCycle.objects.create(
            cycle_start=start, cycle_end=end, pay_date=end, created_by=self.admin,
            status=PayrollCycle.STATUS_ATTENDANCE_APPROVED,
        )

    def _process(self, cycle=None):
        response = self.api.post(reverse('payroll-process', args=[(cycle or self.cycle).pk]), {}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        return response.data['data']

    def _paid_codes(self, cycle=None):
        slips = EmployeePayslip.objects.filter(cycle=cycle or self.cycle)
        return set(slips.values_list('employee__employee_id', flat=True)) & {'SLR001', 'SLR002', 'SLR003'}

    def _stale_draft(self, employee):
        return EmployeePayslip.objects.create(
            cycle=self.cycle, employee=employee, annual_ctc=Decimal('120000'), monthly_ctc=Decimal('10000'),
            basic=Decimal('10000'), net_pay=Decimal('10000'), total_working_days=26,
        )

    def _transfer_reason(self):
        response = self.api.get(reverse('salary-transfer-status', args=[self.cycle.pk]))
        self.assertEqual(response.status_code, 200, response.data)
        return response.data['data']['reason']

    def test_the_first_salary_decides_not_the_latest(self):
        self._salary(self.paid, D(2026, 9, 1))      # a later raise does not make an earlier month unpaid
        ids = [self.paid.pk, self.later.pk]
        self.assertEqual(salary_starts_after(ids, APRIL_END), {self.later.pk: D(2026, 8, 3)})
        self.assertEqual(salary_starts_after(ids, D(2026, 8, 3)), {})      # in force on its own first day

    def test_the_employee_list_says_when_the_salary_starts(self):
        no_salary = self._employee('SLR003')
        data = self.api.get(reverse('payroll-cycle-eligible-employees', args=[self.cycle.pk])).data['data']
        self.assertEqual([row['employee_id'] for row in data['results'] if row['employee_id'].startswith('SLR')], ['SLR001'])
        later = {row['employee_id']: row['salary_starts_on'] for row in data['salary_starts_later']}
        self.assertEqual(later.get('SLR002'), '2026-08-03')
        without = {row['employee_id'] for row in data['without_ctc']}
        self.assertIn(no_salary.employee_id, without)
        self.assertNotIn('SLR002', without)

    def test_the_run_leaves_them_out_without_reporting_them(self):
        self._employee('SLR003')
        skipped = ' '.join(self._process()['skipped'])
        self.assertEqual(self._paid_codes(), {'SLR001'})
        self.assertNotIn(self.later.full_name, skipped)
        self.assertIn('no CTC in effect', skipped)      # no salary at all is still reported
        self.assertGreaterEqual(AuditLog.objects.get(action='payroll_cycle_processed').changes['salary_starts_later_count'], 1)

    def test_they_are_paid_from_the_month_their_salary_starts(self):
        for start, end, expected in (
            (D(2026, 7, 1), D(2026, 7, 31), {'SLR001'}), (D(2026, 8, 1), D(2026, 8, 31), {'SLR001', 'SLR002'}),
        ):
            cycle = self._cycle(start, end)
            self._process(cycle)
            self.assertEqual(self._paid_codes(cycle), expected)

    def test_recomputing_removes_an_old_draft(self):
        self._stale_draft(self.later)
        self._process()
        self.assertEqual(self._paid_codes(), {'SLR001'})

    def test_dispatch_never_sends_a_payslip_for_a_month_before_the_salary(self):
        self._process()
        stale = self._stale_draft(self.later)
        issues = self.api.get(reverse('cycle-calculation-issues', args=[self.cycle.pk])).data['data']['issues']
        self.assertEqual([issue['employees'] for issue in issues if issue['code'] == 'salary_starts_later'], [[self.later.full_name]])
        refused = self.api.post(reverse('payslip-dispatch', args=[self.cycle.pk]))
        self.assertEqual(refused.status_code, 409, refused.data)
        stale.refresh_from_db()
        self.assertEqual(stale.status, EmployeePayslip.STATUS_DRAFT)

        self._process()      # Recompute removes it, and dispatch goes through for everyone else
        sent = self.api.post(reverse('payslip-dispatch', args=[self.cycle.pk]))
        self.assertEqual(sent.status_code, 200, sent.data)
        self.assertEqual(self._paid_codes(), {'SLR001'})
        mine = _api(self.later).get(reverse('my-payslips'))
        self.assertEqual((mine.status_code, mine.data['data']['count']), (200, 0))

    def test_the_profile_hides_the_draft_but_never_a_released_payslip(self):
        slip = self._stale_draft(self.later)
        url = reverse('employee-payslip-history', args=[self.later.pk])
        self.assertEqual(self.api.get(url).data['data']['count'], 0)
        EmployeePayslip.objects.filter(pk=slip.pk).update(status=EmployeePayslip.STATUS_PAID)
        self.assertEqual(self.api.get(url).data['data']['count'], 1)

    def test_they_do_not_block_marking_the_payroll_as_paid(self):
        self._process()
        self.assertNotIn('do not have a payslip yet', self._transfer_reason())

    def test_no_salary_at_all_still_blocks_it_by_name(self):
        no_salary = self._employee('SLR003')
        self._process()
        reason = self._transfer_reason()
        self.assertIn('do not have a payslip yet', reason)
        self.assertIn(no_salary.full_name, reason)
        self.assertNotIn(self.later.full_name, reason)
