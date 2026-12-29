"""Regression tests for the bugs fixed in the 2026-07-22 engineering audit.

Prior to this file, apps/payroll/tests.py was the unmodified Django
`startapp` stub — this app (and this repo) had zero real test coverage.
"""
from __future__ import annotations

import datetime
from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.accounts.factories import make_role, make_user
from apps.attendance.models import AttendanceRecord
from apps.branch.models import Branch, City, State
from apps.notifications.models import Notification
from apps.payroll.models import EmployeePayslip, ManagerAttendanceApproval, PayrollCycle, PayrollSettings


def _login(client: APIClient, email: str, password: str = 'TestPass123!'):
    resp = client.post(reverse('login'), {'email': email, 'password': password}, format='json')
    assert resp.status_code == 200, resp.data
    return resp


class CycleEmployeeDailyScopingTests(TestCase):
    """Regression test for the 'manager' vs 'manager__team_lead' role-name
    bug in CycleEmployeeDailyView — a manager could previously view ANY
    employee's daily attendance, not just their own direct reports, because
    the scoping check compared against a role name nobody actually has.
    """

    def setUp(self):
        cache.clear()  # avoid cross-test-class login-throttle pollution
        self.client = APIClient()
        manager_role = make_role(
            'manager__team_lead', permission_codenames=['payroll.view'], can_manage_team=True,
        )
        employee_role = make_role('employee')

        self.manager = make_user('manager@test.com', role=manager_role, password='TestPass123!')
        self.own_report = make_user(
            'report@test.com', role=employee_role, password='TestPass123!',
            reporting_manager=self.manager,
        )
        self.other_employee = make_user(
            'other@test.com', role=employee_role, password='TestPass123!',
        )

        self.cycle = PayrollCycle.objects.create(
            cycle_start=datetime.date(2026, 1, 1),
            cycle_end=datetime.date(2026, 1, 31),
            pay_date=datetime.date(2026, 2, 1),
            created_by=self.manager,
        )
        for emp in (self.own_report, self.other_employee):
            AttendanceRecord.objects.create(
                employee=emp, date=datetime.date(2026, 1, 15),
                status=AttendanceRecord.STATUS_PRESENT,
            )

        _login(self.client, 'manager@test.com')

    def _daily_url(self, employee):
        return reverse(
            'payroll-employee-daily',
            kwargs={'pk': self.cycle.pk, 'employee_pk': str(employee.pk)},
        )

    def test_manager_can_view_own_direct_report(self):
        resp = self.client.get(self._daily_url(self.own_report))
        self.assertEqual(resp.status_code, 200)

    def test_manager_cannot_view_non_report_employee(self):
        resp = self.client.get(self._daily_url(self.other_employee))
        self.assertEqual(resp.status_code, 403)


class PayrollCycleCreationNotifiesManagersTests(TestCase):
    """Creating a payroll cycle used to ask each reporting manager of a cycle
    employee to sign off attendance. Since December 2026 payroll does not depend
    on attendance (services_payroll_method): the run is ready to calculate at once
    and no manager is asked or notified.
    """

    def setUp(self):
        cache.clear()  # avoid cross-test-class login-throttle pollution
        self.client = APIClient()
        state, _ = State.objects.get_or_create(code='TG', defaults={'name': 'Telangana'})
        city, _ = City.objects.get_or_create(name='Hyderabad', state=state)
        branch = Branch.objects.create(
            branch_code='HYD02', branch_name='Notify Test Branch', address='Test Address',
            state=state, city=city,
            latitude=Decimal('17.4'), longitude=Decimal('78.4'),
            allowed_radius_meters=150, geofencing_enabled=True,
        )
        hr_role = make_role('hr', permission_codenames=['payroll.create', 'payroll.view'])
        manager_role = make_role('manager__team_lead', can_manage_team=True)

        self.hr_user = make_user(
            'hr@test.com', role=hr_role, password='TestPass123!', branch=branch.branch_name,
        )
        self.manager = make_user(
            'manager2@test.com', role=manager_role, password='TestPass123!', branch=branch.branch_name,
        )
        self.unrelated_manager = make_user(
            'unrelated-manager@test.com', role=manager_role, password='TestPass123!',
            branch=branch.branch_name,
        )
        make_user(
            'report-to-manager@test.com',
            role=make_role('cycle_reporting_employee'),
            password='TestPass123!',
            branch=branch.branch_name,
            employee_id='REPORT001',
            reporting_manager=self.manager,
            onboarding_status=User.ONBOARDING_COMPLETE,  # payroll only counts onboarded employees (User.onboarded_q())
        )

        _login(self.client, 'hr@test.com')

    def test_cycle_creation_asks_no_manager_for_attendance_signoff(self):
        resp = self.client.post(
            reverse('payroll-cycle-list'),
            {
                'cycle_start': '2026-02-01',
                'cycle_end': '2026-02-28',
                'pay_date': '2026-03-01',
            },
            format='json',
        )
        self.assertEqual(resp.status_code, 201, resp.data)
        self.assertEqual(resp.data['data']['status'], PayrollCycle.STATUS_ATTENDANCE_APPROVED)
        self.assertFalse(ManagerAttendanceApproval.objects.filter(cycle_id=resp.data['data']['id']).exists())
        for manager in (self.manager, self.unrelated_manager):
            self.assertFalse(
                Notification.objects.filter(user=manager, module='payroll').exists(),
                'No manager is asked to sign off attendance for payroll any more.',
            )


class UpdatePayslipReimbBonusDecimalTests(TestCase):
    """Regression test: the Decimal/float TypeError fix in the last commit
    only covered the bonus_breakdown path. reimbursements, flat bonus, and
    lop_days all had the identical unguarded assignment and would throw the
    same error the moment a flat JSON number came in from the frontend.
    """

    def setUp(self):
        cache.clear()  # avoid cross-test-class login-throttle pollution
        self.client = APIClient()
        hr_role = make_role('hr', permission_codenames=['payroll.view', 'payroll.edit'])
        # Payroll staff may only edit payslips of their own Company Code, so the HR user and the cycle share one.
        state, _ = State.objects.get_or_create(code='KA', defaults={'name': 'Karnataka'})
        city, _ = City.objects.get_or_create(name='Bengaluru', state=state)
        branch = Branch.objects.create(
            branch_code='REIMB', branch_name='Reimbursement Branch', address='Test Address', state=state, city=city,
            latitude=Decimal('12.9'), longitude=Decimal('77.6'), allowed_radius_meters=150,
        )
        self.hr_user = make_user('hrpay@test.com', role=hr_role, password='TestPass123!', branch=branch.branch_name)
        employee_role = make_role('employee')
        self.employee = make_user('payee@test.com', role=employee_role, password='TestPass123!')

        PayrollSettings.objects.create(
            id='00000000-0000-0000-0000-000000000001',
            enable_reimbursements=True,
            enable_bonuses=True,
        )
        cycle = PayrollCycle.objects.create(
            branch=branch,
            cycle_start=datetime.date(2026, 1, 1),
            cycle_end=datetime.date(2026, 1, 31),
            pay_date=datetime.date(2026, 2, 1),
            created_by=self.hr_user,
        )
        self.payslip = EmployeePayslip.objects.create(
            cycle=cycle, employee=self.employee,
            annual_ctc=Decimal('600000.00'), monthly_ctc=Decimal('50000.00'),
            basic=Decimal('20000.00'), hra=Decimal('8000.00'),
            special_allowance=Decimal('2000.00'),
            total_working_days=26,
        )
        _login(self.client, 'hrpay@test.com')

    def _url(self):
        return reverse('payslip-reimb-bonus', kwargs={'pk': self.payslip.pk})

    def test_flat_reimbursements_as_json_float_does_not_crash(self):
        resp = self.client.patch(self._url(), {'reimbursements': 1500.50}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.payslip.refresh_from_db()
        self.assertEqual(self.payslip.reimbursements, Decimal('1500.50'))
        self.assertEqual(
            self.payslip.gross_earnings,
            Decimal('20000.00') + Decimal('8000.00') + Decimal('2000.00') + Decimal('1500.50'),
        )

    def test_flat_bonus_as_json_float_does_not_crash(self):
        resp = self.client.patch(self._url(), {'bonus': 999.99}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.payslip.refresh_from_db()
        self.assertEqual(self.payslip.bonus, Decimal('999.99'))

    def test_lop_days_as_json_float_does_not_crash(self):
        # Loss of pay is no longer applied (services_payroll_method); 0 still clears one left on a draft from before that.
        EmployeePayslip.objects.filter(pk=self.payslip.pk).update(lop_days=Decimal('1.5'), lop_deduction=Decimal('1000.00'))
        resp = self.client.patch(self._url(), {'lop_days': 0.0}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.payslip.refresh_from_db()
        self.assertEqual(self.payslip.lop_days, Decimal('0'))
        self.assertEqual(self.payslip.lop_deduction, Decimal('0'))

    def test_invalid_reimbursements_returns_clean_validation_error_not_500(self):
        resp = self.client.patch(self._url(), {'reimbursements': 'not-a-number'}, format='json')
        self.assertEqual(resp.status_code, 400)

    def test_negative_reimbursements_rejected(self):
        resp = self.client.patch(self._url(), {'reimbursements': -100}, format='json')
        self.assertEqual(resp.status_code, 400)
        self.payslip.refresh_from_db()
        self.assertEqual(self.payslip.reimbursements, Decimal('0.00'))

    def test_negative_bonus_rejected(self):
        resp = self.client.patch(self._url(), {'bonus': -1}, format='json')
        self.assertEqual(resp.status_code, 400)

    def test_negative_lop_days_rejected(self):
        resp = self.client.patch(self._url(), {'lop_days': -1}, format='json')
        self.assertEqual(resp.status_code, 400)

    def test_lop_days_exceeding_total_working_days_rejected(self):
        resp = self.client.patch(self._url(), {'lop_days': 27}, format='json')  # total_working_days=26
        self.assertEqual(resp.status_code, 400)

    def test_any_loss_of_pay_is_refused(self):
        # Payroll does not depend on attendance: no loss of pay can be entered, even within the working days.
        for value in (1.5, 26):
            resp = self.client.patch(self._url(), {'lop_days': value}, format='json')
            self.assertEqual(resp.status_code, 400, resp.data)
        self.payslip.refresh_from_db()
        self.assertEqual(self.payslip.lop_days, Decimal('0'))

    def test_malformed_lop_days_returns_clean_validation_error(self):
        resp = self.client.patch(self._url(), {'lop_days': 'not-a-number'}, format='json')
        self.assertEqual(resp.status_code, 400)


class PayrollConfigValidationTests(TestCase):
    """Regression tests for the negative/out-of-range validation added to
    BranchPayrollConfig, StatutoryConfig, and SalaryComponent this session —
    previously these accepted any number with zero server-side sanity
    checking."""

    def setUp(self):
        cache.clear()
        self.client = APIClient()
        role = make_role('payroll_admin_test', permission_codenames=['payroll.view', 'payroll.create', 'payroll.edit'])
        self.user = make_user('payrolladmin@test.com', role=role, password='TestPass123!')
        _login(self.client, 'payrolladmin@test.com')

        state, _ = State.objects.get_or_create(name='Telangana')
        city, _ = City.objects.get_or_create(name='Hyderabad', state=state)
        self.branch, _ = Branch.objects.get_or_create(
            branch_code='KND', defaults={'branch_name': 'Kondapur Office', 'city': city, 'state': state},
        )
        # This class tests StatutoryConfig's own POST-create validation in
        # isolation — a data migration (0024_seed_telangana_statutory_config)
        # now seeds a real Telangana row so the Hire wizard's salary preview
        # isn't always Rs 0 PT out of the box; clear it here so these tests
        # keep exercising "create a fresh config" rather than colliding with
        # that seed.
        from apps.payroll.models import StatutoryConfig
        StatutoryConfig.objects.filter(state=state).delete()

        from apps.payroll.models import SalaryStructure
        self.structure = SalaryStructure.objects.create(name='Standard Structure')

    # --- BranchPayrollConfig ---

    # PF values are set through the company code PF endpoint (validated, dated, audited); the branch config endpoint
    # only assigns the salary structure and ignores PF fields sent to it.

    def _put_company_code_pf(self, **body):
        # A payroll user changes PF only for their own company code.
        User.objects.filter(pk=self.user.pk).update(branch=self.branch.branch_name)
        return self.client.put(reverse('company-code-pf', args=[self.branch.pk]),
                               {'effective_from': '2026-12-01', **body}, format='json')

    def test_company_code_pf_rejects_pf_employee_rate_over_100(self):
        resp = self._put_company_code_pf(pf_employee_rate='150.00')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('pf_employee_rate', resp.data['data']['errors'])

    def test_company_code_pf_rejects_negative_pf_wage_ceiling(self):
        resp = self._put_company_code_pf(pf_contribution_basis='higher_wages', pf_wage_ceiling='-1', override_reason='Test')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('pf_wage_ceiling', resp.data['data']['errors'])

    def test_branch_config_ignores_pf_values_sent_to_it(self):
        resp = self.client.post(reverse('branch-config-list'), {
            'branch': str(self.branch.id), 'pf_employee_rate': '150.00', 'pf_wage_ceiling': '-1',
        }, format='json')
        self.assertEqual(resp.status_code, 201, resp.data)
        from apps.payroll.models import BranchPayrollConfig
        config = BranchPayrollConfig.objects.get(branch=self.branch)
        self.assertIsNone(config.pf_employee_rate)
        self.assertIsNone(config.pf_wage_ceiling)

    # --- StatutoryConfig ---

    def test_statutory_config_rejects_negative_esi_wage_ceiling(self):
        resp = self.client.post(reverse('statutory-list'), {
            'state': str(self.branch.state_id), 'esi_wage_ceiling': '-500',
        }, format='json')
        self.assertEqual(resp.status_code, 400)

    def test_statutory_config_rejects_esi_employee_rate_over_100(self):
        resp = self.client.post(reverse('statutory-list'), {
            'state': str(self.branch.state_id), 'esi_employee_rate': '250',
        }, format='json')
        self.assertEqual(resp.status_code, 400)

    def test_statutory_config_rejects_malformed_pt_slabs(self):
        resp = self.client.post(reverse('statutory-list'), {
            'state': str(self.branch.state_id),
            'pt_slabs': [{'min': 20000, 'max': 10000, 'amount': 200}],  # max < min
        }, format='json')
        self.assertEqual(resp.status_code, 400)

    def test_statutory_config_accepts_valid_pt_slabs(self):
        resp = self.client.post(reverse('statutory-list'), {
            'state': str(self.branch.state_id),
            'pt_slabs': [
                {'min': 0, 'max': 15000, 'amount': 0},
                {'min': 15001, 'max': None, 'amount': 200},
            ],
        }, format='json')
        self.assertEqual(resp.status_code, 201, resp.data)

    # --- SalaryComponent ---

    def test_salary_component_rejects_negative_value(self):
        resp = self.client.post(reverse('salary-component-list', args=[self.structure.id]), {
            'name': 'Special Allowance', 'component_type': 'earning',
            'calculation_type': 'fixed', 'value': '-500',
        }, format='json')
        self.assertEqual(resp.status_code, 400)

    def test_salary_component_rejects_percentage_over_100(self):
        resp = self.client.post(reverse('salary-component-list', args=[self.structure.id]), {
            'name': 'HRA', 'component_type': 'allowance',
            'calculation_type': 'percentage_of_basic', 'value': '150',
        }, format='json')
        self.assertEqual(resp.status_code, 400)

    def test_salary_component_allows_fixed_value_over_100(self):
        # A fixed-amount component's value is a rupee amount, not a
        # percentage — the >100 cap only applies to the two percentage
        # calculation types.
        resp = self.client.post(reverse('salary-component-list', args=[self.structure.id]), {
            'name': 'Special Allowance', 'component_type': 'earning',
            'calculation_type': 'fixed', 'value': '15000',
        }, format='json')
        self.assertEqual(resp.status_code, 201, resp.data)

    # --- EmployeeSalaryConfig ---

    def test_employee_salary_config_rejects_zero_ctc(self):
        employee_role = make_role('employee_salary_test')
        employee = make_user('salaryemp@test.com', role=employee_role, password='TestPass123!')
        resp = self.client.post(reverse('employee-salary-list'), {
            'employee': str(employee.id), 'annual_ctc': '0',
            'effective_from': '2026-01-01', 'reason': 'other', 'reason_note': 'test',
        }, format='json')
        self.assertEqual(resp.status_code, 400)

    def test_employee_salary_config_rejects_negative_ctc(self):
        employee_role = make_role('employee_salary_test2')
        employee = make_user('salaryemp2@test.com', role=employee_role, password='TestPass123!')
        resp = self.client.post(reverse('employee-salary-list'), {
            'employee': str(employee.id), 'annual_ctc': '-100000',
            'effective_from': '2026-01-01', 'reason': 'other', 'reason_note': 'test',
        }, format='json')
        self.assertEqual(resp.status_code, 400)
