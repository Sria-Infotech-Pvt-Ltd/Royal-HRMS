"""Payroll and a disabled account: not calculated, named on the Run Payroll screen, back in once enabled. The final salary of somebody whose
approved last working day falls in the period is still paid."""
from __future__ import annotations

import datetime
from decimal import Decimal

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog, User
from apps.hrms.models import SEP_APPROVED, SeparationRequest
from apps.payroll.engine.legacy import _eligible_employees_qs, _run_payroll_processing
from apps.payroll.models import EmployeePayslip, EmployeeSalaryConfig, PayrollCycle, SalaryComponent, SalaryStructure
from apps.payroll.services_payroll_entry import entry_employees
from apps.payroll.services_payroll_readiness import payroll_employees

D = datetime.date
START, END = D(2026, 11, 1), D(2026, 11, 30)


class DisabledAccountPayrollTests(TestCase):
    def setUp(self):
        call_command('seed_statutory_schemes')
        call_command('seed_tax_year_config')
        self.structure = SalaryStructure.objects.create(name='Disabled account structure')
        SalaryComponent.objects.create(
            structure=self.structure, name='Basic', component_type=SalaryComponent.TYPE_EARNING,
            calculation_type=SalaryComponent.CALC_PCT_CTC, value=Decimal('100'), order=0,
        )
        self.role = make_role('disabled_payroll_role')
        self.admin = make_user('dis-admin@test.com', is_superuser=True)
        self.paid, self.disabled = self._employee('DIS001'), self._employee('DIS002')
        self.cycle = PayrollCycle.objects.create(cycle_start=START, cycle_end=END, pay_date=D(2026, 12, 5), created_by=self.admin)

    def _employee(self, code: str) -> User:
        employee = make_user(
            f'{code.lower()}@example.com', role=self.role, employee_id=code, full_name=f'Person {code}',
            onboarding_status=User.ONBOARDING_COMPLETE, date_of_joining=D(2025, 1, 1),
        )
        EmployeeSalaryConfig.objects.create(
            employee=employee, salary_structure=self.structure, annual_ctc=Decimal('240000'), effective_from=D(2025, 1, 1),
        )
        return employee

    def _switch(self, *, is_disabled: bool) -> None:
        User.objects.filter(pk=self.disabled.pk).update(login_disabled=is_disabled)

    def _leaves_on(self, last_day: datetime.date) -> None:
        SeparationRequest.objects.create(
            employee=self.disabled, separation_type='resignation', request_date=D(2026, 10, 1), proposed_last_working_day=last_day,
            status=SEP_APPROVED,
        )

    def _payslips(self) -> set:
        return set(EmployeePayslip.objects.filter(cycle=self.cycle).values_list('employee__employee_id', flat=True))

    def _screen(self, user: User) -> object:
        client = APIClient()
        client.force_authenticate(user=user)
        return client.get(reverse('payroll-cycle-eligible-employees', args=[self.cycle.pk]))

    def test_a_disabled_person_gets_no_payslip_until_the_account_is_enabled(self):
        self._switch(is_disabled=True)
        _run_payroll_processing(self.cycle)
        self.assertEqual(self._payslips(), {'DIS001'})
        self._switch(is_disabled=False)
        _run_payroll_processing(self.cycle)
        self.assertEqual(self._payslips(), {'DIS001', 'DIS002'})

    def test_recalculating_takes_away_the_draft_payslip_of_somebody_disabled_since(self):
        _run_payroll_processing(self.cycle)
        self.assertEqual(self._payslips(), {'DIS001', 'DIS002'})
        self._switch(is_disabled=True)
        _run_payroll_processing(self.cycle)
        self.assertEqual(self._payslips(), {'DIS001'})

    def test_the_audit_entry_of_the_run_says_who_was_left_out_and_whose_draft_went(self):
        client = APIClient()
        client.force_authenticate(user=self.admin)
        PayrollCycle.objects.filter(pk=self.cycle.pk).update(status=PayrollCycle.STATUS_ATTENDANCE_APPROVED)
        for is_disabled in (False, True):
            self._switch(is_disabled=is_disabled)
            self.assertEqual(client.post(reverse('payroll-process', args=[self.cycle.pk]), {}, format='json').status_code, 200)
        first, second = [entry.changes['account_disabled'] for entry in AuditLog.objects.filter(action='payroll_cycle_processed').order_by('created_at')]
        self.assertEqual(first, {'left_out': [], 'drafts_removed': 0})
        self.assertEqual(second, {'left_out': ['DIS002'], 'drafts_removed': 1})

    def test_run_payroll_names_who_is_left_out(self):
        self._switch(is_disabled=True)
        data = self._screen(self.admin).data['data']
        self.assertNotIn('DIS002', {row['employee_id'] for row in data['results'] + data['without_ctc'] + data['salary_starts_later']})
        self.assertEqual([row['employee_id'] for row in data['account_disabled']], ['DIS002'])

    def test_the_screen_is_refused_without_login_without_the_right_and_for_another_branch(self):
        self.assertEqual(APIClient().get(reverse('payroll-cycle-eligible-employees', args=[self.cycle.pk])).status_code, 401)
        self.assertEqual(self._screen(self.paid).status_code, 403)
        viewer = make_user('dis-far@test.com', role=make_role('dis_viewer', permission_codenames=['payroll.view']), branch='Elsewhere')
        self.assertEqual(self._screen(viewer).status_code, 403)

    def test_final_wages_are_still_paid_when_the_last_working_day_is_in_the_period(self):
        self._leaves_on(D(2026, 11, 15))
        self._switch(is_disabled=True)
        _run_payroll_processing(self.cycle)
        self.assertEqual(self._payslips(), {'DIS001', 'DIS002'})
        final = EmployeePayslip.objects.get(cycle=self.cycle, employee=self.disabled)
        full = EmployeePayslip.objects.get(cycle=self.cycle, employee=self.paid)
        self.assertLess(final.gross_earnings, full.gross_earnings)
        self.assertEqual(self._screen(self.admin).data['data']['account_disabled'], [])

    def test_a_last_working_day_after_the_period_does_not_count_as_leaving(self):
        self._leaves_on(D(2026, 12, 20))
        self._switch(is_disabled=True)
        self.assertEqual(set(_eligible_employees_qs(self.cycle).values_list('employee_id', flat=True)) & {'DIS001', 'DIS002'}, {'DIS001'})

    def test_salary_setup_counts_and_the_payroll_entry_leave_them_out_too(self):
        self._switch(is_disabled=True)
        self.assertNotIn(self.disabled, payroll_employees())
        self.assertNotIn(self.disabled, entry_employees(START, END))
        self.assertIn(self.paid, entry_employees(START, END))
