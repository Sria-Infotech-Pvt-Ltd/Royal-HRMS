"""Expense approve / reject: the reason is required to reject, saved, returned, audited and emailed escaped."""
import datetime
from decimal import Decimal
from unittest import mock

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog
from apps.hrms.models import Expense
from apps.hrms.services_expense_decision import MAX_REMARKS_LENGTH

PASSWORD = 'TestPass123!'
SEND = 'apps.hrms.services_expense_decision.send_template_email'


class ExpenseDecisionRemarksTests(TestCase):

    def setUp(self):
        cache.clear()
        self.client = APIClient()
        role = make_role('expense_admin', permission_codenames=['expenses.approve', 'settings.edit'])
        make_user('approver@example.com', role=role, password=PASSWORD)
        self.employee = make_user('claimant@example.com', password=PASSWORD)
        self.expense = Expense.objects.create(
            employee=self.employee, expense_number=501, title='Taxi to client', category='travel',
            amount=Decimal('450.00'), expense_date=datetime.date(2026, 11, 3),
        )
        resp = self.client.post(reverse('login'), {'email': 'approver@example.com', 'password': PASSWORD}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)

    def _decide(self, **body):
        url = reverse('expense-detail', kwargs={'expense_number': self.expense.expense_number})
        return self.client.put(url, body, format='json')

    def _logs(self, action):
        return AuditLog.objects.filter(action=action, object_id=str(self.expense.pk))

    def test_a_reject_without_a_reason_is_refused_and_nothing_changes(self):
        resp = self._decide(status='rejected', remarks='   ')
        self.assertEqual(resp.status_code, 400)
        self.assertIn('reason is required', resp.data['message'].lower())
        self.expense.refresh_from_db()
        self.assertEqual(self.expense.status, 'pending')
        self.assertFalse(self._logs('expense_rejected').exists())

    def test_a_reject_saves_the_reason_returns_it_and_audits_it(self):
        resp = self._decide(status='rejected', remarks='  Receipt is missing  ')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(resp.data['data']['remarks'], 'Receipt is missing')
        self.expense.refresh_from_db()
        self.assertEqual((self.expense.status, self.expense.remarks), ('rejected', 'Receipt is missing'))
        log = self._logs('expense_rejected').get()
        self.assertEqual(log.changes['before'], {'status': 'pending'})
        self.assertEqual(log.changes['after'], {'status': 'rejected', 'remarks': 'Receipt is missing'})
        self.assertTrue(self._logs('approval_without_notification').exists())

    def test_the_rejection_email_carries_the_saved_reason_escaped(self):
        with mock.patch(SEND) as send:
            resp = self._decide(
                status='rejected', remarks='<a href="x">Missing</a> bill', template_name='expense_rejected',
                extra_context={'remarks': 'the preview copy', 'approver_name': 'Approver'},
            )
        self.assertEqual(resp.status_code, 200, resp.data)
        send.assert_called_once()
        kwargs = send.call_args.kwargs
        self.assertEqual(kwargs['template_name'], 'expense_rejected')
        self.assertEqual(kwargs['recipient_email'], 'claimant@example.com')
        self.assertEqual(kwargs['context']['remarks'], '&lt;a href=&quot;x&quot;&gt;Missing&lt;/a&gt; bill')
        self.assertFalse(self._logs('approval_without_notification').exists())

    def test_an_approval_needs_no_reason(self):
        resp = self._decide(status='approved')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.expense.refresh_from_db()
        self.assertEqual((self.expense.status, self.expense.remarks), ('approved', ''))
        self.assertTrue(self._logs('expense_approved').exists())

    def test_remarks_over_the_limit_are_refused(self):
        resp = self._decide(status='rejected', remarks='x' * (MAX_REMARKS_LENGTH + 1))
        self.assertEqual(resp.status_code, 400)
        self.expense.refresh_from_db()
        self.assertEqual(self.expense.status, 'pending')

    def test_extra_context_that_is_not_an_object_is_ignored(self):
        with mock.patch(SEND) as send:
            resp = self._decide(status='rejected', remarks='Duplicate claim', template_name='expense_rejected',
                                extra_context='not an object')
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(send.call_args.kwargs['context']['remarks'], 'Duplicate claim')
