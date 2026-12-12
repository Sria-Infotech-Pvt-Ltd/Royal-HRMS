"""
Regression tests for the "Attendance Approval" HR/Admin bypass bug.

With PayrollSettings.approval_levels = L1_L2 but no employee having a
reporting_manager with can_manage_team rights, a payroll cycle's
attendance_pending status was permanently stuck: GET
/payroll/cycles/pending-approval/ returned [] even for Admin/HR, because
the view only matched cycles where the LOGGED-IN user had an assigned,
unapproved ManagerAttendanceApproval row — a superuser/HR account never
has one of those, so nobody could ever see the cycle to approve it.

Covers both halves of the acceptance criteria: (a) no managers configured
-> Admin/HR sees the cycle, can approve both L1 and L2, cycle unlocks;
(b) managers ARE configured -> the existing per-manager approval flow is
unchanged.

Since December 2026 payroll does not depend on attendance: a run created now is
ready to calculate at once (tests_attendance_independent_payroll). The sign-off
endpoints still serve a run created before that, so these tests build one the
way creating a run did then (_create_legacy_waiting_cycle).
"""
from __future__ import annotations

import datetime
from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog, User
from apps.branch.models import Branch, City, State
from apps.payroll.models import ManagerAttendanceApproval, PayrollCycle, PayrollSettings


def _login(client: APIClient, email: str, password: str = 'TestPass123!'):
    resp = client.post(reverse('login'), {'email': email, 'password': password}, format='json')
    assert resp.status_code == 200, resp.data
    return resp


def _create_legacy_waiting_cycle(created_by, branch: Branch | None) -> str:
    """A March 2026 run created before payroll stopped depending on attendance: attendance based and waiting for the
    managers' attendance sign-off, with a sign-off row for each reporting manager of a payroll-eligible employee and the
    sign-off notice sent, which is what creating a run did then. Returns its id as a string, as the create response gave it."""
    from apps.payroll.notifications import notify_l1_approval_required
    from apps.payroll.views.shared import _cycle_attendance_managers

    cycle = PayrollCycle.objects.create(
        cycle_start=datetime.date(2026, 3, 1), cycle_end=datetime.date(2026, 3, 31), pay_date=datetime.date(2026, 4, 1),
        branch=branch, created_by=created_by,
        status=PayrollCycle.STATUS_ATTENDANCE_PENDING, payroll_method=PayrollCycle.METHOD_ATTENDANCE_BASED,
    )
    ManagerAttendanceApproval.objects.bulk_create(
        [ManagerAttendanceApproval(cycle=cycle, manager=manager) for manager in _cycle_attendance_managers(cycle)],
    )
    notify_l1_approval_required(cycle)
    return str(cycle.pk)


def _make_branch(code: str, name: str) -> Branch:
    state, _ = State.objects.get_or_create(code='TG', defaults={'name': 'Telangana'})
    city, _ = City.objects.get_or_create(name='Hyderabad', state=state)
    return Branch.objects.create(
        branch_code=code, branch_name=name, address='Test Address',
        state=state, city=city,
        latitude=Decimal('17.4'), longitude=Decimal('78.4'),
        allowed_radius_meters=150, geofencing_enabled=True,
    )


class NoManagersConfiguredHrBypassTests(TestCase):
    """Acceptance case 1: no managers configured -> Admin sees the cycle,
    can approve it, and the cycle unlocks (status -> attendance_approved)."""

    def setUp(self):
        cache.clear()
        self.client = APIClient()
        PayrollSettings.objects.update_or_create(
            pk=1, defaults={'approval_levels': PayrollSettings.APPROVAL_L1_L2},
        )
        self.branch = _make_branch('NOMGR1', 'No Manager Branch')
        hr_role = make_role('hr_nomgr_test', permission_codenames=['payroll.create', 'payroll.view', 'payroll.edit'])
        self.hr_user = make_user(
            'hr-nomgr@test.com', role=hr_role, password='TestPass123!', branch=self.branch.branch_name,
        )
        # A payroll-eligible employee with NO reporting_manager at all --
        # _cycle_attendance_managers() seeds zero ManagerAttendanceApproval
        # rows for this cycle, the exact "no managers configured" case.
        make_user(
            'employee-nomgr@test.com', role=make_role('employee_nomgr_test'), password='TestPass123!',
            branch=self.branch.branch_name, employee_id='NOMGR001',
            onboarding_status=User.ONBOARDING_COMPLETE,  # payroll only counts onboarded employees (User.onboarded_q())
        )
        _login(self.client, 'hr-nomgr@test.com')
        self.cycle_id = _create_legacy_waiting_cycle(self.hr_user, self.branch)

    def test_cycle_has_zero_manager_rows(self):
        self.assertEqual(
            ManagerAttendanceApproval.objects.filter(cycle_id=self.cycle_id).count(), 0,
        )

    def test_hr_sees_cycle_in_pending_approval_list(self):
        resp = self.client.get(reverse('payroll-pending-approval'))
        self.assertEqual(resp.status_code, 200, resp.data)
        ids = [c['id'] for c in resp.data['data']]
        self.assertIn(str(self.cycle_id), ids)

    def test_superuser_also_sees_cycle_in_pending_approval_list(self):
        # The actual reported bug: a superuser satisfies _is_manager() too
        # (is_superuser check), which previously routed them into the
        # manager-only branch that never matches them.
        admin = make_user(
            'admin-nomgr@test.com', role=make_role('admin_nomgr_test'), password='TestPass123!',
            is_superuser=True, is_staff=True,
        )
        client = APIClient()
        _login(client, 'admin-nomgr@test.com')
        resp = client.get(reverse('payroll-pending-approval'))
        self.assertEqual(resp.status_code, 200, resp.data)
        ids = [c['id'] for c in resp.data['data']]
        self.assertIn(str(self.cycle_id), ids)

    def test_hr_can_approve_l1_directly_with_no_managers(self):
        resp = self.client.post(
            reverse('payroll-approve-attendance', args=[self.cycle_id]),
            {'level': 'L1', 'comment': 'No managers configured'},
            format='json',
        )
        self.assertEqual(resp.status_code, 200, resp.data)
        cycle = PayrollCycle.objects.get(pk=self.cycle_id)
        self.assertIsNotNone(cycle.attendance_approved_by_l1_id)
        self.assertIsNotNone(cycle.attendance_l1_approved_at)
        # L1_L2 is configured, so status must NOT jump straight to approved.
        self.assertEqual(cycle.status, PayrollCycle.STATUS_ATTENDANCE_PENDING)
        self.assertIsNotNone(cycle.hr_self_approved_at, 'HR standing in for a non-existent L1 should be recorded as a self-approval.')
        self.assertTrue(
            AuditLog.objects.filter(
                action='payroll_attendance_l1_approved', object_id=str(self.cycle_id),
                changes__method='hr_direct_no_managers',
            ).exists(),
        )

    def test_full_hr_approval_unlocks_cycle(self):
        l1 = self.client.post(
            reverse('payroll-approve-attendance', args=[self.cycle_id]), {'level': 'L1'}, format='json',
        )
        self.assertEqual(l1.status_code, 200, l1.data)
        l2 = self.client.post(
            reverse('payroll-approve-attendance', args=[self.cycle_id]),
            {'level': 'L2', 'self_approve': True}, format='json',
        )
        self.assertEqual(l2.status_code, 200, l2.data)
        cycle = PayrollCycle.objects.get(pk=self.cycle_id)
        self.assertEqual(cycle.status, PayrollCycle.STATUS_ATTENDANCE_APPROVED)
        self.assertIsNotNone(cycle.hr_self_approved_at)

    def test_non_hr_non_manager_still_cannot_approve(self):
        employee = make_user(
            'plain-nomgr@test.com', role=make_role('plain_nomgr_test'), password='TestPass123!',
        )
        client = APIClient()
        _login(client, 'plain-nomgr@test.com')
        resp = client.post(
            reverse('payroll-approve-attendance', args=[self.cycle_id]), {'level': 'L1'}, format='json',
        )
        self.assertEqual(resp.status_code, 403)


class ManagersConfiguredExistingFlowTests(TestCase):
    """Acceptance case 2: managers ARE configured -> existing per-manager
    approval flow is unaffected by the HR-bypass changes."""

    def setUp(self):
        cache.clear()
        self.client = APIClient()
        PayrollSettings.objects.update_or_create(
            pk=1, defaults={'approval_levels': PayrollSettings.APPROVAL_L1_L2},
        )
        self.branch = _make_branch('MGR1', 'Has Manager Branch')
        hr_role = make_role('hr_mgr_test', permission_codenames=['payroll.create', 'payroll.view', 'payroll.edit'])
        manager_role = make_role('manager_mgr_test', can_manage_team=True)
        self.hr_user = make_user(
            'hr-mgr@test.com', role=hr_role, password='TestPass123!', branch=self.branch.branch_name,
        )
        self.manager = make_user(
            'manager-mgr@test.com', role=manager_role, password='TestPass123!', branch=self.branch.branch_name,
        )
        make_user(
            'report-mgr@test.com', role=make_role('employee_mgr_test'), password='TestPass123!',
            branch=self.branch.branch_name, employee_id='MGR001', reporting_manager=self.manager,
            onboarding_status=User.ONBOARDING_COMPLETE,  # payroll only counts onboarded employees (User.onboarded_q())
        )
        _login(self.client, 'hr-mgr@test.com')
        self.cycle_id = _create_legacy_waiting_cycle(self.hr_user, self.branch)

    def test_cycle_has_a_manager_row(self):
        self.assertEqual(
            ManagerAttendanceApproval.objects.filter(cycle_id=self.cycle_id).count(), 1,
        )

    def test_manager_sees_only_their_own_pending_cycle(self):
        client = APIClient()
        _login(client, 'manager-mgr@test.com')
        resp = client.get(reverse('payroll-pending-approval'))
        self.assertEqual(resp.status_code, 200, resp.data)
        ids = [c['id'] for c in resp.data['data']]
        self.assertIn(str(self.cycle_id), ids)

    def test_hr_still_sees_cycle_alongside_manager(self):
        # HR's own visibility must still include cycles that DO have real
        # manager rows -- the fix must not narrow existing HR visibility.
        resp = self.client.get(reverse('payroll-pending-approval'))
        self.assertEqual(resp.status_code, 200, resp.data)
        ids = [c['id'] for c in resp.data['data']]
        self.assertIn(str(self.cycle_id), ids)

    def test_hr_cannot_bypass_l1_when_a_manager_row_exists(self):
        # The HR-direct-L1 fallback must only fire when there are ZERO
        # manager rows -- with one configured, HR has no row of their own
        # and must be refused, not silently approve on the manager's behalf.
        resp = self.client.post(
            reverse('payroll-approve-attendance', args=[self.cycle_id]), {'level': 'L1'}, format='json',
        )
        self.assertEqual(resp.status_code, 403, resp.data)

    def test_manager_approval_completes_l1_normally(self):
        client = APIClient()
        _login(client, 'manager-mgr@test.com')
        resp = client.post(
            reverse('payroll-approve-attendance', args=[self.cycle_id]), {'level': 'L1'}, format='json',
        )
        self.assertEqual(resp.status_code, 200, resp.data)
        cycle = PayrollCycle.objects.get(pk=self.cycle_id)
        self.assertIsNotNone(cycle.attendance_approved_by_l1_id)
        self.assertIsNone(cycle.hr_self_approved_at, 'A real manager approving their own row is not an HR self-approval.')
        self.assertEqual(cycle.status, PayrollCycle.STATUS_ATTENDANCE_PENDING)

        l2 = self.client.post(
            reverse('payroll-approve-attendance', args=[self.cycle_id]), {'level': 'L2'}, format='json',
        )
        self.assertEqual(l2.status_code, 200, l2.data)
        cycle.refresh_from_db()
        self.assertEqual(cycle.status, PayrollCycle.STATUS_ATTENDANCE_APPROVED)
        self.assertIsNone(cycle.hr_self_approved_at, 'A normal L2 approval without self_approve must not set hr_self_approved_at.')


class ReportingManagerWithoutTeamSeatTests(TestCase):
    """A reporting manager whose seat is NOT a team-manager seat (can_manage_team=False) is still given a sign-off row — the
    cycle waits on them and they are emailed every day — so they must be able to see the cycle, their own team's attendance,
    and approve. Before the fix the list and summary refused them, so the email pointed at a screen with nothing on it."""

    def setUp(self):
        cache.clear()
        PayrollSettings.objects.update_or_create(pk=1, defaults={'approval_levels': PayrollSettings.APPROVAL_L1_L2})
        self.branch = _make_branch('RMNS1', 'Reporting Manager Branch')
        hr = make_user(
            'hr-rmns@test.com', role=make_role('hr_rmns_test', permission_codenames=['payroll.create', 'payroll.view', 'payroll.edit']),
            password='TestPass123!', branch=self.branch.branch_name,
        )
        self.manager = make_user(
            'manager-rmns@test.com', role=make_role('plain_manager_rmns_test', permission_codenames=['leave.approve']),
            password='TestPass123!', branch=self.branch.branch_name,
        )
        self.report = make_user(
            'report-rmns@test.com', role=make_role('employee_rmns_test'), password='TestPass123!',
            branch=self.branch.branch_name, employee_id='RMNS001', reporting_manager=self.manager,
            onboarding_status=User.ONBOARDING_COMPLETE,
        )
        self.other = make_user(
            'other-rmns@test.com', role=make_role('other_rmns_test'), password='TestPass123!',
            branch=self.branch.branch_name, employee_id='RMNS002', onboarding_status=User.ONBOARDING_COMPLETE,
        )
        self.cycle_id = _create_legacy_waiting_cycle(hr, self.branch)
        self.client = APIClient()
        _login(self.client, self.manager.email)

    def test_precondition_row_exists_although_the_seat_cannot_manage_a_team(self):
        from core.access import can_manage_team
        self.assertFalse(can_manage_team(self.manager))
        self.assertTrue(ManagerAttendanceApproval.objects.filter(cycle_id=self.cycle_id, manager=self.manager).exists())

    def test_the_cycle_is_listed_for_them(self):
        resp = self.client.get(reverse('payroll-pending-approval'))
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertIn(str(self.cycle_id), [c['id'] for c in resp.data['data']])

    def test_summary_shows_only_their_own_reportees(self):
        from apps.attendance.models import AttendanceRecord
        for employee in (self.report, self.other):
            AttendanceRecord.objects.create(employee=employee, date=datetime.date(2026, 3, 2), status='present')
        resp = self.client.get(reverse('payroll-attendance-summary', args=[self.cycle_id]))
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual([e['employee_id'] for e in resp.data['data']['employees']], ['RMNS001'])
        self.assertTrue(resp.data['data']['cycle']['current_user_pending'])

    def test_daily_drill_down_is_limited_to_their_reportees(self):
        own = self.client.get(reverse('payroll-employee-daily', args=[self.cycle_id, 'RMNS001']))
        self.assertEqual(own.status_code, 200, own.data)
        other = self.client.get(reverse('payroll-employee-daily', args=[self.cycle_id, 'RMNS002']))
        self.assertEqual(other.status_code, 403)

    def test_they_can_approve_and_l1_completes(self):
        resp = self.client.post(reverse('payroll-approve-attendance', args=[self.cycle_id]), {'level': 'L1'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertIsNotNone(PayrollCycle.objects.get(pk=self.cycle_id).attendance_approved_by_l1_id)
        # Once approved, the cycle is no longer waiting on them.
        listed = self.client.get(reverse('payroll-pending-approval'))
        self.assertNotIn(str(self.cycle_id), [c['id'] for c in listed.data['data']])

    def test_someone_with_no_assignment_gets_an_empty_list_and_no_summary(self):
        client = APIClient()
        _login(client, self.other.email)
        listed = client.get(reverse('payroll-pending-approval'))
        self.assertEqual(listed.status_code, 200, listed.data)
        self.assertEqual(listed.data['data'], [])
        summary = client.get(reverse('payroll-attendance-summary', args=[self.cycle_id]))
        self.assertEqual(summary.status_code, 403)

    def test_the_bell_notice_is_flagged_for_the_approver(self):
        from apps.notifications.models import Notification
        notice = Notification.objects.filter(user=self.manager, notification_type='payroll_approval').first()
        self.assertIsNotNone(notice)
        self.assertTrue(notice.is_for_approver)

    def test_token_claim_opens_approvals_only_while_a_signoff_waits_on_them(self):
        from apps.accounts.tokens import _volatile_claims
        self.assertTrue(_volatile_claims(self.manager)['has_payroll_signoff'])
        self.assertFalse(_volatile_claims(self.other)['has_payroll_signoff'])
        self.client.post(reverse('payroll-approve-attendance', args=[self.cycle_id]), {'level': 'L1'}, format='json')
        self.assertFalse(_volatile_claims(self.manager)['has_payroll_signoff'])

    def test_daily_reminder_goes_only_to_managers_with_a_signoff_waiting(self):
        from datetime import timedelta
        from unittest import mock

        from django.utils import timezone

        from apps.payroll.tasks import send_payroll_approval_reminders

        PayrollCycle.objects.filter(pk=self.cycle_id).update(created_at=timezone.now() - timedelta(days=2))
        with mock.patch('apps.payroll.notifications._send_email') as send_email, mock.patch('apps.payroll.notifications._notify'):
            send_payroll_approval_reminders()
            self.assertEqual([c.args[0] for c in send_email.call_args_list], [self.manager])
            self.assertIn('signoff_link', send_email.call_args.args[2])

            # Once they have approved there is nothing waiting on them, so the reminder sends no more emails. The approval click
            # itself emails HR (their second approval is now due), so the recorded emails are cleared after it, not before.
            self.client.post(reverse('payroll-approve-attendance', args=[self.cycle_id]), {'level': 'L1'}, format='json')
            send_email.reset_mock()
            send_payroll_approval_reminders()
            send_email.assert_not_called()
