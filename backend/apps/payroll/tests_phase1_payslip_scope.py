"""PAY-005 regression: GET /payroll/payslips/<id>/ must not hand any payroll.view holder every employee's pay.

Own payslip: always. Someone else's: only inside the viewer's scope (branch / direct reports); settings.edit admins and
superusers stay unrestricted; a plain employee never sees another employee's payslip.
"""
from __future__ import annotations

import datetime
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.tests_employee_scope import build_world
from apps.payroll.models import EmployeePayslip, PayrollCycle


def _client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def _payslip(cycle, employee) -> EmployeePayslip:
    return EmployeePayslip.objects.create(
        cycle=cycle, employee=employee, annual_ctc=Decimal('600000.00'), monthly_ctc=Decimal('50000.00'),
        gross_earnings=Decimal('50000.00'), total_deductions=Decimal('5000.00'), net_pay=Decimal('45000.00'), total_working_days=26,
    )


class PayslipDetailScopeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = build_world()
        creator = make_user('ps_creator@test.com')
        cycle = PayrollCycle.objects.create(
            cycle_start=datetime.date(2026, 10, 1), cycle_end=datetime.date(2026, 10, 31), pay_date=datetime.date(2026, 11, 1),
            created_by=creator, processed_by=creator, status=PayrollCycle.STATUS_PAYSLIPS_GENERATED,
        )
        pay_view = ['payroll.view']
        cls.hr = make_user('ps_hr@test.com', role=make_role('ps_hr', permission_codenames=pay_view), branch=cls.w.hyd.branch_name)
        cls.hr_nobranch = make_user('ps_hr_nb@test.com', role=make_role('ps_hr_nb', permission_codenames=pay_view), branch='')
        cls.admin = make_user('ps_admin@test.com', role=make_role('ps_admin', permission_codenames=['settings.edit', *pay_view]), branch=cls.w.hyd.branch_name)
        cls.manager = make_user('ps_mgr@test.com', role=make_role('ps_mgr', permission_codenames=pay_view, can_manage_team=True), branch=cls.w.hyd.branch_name)
        cls.report = make_user('ps_rep@test.com', branch=cls.w.hyd.branch_name, reporting_manager=cls.manager)
        cls.same_branch = make_user('ps_same@test.com', branch=cls.w.hyd.branch_name)
        cls.other_branch = make_user('ps_other@test.com', branch=cls.w.blr.branch_name)
        cls.slips = {e.email: _payslip(cycle, e) for e in (cls.report, cls.same_branch, cls.other_branch, cls.hr)}

    def _get(self, user, owner):
        return _client(user).get(reverse('payslip-detail', kwargs={'pk': self.slips[owner.email].pk}))

    # -- reproduced failure -----------------------------------------------------------------------------------------------
    def test_branch_hr_cannot_read_another_branchs_payslip(self):
        response = self._get(self.hr, self.other_branch)
        self.assertEqual(response.status_code, 404)
        self.assertNotIn('net_pay', str(getattr(response, 'data', '')))

    def test_branchless_payroll_viewer_is_refused(self):
        self.assertEqual(self._get(self.hr_nobranch, self.same_branch).status_code, 404)

    def test_manager_with_payroll_view_is_limited_to_direct_reports(self):
        self.assertEqual(self._get(self.manager, self.same_branch).status_code, 404)
        self.assertEqual(self._get(self.manager, self.other_branch).status_code, 404)

    # -- negative: no payroll.view -----------------------------------------------------------------------------------------
    def test_plain_employee_cannot_read_someone_elses_payslip(self):
        self.assertEqual(self._get(self.same_branch, self.report).status_code, 403)

    # -- legitimate access is preserved --------------------------------------------------------------------------------------
    def test_same_branch_hr_can_read(self):
        response = self._get(self.hr, self.same_branch)
        self.assertEqual(response.status_code, 200)

    def test_manager_can_read_a_direct_reports_payslip(self):
        self.assertEqual(self._get(self.manager, self.report).status_code, 200)

    def test_an_employee_can_read_their_own_payslip_even_with_payroll_view(self):
        self.assertEqual(self._get(self.hr, self.hr).status_code, 200)
        self.assertEqual(self._get(self.same_branch, self.same_branch).status_code, 200)

    def test_settings_edit_admin_and_superuser_see_every_branch(self):
        for user in (self.admin, self.w.root):
            self.assertEqual(self._get(user, self.other_branch).status_code, 200, user.email)
