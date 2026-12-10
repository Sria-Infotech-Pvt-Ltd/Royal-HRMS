"""Payroll active / inactive (Salary Setup): an employee HR marks inactive is not calculated, is not reported as skipped,
loses a stale draft payslip when the cycle is recalculated and drops out of the readiness counts. The change needs
payroll.edit and is audited."""
from __future__ import annotations

import datetime
from decimal import Decimal

from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog, User
from apps.payroll.engine.legacy import _eligible_employees_qs, _run_payroll_processing
from apps.payroll.models import (
    EmployeePayrollStatus, EmployeePayslip, EmployeeSalaryConfig, PayrollCycle, SalaryComponent,
    SalaryComponentRevision, SalaryStructure,
)
from apps.payroll.services_payroll_readiness import BLOCKER_PAYROLL_INACTIVE
from apps.payroll.services_salary_structure import component_fields
from apps.payroll.tests_salary_setup import SalarySetupBase, _api

D = datetime.date


def _status_url(employee):
    return reverse('salary-setup-payroll-status', args=[employee.pk])


class PayrollStatusEndpointTests(SalarySetupBase):
    def test_marking_inactive_is_saved_and_audited_once(self):
        employee = self.employee(1, ctc=600000)
        resp = self.client.post(_status_url(employee), {'is_active': False}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertTrue(resp.data['data']['changed'])
        self.assertFalse(EmployeePayrollStatus.objects.get(employee=employee).is_payroll_active)

        again = self.client.post(_status_url(employee), {'is_active': False}, format='json')
        self.assertEqual(again.status_code, 200, again.data)
        self.assertFalse(again.data['data']['changed'])
        self.assertEqual(AuditLog.objects.filter(action='employee_payroll_status_changed').count(), 1)

    def test_making_an_employee_active_again_includes_them(self):
        employee = self.employee(1, ctc=600000)
        self.client.post(_status_url(employee), {'is_active': False}, format='json')
        resp = self.client.post(_status_url(employee), {'is_active': True}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertTrue(EmployeePayrollStatus.objects.get(employee=employee).is_payroll_active)
        self.assertEqual(AuditLog.objects.filter(action='employee_payroll_status_changed').count(), 2)

    def test_it_needs_payroll_edit_and_a_true_or_false_value(self):
        employee = self.employee(1, ctc=600000)
        viewer = make_user('ss-viewer@test.com', role=make_role('ss_viewer', permission_codenames=['payroll.view']))
        self.assertEqual(_api(viewer).post(_status_url(employee), {'is_active': False}, format='json').status_code, 403)
        self.assertEqual(self.client.post(_status_url(employee), {}, format='json').status_code, 400)
        self.assertFalse(EmployeePayrollStatus.objects.exists())


class PayrollStatusReadinessTests(SalarySetupBase):
    def test_inactive_employees_are_not_counted_as_ready_missing_or_blocked(self):
        self.employee(1, ctc=600000)
        missing = self.employee(2)
        inactive_ready = self.employee(3, ctc=600000)
        inactive_missing = self.employee(4)
        before = self.summary()
        for employee in (inactive_ready, inactive_missing):
            self.client.post(_status_url(employee), {'is_active': False}, format='json')
        after = self.summary()

        self.assertEqual(after['payroll_inactive'], before['payroll_inactive'] + 2)
        self.assertEqual(after['payroll_ready'], before['payroll_ready'] - 1)
        self.assertEqual(after['missing'], before['missing'] - 1)
        self.assertEqual(after['blocked'], before['blocked'] - 1)
        self.assertEqual(after['total'], before['total'])

        def uuids(status):
            return {row['uuid'] for row in self.get('salary-setup-list', status=status, search='Employee 00').data['data']['results']}

        self.assertEqual(uuids('inactive'), {str(inactive_ready.pk), str(inactive_missing.pk)})
        self.assertEqual(uuids('missing'), {str(missing.pk)})
        self.assertEqual(uuids('blocked'), {str(missing.pk)})
        rows = {row['uuid']: row for row in self.get('salary-setup-list', search='Employee 00').data['data']['results']}
        self.assertFalse(rows[str(inactive_ready.pk)]['payroll_active'])
        self.assertEqual(rows[str(inactive_ready.pk)]['blockers'], [BLOCKER_PAYROLL_INACTIVE])
        self.assertTrue(rows[str(missing.pk)]['payroll_active'])


class PayrollStatusProcessingTests(TestCase):
    def setUp(self):
        call_command('seed_statutory_schemes')
        call_command('seed_tax_year_config')
        self.structure = SalaryStructure.objects.create(name='Payroll status structure')
        SalaryComponent.objects.create(
            structure=self.structure, name='Basic', component_type=SalaryComponent.TYPE_EARNING,
            calculation_type=SalaryComponent.CALC_PCT_CTC, value=Decimal('100'), order=0,
        )
        self.role = make_role('payroll_status_role')
        self.paid = self._employee('PST001')
        self.left_out = self._employee('PST002')
        self.cycle = PayrollCycle.objects.create(
            cycle_start=D(2026, 11, 1), cycle_end=D(2026, 11, 30), pay_date=D(2026, 12, 5), created_by=self.paid,
        )

    def _employee(self, code):
        employee = make_user(
            f'{code.lower()}@example.com', role=self.role, employee_id=code, full_name=f'Payroll status {code}',
            onboarding_status=User.ONBOARDING_COMPLETE, date_of_joining=D(2025, 1, 1),
        )
        EmployeeSalaryConfig.objects.create(
            employee=employee, salary_structure=self.structure, annual_ctc=Decimal('240000'), effective_from=D(2025, 1, 1),
        )
        return employee

    def _payslip_employees(self):
        return set(EmployeePayslip.objects.filter(cycle=self.cycle).values_list('employee__employee_id', flat=True))

    def test_an_inactive_employee_is_not_calculated_or_reported_as_skipped(self):
        EmployeePayrollStatus.objects.create(employee=self.left_out, is_payroll_active=False)
        self.assertNotIn('PST002', set(_eligible_employees_qs(self.cycle).values_list('employee_id', flat=True)))
        result = _run_payroll_processing(self.cycle)
        self.assertEqual(self._payslip_employees(), {'PST001'})
        self.assertFalse(any('PST002' in name for name in result['skipped']))

    def test_recalculating_removes_the_draft_payslip_of_someone_marked_inactive(self):
        _run_payroll_processing(self.cycle)
        self.assertEqual(self._payslip_employees(), {'PST001', 'PST002'})
        EmployeePayrollStatus.objects.create(employee=self.left_out, is_payroll_active=False)
        _run_payroll_processing(self.cycle)
        self.assertEqual(self._payslip_employees(), {'PST001'})

    def test_a_structure_with_nothing_in_effect_skips_the_employee_with_the_reason(self):
        _run_payroll_processing(self.cycle)   # both calculated first
        later = SalaryStructure.objects.create(name='Starts next year')
        basic = SalaryComponent.objects.create(
            structure=later, name='Basic', component_type=SalaryComponent.TYPE_EARNING,
            calculation_type=SalaryComponent.CALC_PCT_CTC, value=Decimal('100'), order=0,
        )
        SalaryComponentRevision.objects.create(component=basic, effective_from=D(2027, 1, 1), configuration=component_fields(basic))
        EmployeeSalaryConfig.objects.filter(employee=self.left_out).update(salary_structure=later)

        result = _run_payroll_processing(self.cycle)
        self.assertEqual(self._payslip_employees(), {'PST001'})   # no all-zero payslip is kept for PST002
        self.assertTrue(any('PST002' in name and 'no salary components in effect' in name for name in result['skipped']))
        # The reason says when the components do start, so HR knows which Effective From date to correct.
        self.assertTrue(any('PST002' in name and 'they take effect from 2027-01-01' in name for name in result['skipped']))

    def test_an_employee_made_active_again_is_calculated(self):
        EmployeePayrollStatus.objects.create(employee=self.left_out, is_payroll_active=False)
        _run_payroll_processing(self.cycle)
        EmployeePayrollStatus.objects.filter(employee=self.left_out).update(is_payroll_active=True)
        _run_payroll_processing(self.cycle)
        self.assertEqual(self._payslip_employees(), {'PST001', 'PST002'})
