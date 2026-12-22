"""ATT-014 regression: /leave/stats/?employee_id= must be scoped like the other leave endpoints (branch / direct reports)."""
from __future__ import annotations

from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.tests_employee_scope import build_world

LEAVE_VIEW = ['employees.view', 'leave.view']


def _client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


class LeaveStatsScopeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = build_world()
        cls.hr = make_user('ls_hr@test.com', role=make_role('ls_hr', permission_codenames=LEAVE_VIEW), branch=cls.w.hyd.branch_name)
        cls.admin = make_user('ls_admin@test.com', role=make_role('ls_admin', permission_codenames=['settings.edit', *LEAVE_VIEW]), branch=cls.w.hyd.branch_name)
        cls.hr_nobranch = make_user('ls_hr_nb@test.com', role=make_role('ls_hr_nb', permission_codenames=LEAVE_VIEW), branch='')
        cls.manager = make_user('ls_mgr@test.com', role=make_role('ls_mgr', permission_codenames=LEAVE_VIEW, can_manage_team=True), branch=cls.w.hyd.branch_name)
        cls.report = make_user('ls_report@test.com', branch=cls.w.hyd.branch_name, reporting_manager=cls.manager, employee_id='LS-REP')
        cls.same_branch = make_user('ls_same@test.com', branch=cls.w.hyd.branch_name, employee_id='LS-SAME')
        cls.other_branch = make_user('ls_other@test.com', branch=cls.w.blr.branch_name, employee_id='LS-OTHER')

    def _stats(self, user, employee_id=None):
        params = {'employee_id': employee_id} if employee_id else {}
        return _client(user).get(reverse('leave-stats'), params)

    def test_other_branch_employee_is_not_found_for_branch_hr(self):
        self.assertEqual(self._stats(self.hr, 'LS-OTHER').status_code, 404)

    def test_other_branch_employee_is_not_found_for_a_manager(self):
        self.assertEqual(self._stats(self.manager, 'LS-OTHER').status_code, 404)

    def test_manager_cannot_read_a_same_branch_non_report(self):
        self.assertEqual(self._stats(self.manager, 'LS-SAME').status_code, 404)

    def test_branchless_hr_cannot_read_another_employees_stats(self):
        self.assertEqual(self._stats(self.hr_nobranch, 'LS-OTHER').status_code, 404)
        self.assertEqual(self._stats(self.hr_nobranch, 'LS-SAME').status_code, 404)

    def test_user_without_permission_is_refused(self):
        self.assertEqual(self._stats(self.w.emp_hyd, 'LS-SAME').status_code, 403)

    def test_same_branch_hr_and_manager_direct_report_still_work(self):
        self.assertEqual(self._stats(self.hr, 'LS-SAME').status_code, 200)
        self.assertEqual(self._stats(self.manager, 'LS-REP').status_code, 200)

    def test_an_employee_can_still_read_their_own_stats(self):
        self.assertEqual(self._stats(self.hr).status_code, 200)
        self.assertEqual(self._stats(self.hr, self.hr.employee_id).status_code, 200) if self.hr.employee_id else None

    def test_settings_edit_admin_and_superuser_keep_cross_branch_access(self):
        self.assertEqual(self._stats(self.admin, 'LS-OTHER').status_code, 200)
        self.assertEqual(self._stats(self.w.root, 'LS-OTHER').status_code, 200)
