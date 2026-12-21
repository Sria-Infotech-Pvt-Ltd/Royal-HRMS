"""
payroll.attendance_signoff: branch HR's final (L2) attendance sign-off without payroll.edit.

Before this permission only payroll.edit holders could give the L2 sign-off, so a branch HR (who has no business editing or
running payroll) never saw the cycle the payroll wizard told them to sign. The holder must be able to sign their own branch's
cycle after L1, and nothing else: not another branch, not a company-wide cycle, not the L1 stand-in, not payroll settings.
"""
from __future__ import annotations

import datetime
from decimal import Decimal
from unittest import mock

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.attendance.models import AttendanceRecord
from apps.branch.models import Branch, City, State
from apps.payroll.models import ManagerAttendanceApproval, PayrollCycle, PayrollSettings
from apps.payroll.notifications import notify_l2_approval_required

PASSWORD = 'TestPass123!'
START, END, PAY = datetime.date(2026, 10, 25), datetime.date(2026, 11, 24), datetime.date(2026, 11, 30)


def _make_branch(code: str, name: str) -> Branch:
    state, _ = State.objects.get_or_create(code='KA', defaults={'name': 'Karnataka'})
    city, _ = City.objects.get_or_create(name='Bengaluru', state=state)
    return Branch.objects.create(
        branch_code=code, branch_name=name, address='Test Address', state=state, city=city,
        latitude=Decimal('12.9'), longitude=Decimal('77.6'), allowed_radius_meters=150,
    )


class BranchHrSignoffTests(TestCase):
    def setUp(self):
        cache.clear()
        PayrollSettings.objects.update_or_create(pk=1, defaults={'approval_levels': PayrollSettings.APPROVAL_L1_L2})
        self.branch_a = _make_branch('SIGNA', 'Signoff Branch A')
        self.branch_b = _make_branch('SIGNB', 'Signoff Branch B')
        signoff_role = make_role('branch_hr_signoff_test', permission_codenames=['payroll.attendance_signoff', 'leave.approve'])
        self.hr_a = make_user('hr-a@test.com', role=signoff_role, password=PASSWORD, branch=self.branch_a.branch_name)
        self.hr_b = make_user('hr-b@test.com', role=signoff_role, password=PASSWORD, branch=self.branch_b.branch_name)
        self.manager = make_user('mgr-a@test.com', role=make_role('mgr_signoff_test', can_manage_team=True), password=PASSWORD,
                                 branch=self.branch_a.branch_name)
        employee_role = make_role('emp_signoff_test')
        self.emp_a = make_user('emp-a@test.com', role=employee_role, password=PASSWORD, branch=self.branch_a.branch_name,
                               employee_id='SIGNA001')
        self.emp_b = make_user('emp-b@test.com', role=employee_role, password=PASSWORD, branch=self.branch_b.branch_name,
                               employee_id='SIGNB001')
        for employee in (self.emp_a, self.emp_b):
            AttendanceRecord.objects.create(employee=employee, date=START, status='present')

        self.cycle_a = self._cycle(self.branch_a, l1_done=True)
        self.cycle_b = self._cycle(self.branch_b, l1_done=True)
        self.client = APIClient()
        response = self.client.post(reverse('login'), {'email': 'hr-a@test.com', 'password': PASSWORD}, format='json')
        assert response.status_code == 200, response.data

    def _cycle(self, branch, *, l1_done: bool, with_manager_row: bool = True) -> PayrollCycle:
        cycle = PayrollCycle.objects.create(cycle_start=START, cycle_end=END, pay_date=PAY, branch=branch,
                                            status=PayrollCycle.STATUS_ATTENDANCE_PENDING, created_by=self.manager,
                                            # Only a run from before December 2026 waits for attendance sign-off.
                                            payroll_method=PayrollCycle.METHOD_ATTENDANCE_BASED)
        if with_manager_row:
            ManagerAttendanceApproval.objects.create(cycle=cycle, manager=self.manager,
                                                     approved_at=timezone.now() if l1_done else None)
        if l1_done:
            PayrollCycle.objects.filter(pk=cycle.pk).update(
                attendance_approved_by_l1=self.manager, attendance_l1_approved_at=timezone.now())
            cycle.refresh_from_db()
        return cycle

    def _approve(self, cycle, level='L2'):
        return self.client.post(reverse('payroll-approve-attendance', args=[cycle.pk]), {'level': level}, format='json')

    # ── what they see ──────────────────────────────────────────────────────────

    def test_pending_list_has_only_own_branch_cycles(self):
        response = self.client.get(reverse('payroll-pending-approval'))
        self.assertEqual(response.status_code, 200, response.data)
        ids = {row['id'] for row in response.data['data']}
        self.assertIn(str(self.cycle_a.pk), ids)
        self.assertNotIn(str(self.cycle_b.pk), ids)

    def test_cycle_awaits_them_only_once_l1_is_complete(self):
        PayrollCycle.objects.filter(pk=self.cycle_b.pk).delete()  # the other branch's cycle is not part of this check
        waiting_on_managers = self._cycle(self.branch_a, l1_done=False)
        rows = {row['id']: row for row in self.client.get(reverse('payroll-pending-approval')).data['data']}
        self.assertTrue(rows[str(self.cycle_a.pk)]['awaits_me'])
        self.assertFalse(rows[str(waiting_on_managers.pk)]['awaits_me'])

    def test_no_manager_cycle_is_not_counted_as_theirs(self):
        no_managers = self._cycle(self.branch_a, l1_done=False, with_manager_row=False)
        rows = {row['id']: row for row in self.client.get(reverse('payroll-pending-approval')).data['data']}
        self.assertFalse(rows[str(no_managers.pk)]['awaits_me'])

    def test_summary_shows_only_their_branch(self):
        response = self.client.get(reverse('payroll-attendance-summary', args=[self.cycle_a.pk]))
        self.assertEqual(response.status_code, 200, response.data)
        codes = {row['employee_id'] for row in response.data['data']['employees']}
        self.assertIn('SIGNA001', codes)
        self.assertNotIn('SIGNB001', codes)

    def test_summary_of_other_branch_cycle_is_refused(self):
        response = self.client.get(reverse('payroll-attendance-summary', args=[self.cycle_b.pk]))
        self.assertEqual(response.status_code, 403)

    def test_daily_view_limited_to_their_branch(self):
        own = self.client.get(reverse('payroll-employee-daily', args=[self.cycle_a.pk, self.emp_a.employee_id]))
        other = self.client.get(reverse('payroll-employee-daily', args=[self.cycle_a.pk, self.emp_b.employee_id]))
        self.assertEqual(own.status_code, 200, own.data)
        self.assertEqual(other.status_code, 403)

    # ── what they can do ───────────────────────────────────────────────────────

    def test_l2_sign_off_on_own_branch_cycle(self):
        response = self._approve(self.cycle_a)
        self.assertEqual(response.status_code, 200, response.data)
        self.cycle_a.refresh_from_db()
        self.assertEqual(self.cycle_a.status, PayrollCycle.STATUS_ATTENDANCE_APPROVED)
        self.assertEqual(self.cycle_a.attendance_approved_by_l2_id, self.hr_a.pk)

    def test_l2_sign_off_on_other_branch_cycle_is_refused(self):
        response = self._approve(self.cycle_b)
        self.assertEqual(response.status_code, 403)
        self.cycle_b.refresh_from_db()
        self.assertIsNone(self.cycle_b.attendance_approved_by_l2_id)

    def test_l2_sign_off_on_company_wide_cycle_is_refused(self):
        company_wide = self._cycle(None, l1_done=True)
        self.assertEqual(self._approve(company_wide).status_code, 403)

    def test_l2_still_needs_l1_first(self):
        waiting_on_managers = self._cycle(self.branch_a, l1_done=False)
        response = self._approve(waiting_on_managers)
        self.assertEqual(response.status_code, 400)
        waiting_on_managers.refresh_from_db()
        self.assertIsNone(waiting_on_managers.attendance_approved_by_l2_id)

    def test_cannot_stand_in_for_l1_when_no_managers(self):
        no_managers = self._cycle(self.branch_a, l1_done=False, with_manager_row=False)
        self.assertEqual(self._approve(no_managers, level='L1').status_code, 403)

    def test_cannot_change_payroll_settings(self):
        response = self.client.put(reverse('payroll-settings'), {'pay_day': 5}, format='json')
        self.assertEqual(response.status_code, 403)

    # ── who is told ────────────────────────────────────────────────────────────

    def test_ready_for_l2_notice_goes_to_branch_signoff_holder_only(self):
        with mock.patch('apps.payroll.notifications._notify') as notify, \
                mock.patch('apps.payroll.notifications._send_email'):
            notify_l2_approval_required(self.cycle_a)
        told = {call.args[0].pk for call in notify.call_args_list}
        self.assertIn(self.hr_a.pk, told)
        self.assertNotIn(self.hr_b.pk, told)
