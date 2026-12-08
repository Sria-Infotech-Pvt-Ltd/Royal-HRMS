"""A super admin approving L1 attendance on behalf of managers who have not signed off (apps.payroll.attendance_override).

Two managers each have a sign-off row on the cycle. The super admin may close L1 for whoever has not signed, with a reason, and
then give L2; each overridden row records who signed it, the managers are told, and HR without superuser still cannot do this.
"""
from __future__ import annotations

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog, User
from apps.notifications.models import Notification
from apps.payroll.models import ManagerAttendanceApproval, PayrollCycle, PayrollSettings
from apps.payroll.tests_attendance_approval_hr_bypass import _login, _make_branch

PASSWORD = 'TestPass123!'


class SuperAdminL1OverrideTests(TestCase):

    def setUp(self):
        cache.clear()
        PayrollSettings.objects.update_or_create(pk=1, defaults={'approval_levels': PayrollSettings.APPROVAL_L1_L2})
        self.branch = _make_branch('OVR1', 'Override Branch')
        branch = self.branch.branch_name
        self.hr = make_user('hr-ovr@test.com', password=PASSWORD, branch=branch,
                            role=make_role('hr_ovr_test', permission_codenames=['payroll.create', 'payroll.view', 'payroll.edit']))
        self.admin = make_user('admin-ovr@test.com', role=make_role('admin_ovr_test'), password=PASSWORD,
                               is_superuser=True, is_staff=True)
        manager_role = make_role('manager_ovr_test', can_manage_team=True)
        self.manager_a = make_user('manager-a-ovr@test.com', role=manager_role, password=PASSWORD, branch=branch)
        self.manager_b = make_user('manager-b-ovr@test.com', role=manager_role, password=PASSWORD, branch=branch)
        for number, manager in enumerate((self.manager_a, self.manager_b), start=1):
            make_user(f'report-{number}-ovr@test.com', role=make_role(f'employee_ovr_test_{number}'), password=PASSWORD,
                      branch=branch, employee_id=f'OVR00{number}', reporting_manager=manager,
                      onboarding_status=User.ONBOARDING_COMPLETE)
        hr_client = APIClient()
        _login(hr_client, self.hr.email)
        resp = hr_client.post(reverse('payroll-cycle-list'),
                              {'cycle_start': '2026-03-01', 'cycle_end': '2026-03-31', 'pay_date': '2026-04-01'}, format='json')
        assert resp.status_code == 201, resp.data
        self.cycle_id = resp.data['data']['id']
        self.admin_client = APIClient()
        _login(self.admin_client, self.admin.email)

    def _approve(self, client, level='L1', comment=''):
        return client.post(reverse('payroll-approve-attendance', args=[self.cycle_id]),
                           {'level': level, 'comment': comment}, format='json')

    def _summary(self, client):
        resp = client.get(reverse('payroll-attendance-summary', args=[self.cycle_id]))
        self.assertEqual(resp.status_code, 200, resp.data)
        return resp.data['data']['cycle']

    def test_precondition_two_open_manager_rows(self):
        self.assertEqual(ManagerAttendanceApproval.objects.filter(cycle_id=self.cycle_id, approved_at__isnull=True).count(), 2)

    def test_super_admin_closes_l1_for_the_managers_then_gives_l2(self):
        self.assertTrue(self._summary(self.admin_client)['l1_override_available'])

        resp = self._approve(self.admin_client, comment='Managers on leave this week')
        self.assertEqual(resp.status_code, 200, resp.data)
        cycle = PayrollCycle.objects.get(pk=self.cycle_id)
        self.assertEqual(cycle.attendance_approved_by_l1_id, self.admin.pk)
        self.assertEqual(cycle.status, PayrollCycle.STATUS_ATTENDANCE_PENDING, 'L1_L2: L2 is still needed.')
        for row in ManagerAttendanceApproval.objects.filter(cycle_id=self.cycle_id):
            self.assertIsNotNone(row.approved_at)
            self.assertEqual(row.approved_on_behalf_by_id, self.admin.pk)
            self.assertEqual(row.note, 'Managers on leave this week')

        entry = AuditLog.objects.get(action='payroll_attendance_l1_approved', object_id=str(self.cycle_id))
        self.assertEqual(entry.user_id, self.admin.pk)
        self.assertEqual(entry.changes['method'], 'super_admin_on_behalf')
        self.assertEqual(entry.changes['reason'], 'Managers on leave this week')
        self.assertCountEqual(entry.changes['on_behalf_of'], [str(self.manager_a.pk), str(self.manager_b.pk)])
        self.assertTrue(AuditLog.objects.filter(action='payroll_attendance_l1_complete', object_id=str(self.cycle_id)).exists())

        summary = self._summary(self.admin_client)
        self.assertFalse(summary['l1_override_available'])
        self.assertEqual({row['approved_on_behalf_by_name'] for row in summary['manager_approvals']}, {self.admin.full_name})

        l2 = self._approve(self.admin_client, level='L2', comment='Final sign-off')
        self.assertEqual(l2.status_code, 200, l2.data)
        cycle.refresh_from_db()
        self.assertEqual(cycle.attendance_approved_by_l2_id, self.admin.pk)
        self.assertEqual(cycle.status, PayrollCycle.STATUS_ATTENDANCE_APPROVED)

    def test_each_manager_is_told_with_the_reason(self):
        with self.captureOnCommitCallbacks(execute=True):
            self._approve(self.admin_client, comment='Managers on leave this week')
        for manager in (self.manager_a, self.manager_b):
            notice = Notification.objects.filter(user=manager, title='Attendance signed off on your behalf').first()
            self.assertIsNotNone(notice, manager.email)
            self.assertIn('Managers on leave this week', notice.message)
            self.assertEqual(notice.reference_id, str(self.cycle_id))

    def test_a_reason_is_required_and_nothing_changes_without_one(self):
        resp = self._approve(self.admin_client, comment='   ')
        self.assertEqual(resp.status_code, 400, resp.data)
        self.assertIsNone(PayrollCycle.objects.get(pk=self.cycle_id).attendance_approved_by_l1_id)
        self.assertFalse(ManagerAttendanceApproval.objects.filter(cycle_id=self.cycle_id, approved_at__isnull=False).exists())

    def test_only_rows_still_open_are_signed_for(self):
        manager_client = APIClient()
        _login(manager_client, self.manager_a.email)
        self.assertEqual(self._approve(manager_client).status_code, 200)

        resp = self._approve(self.admin_client, comment='Manager B is away')
        self.assertEqual(resp.status_code, 200, resp.data)
        row_a = ManagerAttendanceApproval.objects.get(cycle_id=self.cycle_id, manager=self.manager_a)
        row_b = ManagerAttendanceApproval.objects.get(cycle_id=self.cycle_id, manager=self.manager_b)
        self.assertIsNone(row_a.approved_on_behalf_by_id, 'Manager A signed their own row.')
        self.assertEqual(row_b.approved_on_behalf_by_id, self.admin.pk)
        entry = AuditLog.objects.get(action='payroll_attendance_l1_approved', object_id=str(self.cycle_id), user=self.admin)
        self.assertEqual(entry.changes['on_behalf_of'], [str(self.manager_b.pk)])

    def test_a_manager_cannot_sign_again_after_the_override(self):
        self._approve(self.admin_client, comment='Managers on leave this week')
        manager_client = APIClient()
        _login(manager_client, self.manager_a.email)
        resp = self._approve(manager_client)
        self.assertEqual(resp.status_code, 400, resp.data)
        self.assertEqual(PayrollCycle.objects.get(pk=self.cycle_id).attendance_approved_by_l1_id, self.admin.pk)

    def test_super_admin_with_their_own_open_row_signs_it_normally_first(self):
        make_user('report-3-ovr@test.com', role=make_role('employee_ovr_test_3'), password=PASSWORD,
                  branch=self.branch.branch_name, employee_id='OVR003', reporting_manager=self.admin,
                  onboarding_status=User.ONBOARDING_COMPLETE)
        ManagerAttendanceApproval.objects.create(cycle_id=self.cycle_id, manager=self.admin)
        self.assertFalse(self._summary(self.admin_client)['l1_override_available'], 'Their own sign-off comes first.')

        first = self._approve(self.admin_client, comment='My team is fine')
        self.assertEqual(first.status_code, 200, first.data)
        own = ManagerAttendanceApproval.objects.get(cycle_id=self.cycle_id, manager=self.admin)
        self.assertIsNotNone(own.approved_at)
        self.assertIsNone(own.approved_on_behalf_by_id)
        self.assertIsNone(PayrollCycle.objects.get(pk=self.cycle_id).attendance_approved_by_l1_id)

        self.assertTrue(self._summary(self.admin_client)['l1_override_available'])
        second = self._approve(self.admin_client, comment='Managers on leave this week')
        self.assertEqual(second.status_code, 200, second.data)
        self.assertEqual(PayrollCycle.objects.get(pk=self.cycle_id).attendance_approved_by_l1_id, self.admin.pk)

    def test_single_level_approval_unlocks_the_cycle_at_l1(self):
        PayrollSettings.objects.filter(pk=1).update(approval_levels=PayrollSettings.APPROVAL_L1)
        self.assertEqual(self._approve(self.admin_client, comment='Managers away').status_code, 200)
        self.assertEqual(PayrollCycle.objects.get(pk=self.cycle_id).status, PayrollCycle.STATUS_ATTENDANCE_APPROVED)

    def test_super_admin_l2_also_needs_a_reason(self):
        self.assertTrue(self._summary(self.admin_client)['reason_required'])
        self._approve(self.admin_client, comment='Managers on leave this week')
        resp = self._approve(self.admin_client, level='L2', comment='  ')
        self.assertEqual(resp.status_code, 400, resp.data)
        cycle = PayrollCycle.objects.get(pk=self.cycle_id)
        self.assertIsNone(cycle.attendance_approved_by_l2_id)
        self.assertEqual(cycle.status, PayrollCycle.STATUS_ATTENDANCE_PENDING)

    def test_managers_and_hr_keep_an_optional_note_within_the_limit(self):
        manager_client = APIClient()
        _login(manager_client, self.manager_a.email)
        self.assertFalse(self._summary(manager_client)['reason_required'])
        too_long = self._approve(manager_client, comment='x' * 1001)
        self.assertEqual(too_long.status_code, 400, too_long.data)
        self.assertEqual(self._approve(manager_client).status_code, 200, 'No note is needed from a manager.')

    def test_hr_without_superuser_still_waits_for_the_managers(self):
        hr_client = APIClient()
        _login(hr_client, self.hr.email)
        self.assertFalse(self._summary(hr_client)['l1_override_available'])
        resp = self._approve(hr_client, comment='Trying to approve for them')
        self.assertEqual(resp.status_code, 403, resp.data)
        self.assertFalse(ManagerAttendanceApproval.objects.filter(cycle_id=self.cycle_id, approved_at__isnull=False).exists())
