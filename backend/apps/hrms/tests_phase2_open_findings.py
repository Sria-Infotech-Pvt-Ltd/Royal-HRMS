"""Phase 2 remediation: ATT-016 (two-stage leave approval needs two people), PAY-034 (statutory configuration is not for
every employee) and UX-1 (an invalid receipt upload shows a plain message, not a raw ErrorDetail repr)."""
import datetime
from decimal import Decimal

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.tests_employee_scope import make_branch
from apps.branch.models import State
from apps.hrms.models import (
    DURATION_FULL, REQ_APPROVED, REQ_L2_PENDING, REQ_PENDING, LeaveBalance, LeaveRequest,
)
from apps.payroll.models import StatutoryConfig
from core.responses import validation_message
from rest_framework import serializers


def api(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


class TwoStageLeaveApprovalTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cache.clear()
        cls.branch = make_branch('P2L-HYD', 'P2 Leave Hyderabad')
        approver_role = make_role('p2_leave_approver', permission_codenames=['leave.approve', 'leave.view', 'employees.view'])
        admin_role = make_role('p2_leave_admin', permission_codenames=['leave.approve', 'leave.view', 'settings.edit'])
        cls.manager = make_user('p2l-manager@example.com', approver_role, employee_id='P2L1', branch=cls.branch.branch_name)
        cls.hr = make_user('p2l-hr@example.com', approver_role, employee_id='P2L2', branch=cls.branch.branch_name)
        cls.admin = make_user('p2l-admin@example.com', admin_role, employee_id='P2L3', branch=cls.branch.branch_name)
        cls.employee = make_user('p2l-emp@example.com', employee_id='P2L4', branch=cls.branch.branch_name)

    def waiting_request(self, l1, l2):
        start = timezone.localdate() + datetime.timedelta(days=10)
        LeaveBalance.objects.get_or_create(employee=self.employee, leave_type='casual', year=start.year,
                                           defaults={'total_days': Decimal('12'), 'used_days': Decimal('0')})
        return LeaveRequest.objects.create(
            employee=self.employee, leave_type='casual', duration=DURATION_FULL, start_date=start, end_date=start,
            total_days=Decimal('1'), reason='x', status=REQ_PENDING, l1_approver=l1, l2_approver=l2)

    def decide(self, user, leave):
        return api(user).post(reverse('leave-request-approve', kwargs={'request_id': str(leave.pk)}),
                              {'action': 'approve'}, format='json')

    def test_the_same_admin_cannot_approve_both_stages(self):
        leave = self.waiting_request(l1=None, l2=self.hr)
        # The admin overrides L1 (not the designated L1), then tries to take L2 as well.
        first = self.decide(self.admin, leave)
        self.assertEqual(first.status_code, 200, first.data)
        leave.refresh_from_db()
        self.assertEqual(leave.status, REQ_L2_PENDING)
        second = self.decide(self.admin, leave)
        self.assertEqual(second.status_code, 403, second.data)
        leave.refresh_from_db()
        self.assertEqual(leave.status, REQ_L2_PENDING)

    def test_a_different_person_completes_the_second_stage(self):
        leave = self.waiting_request(l1=self.manager, l2=self.hr)
        self.assertEqual(self.decide(self.manager, leave).status_code, 200)
        done = self.decide(self.hr, leave)
        self.assertEqual(done.status_code, 200, done.data)
        leave.refresh_from_db()
        self.assertEqual(leave.status, REQ_APPROVED)

    def test_a_different_admin_can_still_take_the_second_stage_as_override(self):
        other_admin = make_user('p2l-admin2@example.com', make_role('p2_leave_admin2', permission_codenames=[
            'leave.approve', 'settings.edit']), employee_id='P2L5', branch=self.branch.branch_name)
        leave = self.waiting_request(l1=self.manager, l2=self.hr)
        self.assertEqual(self.decide(self.manager, leave).status_code, 200)
        self.assertEqual(self.decide(other_admin, leave).status_code, 200)

    def test_when_the_request_names_one_person_for_both_stages_it_still_completes(self):
        leave = self.waiting_request(l1=self.hr, l2=self.hr)
        self.assertEqual(self.decide(self.hr, leave).status_code, 200)
        self.assertEqual(self.decide(self.hr, leave).status_code, 200)
        leave.refresh_from_db()
        self.assertEqual(leave.status, REQ_APPROVED)


class StatutoryConfigReadTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        state = State.objects.get_or_create(code='TG', defaults={'name': 'Telangana'})[0]
        cls.config = StatutoryConfig.objects.filter(state=state).first() or StatutoryConfig.objects.create(state=state)
        cls.state = state
        cls.employee = make_user('p2s-emp@example.com', employee_id='P2S1')
        cls.finance = make_user('p2s-fin@example.com', make_role('p2_payroll_viewer', permission_codenames=['payroll.view']),
                                employee_id='P2S2')
        cls.settings_admin = make_user('p2s-admin@example.com', make_role('p2_settings_admin', permission_codenames=['settings.edit']),
                                       employee_id='P2S3')

    def urls(self):
        # statutory-by-state is left out: its route takes a UUID but State ids are integers, so it cannot be reached for a real State.
        return [reverse('statutory-list'), reverse('statutory-detail', kwargs={'pk': self.config.pk})]

    def test_a_plain_employee_cannot_read_any_statutory_endpoint(self):
        for url in self.urls():
            self.assertEqual(api(self.employee).get(url).status_code, 403, url)

    def test_payroll_and_settings_roles_still_can(self):
        for user in (self.finance, self.settings_admin):
            for url in self.urls():
                self.assertEqual(api(user).get(url).status_code, 200, (user.email, url))

    def test_anonymous_is_still_refused(self):
        self.assertIn(APIClient().get(reverse('statutory-list')).status_code, (401, 403))


class ReceiptErrorMessageTests(TestCase):
    def test_an_invalid_receipt_shows_a_plain_message(self):
        employee = make_user('p2u-emp@example.com', employee_id='P2U1')
        response = api(employee).post('/api/expenses/', {
            'title': 'Taxi', 'category': 'travel', 'amount': '10', 'expense_date': str(timezone.localdate()),
            'receipt': SimpleUploadedFile('x.exe', b'MZ', content_type='application/octet-stream'),
        }, format='multipart')
        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(response.data['message'], 'Only PDF, JPG, and PNG receipts are accepted.')
        self.assertNotIn('ErrorDetail', response.data['message'])

    def test_validation_message_unwraps_drf_errors(self):
        self.assertEqual(validation_message(serializers.ValidationError('plain text')), 'plain text')
        self.assertEqual(validation_message(serializers.ValidationError(['first', 'second'])), 'first')
        self.assertEqual(validation_message(serializers.ValidationError({'file': ['bad file']})), 'bad file')
        self.assertEqual(validation_message(ValueError('not drf')), 'not drf')
