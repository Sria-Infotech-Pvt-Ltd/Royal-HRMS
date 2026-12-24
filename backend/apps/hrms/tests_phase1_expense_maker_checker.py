"""Phase 1 remediation PAY-025: an expense approver cannot change the submitted claim before approving it.

Before the fix a user holding expenses.approve could PUT/PATCH the amount, category or date of a pending claim and then
approve their own edit, so the amount paid was never what the employee submitted.
"""
import datetime
from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.tests_employee_scope import make_branch
from apps.hrms.models import Expense


class ExpenseMakerCheckerTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cache.clear()
        branch = make_branch('P1E-HYD', 'P1 Expense Hyderabad')
        approver_role = make_role('p1_expense_approver', permission_codenames=['expenses.approve', 'expenses.view'])
        cls.employee = make_user('p1e-emp@example.com', employee_id='P1E1', branch=branch.branch_name)
        cls.colleague = make_user('p1e-colleague@example.com', employee_id='P1E2', branch=branch.branch_name)
        cls.approver = make_user('p1e-approver@example.com', approver_role, employee_id='P1E3', branch=branch.branch_name)

    def setUp(self):
        self.expense = Expense.objects.create(
            employee=self.employee, expense_number=9001, title='Taxi', category='travel',
            amount=Decimal('500.00'), expense_date=datetime.date(2026, 1, 10))
        self.url = reverse('expense-detail', kwargs={'expense_number': self.expense.expense_number})

    def call(self, user, method, payload):
        client = APIClient()
        client.force_authenticate(user=user)
        return getattr(client, method)(self.url, payload, format='json')

    def full_payload(self, amount='50000.00'):
        return {'title': 'Taxi', 'category': 'travel', 'amount': amount, 'expense_date': '2026-01-10'}

    def assert_unchanged(self):
        self.expense.refresh_from_db()
        self.assertEqual(self.expense.amount, Decimal('500.00'))
        self.assertEqual(self.expense.status, 'pending')

    def test_approver_cannot_patch_the_amount(self):
        response = self.call(self.approver, 'patch', {'amount': '50000.00'})
        self.assertEqual(response.status_code, 403, response.data)
        self.assert_unchanged()

    def test_approver_cannot_put_a_replacement_claim(self):
        response = self.call(self.approver, 'put', self.full_payload())
        self.assertEqual(response.status_code, 403, response.data)
        self.assert_unchanged()

    def test_edit_then_approve_sequence_no_longer_inflates_the_payout(self):
        self.call(self.approver, 'patch', {'amount': '50000.00'})
        approved = self.call(self.approver, 'patch', {'status': 'approved'})
        self.assertEqual(approved.status_code, 200, approved.data)
        self.expense.refresh_from_db()
        self.assertEqual(self.expense.status, 'approved')
        self.assertEqual(self.expense.amount, Decimal('500.00'))

    def test_amount_sent_together_with_a_decision_is_ignored(self):
        response = self.call(self.approver, 'patch', {'status': 'approved', 'amount': '50000.00'})
        self.assertEqual(response.status_code, 200, response.data)
        self.expense.refresh_from_db()
        self.assertEqual(self.expense.amount, Decimal('500.00'))

    def test_submitter_can_still_edit_their_pending_claim(self):
        response = self.call(self.employee, 'patch', {'amount': '450.00'})
        self.assertEqual(response.status_code, 200, response.data)
        self.expense.refresh_from_db()
        self.assertEqual(self.expense.amount, Decimal('450.00'))

    def test_another_employee_cannot_edit(self):
        response = self.call(self.colleague, 'patch', {'amount': '1.00'})
        self.assertIn(response.status_code, (403, 404), response.data)
        self.assert_unchanged()

    def test_approver_can_still_approve_and_reject_unchanged_claims(self):
        self.assertEqual(self.call(self.approver, 'patch', {'status': 'approved'}).status_code, 200)
        self.expense.refresh_from_db()
        self.assertEqual(self.expense.status, 'approved')

    def test_nobody_edits_an_expense_after_it_was_decided(self):
        self.call(self.approver, 'patch', {'status': 'approved'})
        response = self.call(self.employee, 'patch', {'amount': '1.00'})
        self.assertEqual(response.status_code, 409, response.data)
        self.expense.refresh_from_db()
        self.assertEqual(self.expense.amount, Decimal('500.00'))

    def test_the_submitter_cannot_approve_their_own_claim(self):
        own = make_user('p1e-self@example.com', make_role('p1_expense_self', permission_codenames=['expenses.approve']),
                        employee_id='P1E4')
        mine = Expense.objects.create(
            employee=own, expense_number=9002, title='Lunch', category='travel',
            amount=Decimal('100.00'), expense_date=datetime.date(2026, 1, 11))
        client = APIClient()
        client.force_authenticate(user=own)
        response = client.patch(reverse('expense-detail', kwargs={'expense_number': mine.expense_number}),
                                {'status': 'approved'}, format='json')
        self.assertEqual(response.status_code, 403)
        mine.refresh_from_db()
        self.assertEqual(mine.status, 'pending')
