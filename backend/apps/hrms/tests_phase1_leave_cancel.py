"""Phase 1 remediation ATT-010: cancelling approved leave gives the days back and clears the On Leave attendance.

Before the fix an approved request could not be cancelled at all (only pending ones), so an employee who did not
take approved leave kept the deduction and the On Leave marks for good.
"""
import datetime
from decimal import Decimal
from unittest import mock

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog
from apps.accounts.tests_employee_scope import make_branch
from apps.attendance.models import AttendanceRecord
from apps.hrms.models import (
    DURATION_FULL, REQ_APPROVED, REQ_CANCELLED, REQ_PENDING, REQ_REJECTED, LeaveBalance, LeaveRequest,
)
from apps.hrms.views.leave_shared import _deduct_balance_safe, _sync_leave_attendance


def detail_url(leave_request):
    return reverse('leave-request-detail', kwargs={'request_id': str(leave_request.pk)})


class ApprovedLeaveCancelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cache.clear()
        cls.branch = make_branch('P1L-HYD', 'P1 Leave Hyderabad')
        cls.other_branch = make_branch('P1L-BLR', 'P1 Leave Bengaluru')
        approver_role = make_role('p1_leave_hr', permission_codenames=['leave.approve', 'leave.view', 'employees.view'])
        cls.employee = make_user('p1l-emp@example.com', employee_id='P1L1', branch=cls.branch.branch_name)
        cls.colleague = make_user('p1l-colleague@example.com', employee_id='P1L2', branch=cls.branch.branch_name)
        cls.hr = make_user('p1l-hr@example.com', approver_role, employee_id='P1L3', branch=cls.branch.branch_name)
        cls.other_hr = make_user('p1l-hr2@example.com', approver_role, employee_id='P1L4', branch=cls.other_branch.branch_name)

    def setUp(self):
        self.today = timezone.localdate()
        self.start = self.today + datetime.timedelta(days=10)
        self.balance = LeaveBalance.objects.create(
            employee=self.employee, leave_type='casual', year=self.start.year,
            total_days=Decimal('12.0'), used_days=Decimal('0'),
        )

    def approved_leave(self, days=2, start=None, **extra):
        start = start or self.start
        leave = LeaveRequest.objects.create(
            employee=self.employee, leave_type='casual', duration=DURATION_FULL, start_date=start,
            end_date=start + datetime.timedelta(days=days - 1), total_days=Decimal(days), reason='trip',
            status=REQ_PENDING, **extra,
        )
        # Approve it the way the approval view does, so the fixture carries the real deduction and attendance rows.
        self.assertIsNone(_deduct_balance_safe(leave))
        leave.status = REQ_APPROVED
        leave.save()
        _sync_leave_attendance(leave)
        self.balance.refresh_from_db()
        return leave

    def call(self, user, leave):
        client = APIClient()
        client.force_authenticate(user=user)
        return client.patch(detail_url(leave), {}, format='json')

    def test_employee_cancelling_approved_future_leave_restores_balance_and_attendance(self):
        leave = self.approved_leave(days=3)
        self.assertEqual(self.balance.used_days, Decimal('3.0'))
        self.assertEqual(AttendanceRecord.objects.filter(employee=self.employee, status='on_leave').count(), 3)

        response = self.call(self.employee, leave)

        self.assertEqual(response.status_code, 200, response.data)
        leave.refresh_from_db()
        self.balance.refresh_from_db()
        self.assertEqual(leave.status, REQ_CANCELLED)
        self.assertEqual(self.balance.used_days, Decimal('0.0'))
        self.assertEqual(AttendanceRecord.objects.filter(employee=self.employee, status='on_leave').count(), 0)
        entry = AuditLog.objects.get(action='leave_cancelled_after_approval', object_id=str(leave.pk))
        self.assertEqual(entry.user_id, self.employee.pk)
        self.assertEqual(entry.changes['days_restored'], 3.0)

    def test_in_scope_approver_can_cancel_for_the_employee(self):
        leave = self.approved_leave()
        response = self.call(self.hr, leave)
        self.assertEqual(response.status_code, 200, response.data)
        self.balance.refresh_from_db()
        self.assertEqual(self.balance.used_days, Decimal('0.0'))

    def test_cancel_restores_only_the_earned_part_when_some_days_were_loss_of_pay(self):
        leave = self.approved_leave(days=3, lop_days=Decimal('1.0'))
        self.balance.refresh_from_db()
        # Approval-time conversion is the view's job; here the deduction used the request as stored (2 earned days).
        deducted = self.balance.used_days
        self.assertEqual(deducted, Decimal('2.0'))
        self.assertEqual(self.call(self.employee, leave).status_code, 200)
        self.balance.refresh_from_db()
        self.assertEqual(self.balance.used_days, Decimal('0.0'))

    def test_balance_never_goes_below_zero(self):
        leave = self.approved_leave(days=2)
        LeaveBalance.objects.filter(pk=self.balance.pk).update(used_days=Decimal('1.0'))
        self.assertEqual(self.call(self.employee, leave).status_code, 200)
        self.balance.refresh_from_db()
        self.assertEqual(self.balance.used_days, Decimal('0.0'))

    def test_a_punched_attendance_day_is_not_deleted(self):
        leave = self.approved_leave(days=2)
        AttendanceRecord.objects.filter(employee=self.employee, date=self.start).update(
            first_punch_in=datetime.time(9, 0), status='present')
        self.assertEqual(self.call(self.employee, leave).status_code, 200)
        self.assertTrue(AttendanceRecord.objects.filter(employee=self.employee, date=self.start).exists())
        self.assertFalse(AttendanceRecord.objects.filter(employee=self.employee, status='on_leave').exists())

    def test_leave_that_has_started_cannot_be_cancelled(self):
        leave = self.approved_leave(days=2, start=self.today)
        response = self.call(self.employee, leave)
        self.assertEqual(response.status_code, 409, response.data)
        leave.refresh_from_db()
        self.balance.refresh_from_db()
        self.assertEqual(leave.status, REQ_APPROVED)
        self.assertEqual(self.balance.used_days, Decimal('2.0'))

    def test_another_employee_cannot_cancel(self):
        leave = self.approved_leave()
        response = self.call(self.colleague, leave)
        self.assertEqual(response.status_code, 403, response.data)
        leave.refresh_from_db()
        self.assertEqual(leave.status, REQ_APPROVED)

    def test_approver_from_another_branch_cannot_cancel(self):
        leave = self.approved_leave()
        response = self.call(self.other_hr, leave)
        self.assertIn(response.status_code, (403, 404), response.data)
        leave.refresh_from_db()
        self.assertEqual(leave.status, REQ_APPROVED)

    def test_rejected_and_already_cancelled_requests_are_not_touched(self):
        for state in (REQ_REJECTED, REQ_CANCELLED):
            leave = LeaveRequest.objects.create(
                employee=self.employee, leave_type='casual', duration=DURATION_FULL, start_date=self.start,
                end_date=self.start, total_days=Decimal('1'), reason='x', status=state)
            response = self.call(self.employee, leave)
            self.assertEqual(response.status_code, 400, response.data)
        self.balance.refresh_from_db()
        self.assertEqual(self.balance.used_days, Decimal('0'))

    def test_pending_cancel_still_works_and_does_not_touch_balance(self):
        leave = LeaveRequest.objects.create(
            employee=self.employee, leave_type='casual', duration=DURATION_FULL, start_date=self.start,
            end_date=self.start, total_days=Decimal('1'), reason='x', status=REQ_PENDING)
        self.assertEqual(self.call(self.employee, leave).status_code, 200)
        self.balance.refresh_from_db()
        self.assertEqual(self.balance.used_days, Decimal('0'))

    def test_second_cancel_does_not_restore_twice(self):
        leave = self.approved_leave(days=2)
        self.assertEqual(self.call(self.employee, leave).status_code, 200)
        self.assertEqual(self.call(self.employee, leave).status_code, 400)
        self.balance.refresh_from_db()
        self.assertEqual(self.balance.used_days, Decimal('0.0'))

    def test_failure_midway_rolls_everything_back(self):
        leave = self.approved_leave(days=2)
        client = APIClient()
        client.force_authenticate(user=self.employee)
        client.raise_request_exception = False
        with mock.patch('apps.hrms.services_leave_cancel.AuditLog.objects.create', side_effect=RuntimeError('audit down')):
            response = client.patch(detail_url(leave), {}, format='json')
        self.assertGreaterEqual(response.status_code, 500)
        leave.refresh_from_db()
        self.balance.refresh_from_db()
        self.assertEqual(leave.status, REQ_APPROVED)
        self.assertEqual(self.balance.used_days, Decimal('2.0'))
        self.assertEqual(AttendanceRecord.objects.filter(employee=self.employee, status='on_leave').count(), 2)
