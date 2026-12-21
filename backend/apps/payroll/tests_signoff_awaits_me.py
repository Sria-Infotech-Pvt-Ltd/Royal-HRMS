"""The pending payroll sign-off list marks each cycle with `awaits_me`, so the My Approvals overview can show a manager that a
payroll cycle needs their attendance sign-off (it used to show no count at all, and managers could not tell a payroll was
waiting on them). The flag follows AttendanceApprovalView's own rules: a manager's open row; for HR, L2 once L1 is complete, or
L1 itself when the cycle has no manager rows."""
from __future__ import annotations

import datetime
from decimal import Decimal
from types import SimpleNamespace

from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.branch.models import Branch, City, State
from apps.payroll.models import ManagerAttendanceApproval, PayrollCycle, PayrollSettings
from apps.payroll.signoff import awaits_signoff_from


def _cycle_state(*, l1: bool = False, l2: bool = False) -> SimpleNamespace:
    return SimpleNamespace(attendance_approved_by_l1_id=1 if l1 else None, attendance_approved_by_l2_id=1 if l2 else None)


class AwaitsSignoffRuleTests(SimpleTestCase):
    def test_own_open_row_awaits_the_manager(self):
        self.assertTrue(awaits_signoff_from(_cycle_state(), has_open_own_row=True, is_hr=False, has_manager_rows=True))

    def test_someone_without_a_row_who_is_not_hr_is_never_awaited(self):
        self.assertFalse(awaits_signoff_from(_cycle_state(l1=True), has_open_own_row=False, is_hr=False, has_manager_rows=True))

    def test_hr_is_not_awaited_while_managers_are_still_signing(self):
        self.assertFalse(awaits_signoff_from(_cycle_state(), has_open_own_row=False, is_hr=True, has_manager_rows=True))

    def test_hr_is_awaited_for_l2_once_l1_is_complete(self):
        self.assertTrue(awaits_signoff_from(_cycle_state(l1=True), has_open_own_row=False, is_hr=True, has_manager_rows=True))

    def test_hr_is_awaited_for_l1_when_the_cycle_has_no_manager_rows(self):
        self.assertTrue(awaits_signoff_from(_cycle_state(), has_open_own_row=False, is_hr=True, has_manager_rows=False))

    def test_nobody_is_awaited_once_l2_is_done(self):
        self.assertFalse(awaits_signoff_from(_cycle_state(l1=True, l2=True), has_open_own_row=False, is_hr=True, has_manager_rows=True))


class PendingSignoffListAwaitsMeTests(TestCase):
    def setUp(self):
        PayrollSettings.objects.update_or_create(pk=1, defaults={'approval_levels': PayrollSettings.APPROVAL_L1_L2})
        state, _ = State.objects.get_or_create(code='TG', defaults={'name': 'Telangana'})
        city, _ = City.objects.get_or_create(name='Hyderabad', state=state)
        self.branch = Branch.objects.create(
            branch_code='AWME1', branch_name='Awaits Me Branch', address='Test Address', state=state, city=city,
            latitude=Decimal('17.4'), longitude=Decimal('78.4'), allowed_radius_meters=150, geofencing_enabled=True,
        )
        hr_role = make_role('hr_awaits_me_test', permission_codenames=['payroll.view', 'payroll.edit'])
        self.hr_user = make_user('hr-awaits@test.com', role=hr_role, branch=self.branch.branch_name)
        self.manager = make_user('manager-awaits@test.com', role=make_role('manager_awaits_me_test'), branch=self.branch.branch_name)
        self.cycle = PayrollCycle.objects.create(
            cycle_start=datetime.date(2026, 3, 1), cycle_end=datetime.date(2026, 3, 31), pay_date=datetime.date(2026, 4, 1),
            branch=self.branch, status=PayrollCycle.STATUS_ATTENDANCE_PENDING, created_by=self.hr_user,
            payroll_method=PayrollCycle.METHOD_ATTENDANCE_BASED,  # only a run from before December 2026 waits for sign-off
        )
        self.row = ManagerAttendanceApproval.objects.create(cycle=self.cycle, manager=self.manager)

    def _awaits_me_by_cycle(self, user) -> dict:
        client = APIClient()
        client.force_authenticate(user=user)
        response = client.get(reverse('payroll-pending-approval'))
        self.assertEqual(response.status_code, 200, response.data)
        return {item['id']: item['awaits_me'] for item in response.data['data']}

    def test_manager_with_an_open_row_is_awaited(self):
        self.assertEqual(self._awaits_me_by_cycle(self.manager), {str(self.cycle.id): True})

    def test_hr_sees_the_cycle_but_is_not_awaited_while_the_manager_has_not_signed(self):
        self.assertEqual(self._awaits_me_by_cycle(self.hr_user), {str(self.cycle.id): False})

    def test_hr_is_awaited_once_every_manager_has_signed(self):
        self.row.approved_at = timezone.now()
        self.row.save(update_fields=['approved_at', 'updated_at'])
        self.cycle.attendance_approved_by_l1 = self.manager
        self.cycle.attendance_l1_approved_at = timezone.now()
        self.cycle.save(update_fields=['attendance_approved_by_l1', 'attendance_l1_approved_at', 'updated_at'])
        self.assertEqual(self._awaits_me_by_cycle(self.hr_user), {str(self.cycle.id): True})
        self.assertEqual(self._awaits_me_by_cycle(self.manager), {})

    def test_hr_is_awaited_on_a_cycle_without_manager_rows(self):
        self.row.delete()
        self.assertEqual(self._awaits_me_by_cycle(self.hr_user), {str(self.cycle.id): True})
