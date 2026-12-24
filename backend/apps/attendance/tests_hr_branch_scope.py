"""ATT-002 regression: HR attendance single-record endpoints must be branch-scoped.

Before the fix `_manager_can_access_employee` returned True for every user who was not manager-scoped, so HR in branch A could read
(calendar, record detail) or edit (record PATCH) branch B's attendance by changing the employee/record id. The rule is now:
settings.edit = unrestricted (as in the list views), manager = direct reports, everyone else = same branch (core.access).
"""
from __future__ import annotations

import datetime

from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.tests_employee_scope import build_world
from apps.attendance.models import AttendanceRecord

ATTENDANCE_PERMISSIONS = ['attendance.view', 'attendance.create', 'employees.view']


def _client(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


class HrAttendanceBranchScopeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.w = build_world()
        cls.today = datetime.date.today()
        cls.hr_role = make_role('att_scope_hr', permission_codenames=ATTENDANCE_PERMISSIONS)
        cls.hr = make_user('att_scope_hr@test.com', role=cls.hr_role, branch=cls.w.hyd.branch_name)
        cls.hr_nobranch = make_user('att_scope_hr_nb@test.com', role=cls.hr_role, branch='')
        cls.admin = make_user('att_scope_admin@test.com', role=make_role('att_scope_admin', permission_codenames=['settings.edit', *ATTENDANCE_PERMISSIONS]), branch=cls.w.hyd.branch_name)
        cls.manager = make_user('att_scope_mgr@test.com', role=make_role('att_scope_mgr', permission_codenames=ATTENDANCE_PERMISSIONS, can_manage_team=True), branch=cls.w.hyd.branch_name)
        cls.own = cls.w.emp_hyd
        cls.report = make_user('att_scope_report@test.com', branch=cls.w.hyd.branch_name, reporting_manager=cls.manager)
        cls.other = cls.w.emp_blr
        cls.own_record = AttendanceRecord.objects.create(employee=cls.own, date=cls.today)
        cls.other_record = AttendanceRecord.objects.create(employee=cls.other, date=cls.today)

    def _calendar(self, user, employee):
        return _client(user).get(reverse('hr-employee-month-calendar'), {'employee_id': str(employee.pk), 'month': self.today.strftime('%Y-%m')})

    def _detail(self, user, record):
        return _client(user).get(reverse('hr-attendance-detail', kwargs={'pk': record.pk}))

    def _edit(self, user, record):
        return _client(user).patch(reverse('hr-attendance-detail', kwargs={'pk': record.pk}), {'status': 'present', 'clock_in': '09:30:00', 'reason': 'regression test'}, format='json')

    # -- the reproduced failure: other-branch access must now be refused -------------------------------------------------
    def test_calendar_other_branch_is_refused(self):
        self.assertEqual(self._calendar(self.hr, self.other).status_code, 403)

    def test_record_detail_other_branch_is_not_found(self):
        self.assertEqual(self._detail(self.hr, self.other_record).status_code, 404)

    def test_record_edit_other_branch_is_not_found_and_does_not_change_the_record(self):
        before = AttendanceRecord.objects.get(pk=self.other_record.pk).status
        self.assertEqual(self._edit(self.hr, self.other_record).status_code, 404)
        self.assertEqual(AttendanceRecord.objects.get(pk=self.other_record.pk).status, before)

    # -- negative: no branch at all is default-deny --------------------------------------------------------------------
    def test_hr_without_a_branch_is_refused(self):
        self.assertEqual(self._calendar(self.hr_nobranch, self.own).status_code, 403)
        self.assertEqual(self._detail(self.hr_nobranch, self.own_record).status_code, 404)

    # -- legitimate access is preserved ---------------------------------------------------------------------------------
    def test_same_branch_hr_still_works(self):
        self.assertEqual(self._calendar(self.hr, self.own).status_code, 200)
        self.assertEqual(self._detail(self.hr, self.own_record).status_code, 200)
        edit = self._edit(self.hr, self.own_record)
        self.assertEqual(edit.status_code, 200, edit.data)

    def test_settings_edit_admin_and_superuser_keep_cross_branch_access(self):
        for user in (self.admin, self.w.root):
            self.assertEqual(self._calendar(user, self.other).status_code, 200, user.email)
            self.assertEqual(self._detail(user, self.other_record).status_code, 200, user.email)

    def test_manager_is_limited_to_direct_reports(self):
        self.assertEqual(self._calendar(self.manager, self.report).status_code, 200)
        self.assertEqual(self._calendar(self.manager, self.own).status_code, 403)
