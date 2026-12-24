"""Run Payroll's employee list: only employees with a CTC in force by the cycle end are offered for calculation; the rest
are listed separately (with no CTC) so HR sees who is left out, and a run limited to the offered employees pays no one
else."""
from __future__ import annotations

import datetime
from decimal import Decimal

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import User
from apps.payroll.engine.legacy import _run_payroll_processing
from apps.payroll.models import EmployeePayslip, EmployeeSalaryConfig, PayrollCycle, SalaryComponent, SalaryStructure
from apps.payroll.tests_salary_setup import _api

D = datetime.date


class EligibleEmployeesCtcTests(TestCase):
    def setUp(self):
        call_command('seed_statutory_schemes')
        call_command('seed_tax_year_config')
        self.structure = SalaryStructure.objects.create(name='Eligible list structure')
        SalaryComponent.objects.create(
            structure=self.structure, name='Basic', component_type=SalaryComponent.TYPE_EARNING,
            calculation_type=SalaryComponent.CALC_PCT_CTC, value=Decimal('100'), order=0,
        )
        self.role = make_role('eligible_list_role')
        self.admin = make_user('eligible-admin@test.com', is_superuser=True)
        self.with_ctc = self._employee('ELG001', ctc_from=D(2025, 1, 1))
        self.no_record = self._employee('ELG002')
        self.starts_later = self._employee('ELG003', ctc_from=D(2026, 12, 1))
        self.cycle = PayrollCycle.objects.create(
            cycle_start=D(2026, 11, 1), cycle_end=D(2026, 11, 30), pay_date=D(2026, 12, 5), created_by=self.admin,
        )

    def _employee(self, code, ctc_from=None):
        employee = make_user(
            f'{code.lower()}@example.com', role=self.role, employee_id=code, full_name=f'Eligible {code}',
            onboarding_status=User.ONBOARDING_COMPLETE, date_of_joining=D(2025, 1, 1),
        )
        if ctc_from:
            EmployeeSalaryConfig.objects.create(
                employee=employee, salary_structure=self.structure, annual_ctc=Decimal('240000'), effective_from=ctc_from,
            )
        return employee

    def _list(self):
        resp = _api(self.admin).get(reverse('payroll-cycle-eligible-employees', args=[self.cycle.pk]))
        self.assertEqual(resp.status_code, 200, resp.data)
        return resp.data['data']

    def test_only_employees_with_a_ctc_in_force_are_offered(self):
        data = self._list()
        offered = {row['employee_id']: row for row in data['results'] if row['employee_id'].startswith('ELG')}
        left_out = {row['employee_id'] for row in data['without_ctc'] if row['employee_id'].startswith('ELG')}
        starts_later = {row['employee_id'] for row in data['salary_starts_later'] if row['employee_id'].startswith('ELG')}
        self.assertEqual(set(offered), {'ELG001'})
        self.assertEqual(offered['ELG001']['annual_ctc'], '240000.00')
        # No record at all, and separately a record that only starts after this cycle ends (tests_salary_starts_later).
        self.assertEqual((left_out, starts_later), ({'ELG002'}, {'ELG003'}))
        self.assertEqual(data['count'], len(data['results']))

    def test_a_run_of_the_offered_employees_pays_only_them(self):
        offered = [row['employee_id'] for row in self._list()['results']]
        result = _run_payroll_processing(self.cycle, selected_employee_codes=offered)
        paid = set(EmployeePayslip.objects.filter(cycle=self.cycle).values_list('employee__employee_id', flat=True))
        self.assertEqual({code for code in paid if code.startswith('ELG')}, {'ELG001'})
        self.assertFalse(any('ELG00' in name for name in result['skipped']))
