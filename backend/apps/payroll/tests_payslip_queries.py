"""
Payslip dispatch and payslip queries.

Dispatch must reach every employee in the run (a bell notice, and an email with their own payslip PDF attached), and a payslip
is the employee's only once dispatched (never while it is a draft the committee can still change). An employee's query goes to
the branch HR / branch admins of their branch (payroll.query_respond) and to the payroll admins, never to another branch's HR;
only those people see and answer it, nobody answers their own, and the employee is told when it is answered.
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
from apps.accounts.models import AuditLog
from apps.branch.models import Branch, City, State
from apps.notifications.models import Notification
from apps.payroll.models import EmployeePayslip, PayrollCycle, PayrollSettings, PayslipQuery
from apps.payroll.services_ctc_breakdown import CALCULATION_VERSION

PASSWORD = 'TestPass123!'
START, END, PAY = datetime.date(2026, 10, 25), datetime.date(2026, 11, 24), datetime.date(2026, 11, 30)


def _make_branch(code: str, name: str) -> Branch:
    state, _ = State.objects.get_or_create(code='KA', defaults={'name': 'Karnataka'})
    city, _ = City.objects.get_or_create(name='Bengaluru', state=state)
    return Branch.objects.create(
        branch_code=code, branch_name=name, address='Test Address', state=state, city=city,
        latitude=Decimal('12.9'), longitude=Decimal('77.6'), allowed_radius_meters=150,
    )


def _run_inline(work):
    work()


class PayslipQueryTestBase(TestCase):
    def setUp(self):
        cache.clear()
        PayrollSettings.objects.get_or_create(id='00000000-0000-0000-0000-000000000001')
        self.branch_a = _make_branch('PQA', 'Query Branch A')
        self.branch_b = _make_branch('PQB', 'Query Branch B')
        branch_hr = make_role('pq_branch_hr', permission_codenames=['payroll.query_respond', 'payroll.view_own'])
        self.hr_a = make_user('pq-hr-a@test.com', role=branch_hr, branch=self.branch_a.branch_name, employee_id='PQHRA')
        self.hr_b = make_user('pq-hr-b@test.com', role=branch_hr, branch=self.branch_b.branch_name, employee_id='PQHRB')
        admin_role = make_role('pq_payroll_admin', permission_codenames=['payroll.view', 'payroll.edit', 'settings.edit'])
        self.admin = make_user('pq-admin@test.com', role=admin_role, employee_id='PQADM')
        employee_role = make_role('pq_employee', permission_codenames=['payroll.view_own'])
        self.emp_a = make_user('pq-emp-a@test.com', role=employee_role, branch=self.branch_a.branch_name,
                               employee_id='PQA001', full_name='Asha Employee')
        self.emp_b = make_user('pq-emp-b@test.com', role=employee_role, branch=self.branch_b.branch_name,
                               employee_id='PQB001')
        self.cycle_a = self._cycle(self.branch_a)
        self.cycle_b = self._cycle(self.branch_b)
        self.client = APIClient()

    def _cycle(self, branch, status=PayrollCycle.STATUS_QUERY_WINDOW_OPEN) -> PayrollCycle:
        return PayrollCycle.objects.create(cycle_start=START, cycle_end=END, pay_date=PAY, branch=branch, status=status,
                                           created_by=self.admin)

    def _payslip(self, cycle, employee, status=EmployeePayslip.STATUS_SENT) -> EmployeePayslip:
        return EmployeePayslip.objects.create(
            cycle=cycle, employee=employee, annual_ctc=Decimal('600000.00'), monthly_ctc=Decimal('50000.00'),
            basic=Decimal('20000.00'), gross_earnings=Decimal('50000.00'), total_deductions=Decimal('5000.00'),
            net_pay=Decimal('45000.00'), total_working_days=26, status=status,
            # A payslip from the current payroll engine: dispatch refuses one calculated by the previous calculation.
            calculation_version=CALCULATION_VERSION,
            query_deadline=timezone.now() + datetime.timedelta(days=1) if status != EmployeePayslip.STATUS_DRAFT else None,
        )

    def _login(self, user):
        self.client.logout()
        response = self.client.post(reverse('login'), {'email': user.email, 'password': PASSWORD}, format='json')
        assert response.status_code == 200, response.data

    def _raise(self, user, payslip, text='My HRA looks lower than last month.'):
        self._login(user)
        with mock.patch('apps.payroll.notifications._send_email'):
            return self.client.post(reverse('payslip-query-list'), {'payslip': str(payslip.pk), 'description': text}, format='json')

    def _answer(self, user, query, note='HRA was prorated for the joining week; corrected next month.'):
        self._login(user)
        with mock.patch('apps.payroll.notifications._send_email'):
            return self.client.post(reverse('payslip-query-resolve', args=[query.pk]), {'resolution_note': note}, format='json')


class DispatchTests(PayslipQueryTestBase):
    def setUp(self):
        super().setUp()
        self.ready = self._cycle(self.branch_a, status=PayrollCycle.STATUS_PAYSLIPS_GENERATED)
        self.slip_a = self._payslip(self.ready, self.emp_a, status=EmployeePayslip.STATUS_DRAFT)
        self.slip_hr = self._payslip(self.ready, self.hr_a, status=EmployeePayslip.STATUS_DRAFT)

    def _dispatch(self):
        self._login(self.admin)
        with mock.patch('apps.payroll.notifications._after_commit_in_background', side_effect=_run_inline), \
                mock.patch('apps.accounts.utils.send_template_email') as send:
            response = self.client.post(reverse('payslip-dispatch', args=[self.ready.pk]))
        return response, send

    def test_every_employee_gets_a_notice_and_their_own_pdf_by_email(self):
        response, send = self._dispatch()
        self.assertEqual(response.status_code, 200, response.data)

        told = set(Notification.objects.filter(notification_type='payslip_ready').values_list('user_id', flat=True))
        self.assertEqual(told, {self.emp_a.pk, self.hr_a.pk})

        emailed = {call.kwargs['recipient_email']: call.kwargs for call in send.call_args_list}
        self.assertEqual(set(emailed), {self.emp_a.email, self.hr_a.email})
        for kwargs in emailed.values():
            self.assertEqual(kwargs['template_name'], 'payslip_dispatched')
            [(filename, content, mime)] = kwargs['extra_attachments']
            self.assertEqual((filename, mime), ('payslip-2026-10.pdf', 'application/pdf'))
            self.assertTrue(content.startswith(b'%PDF'))

        entry = AuditLog.objects.get(action='payslips_dispatched')
        self.assertEqual(entry.changes['payslip_count'], 2)

    def test_one_failed_email_does_not_stop_the_rest(self):
        self._login(self.admin)
        with mock.patch('apps.payroll.notifications._after_commit_in_background', side_effect=_run_inline), \
                mock.patch('apps.accounts.utils.send_template_email', side_effect=[RuntimeError('SMTP down'), None]) as send:
            response = self.client.post(reverse('payslip-dispatch', args=[self.ready.pk]))
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(send.call_count, 2)

    def test_draft_payslip_is_not_the_employees_until_dispatched(self):
        self._login(self.emp_a)
        self.assertEqual(self.client.get(reverse('my-payslips')).data['data']['count'], 0)
        self.assertEqual(self.client.get(reverse('payslip-pdf', args=[self.slip_a.pk])).status_code, 404)

        self._dispatch()
        self._login(self.emp_a)
        self.assertEqual(self.client.get(reverse('my-payslips')).data['data']['count'], 1)
        self.assertEqual(self.client.get(reverse('payslip-pdf', args=[self.slip_a.pk])).status_code, 200)


class RaiseQueryTests(PayslipQueryTestBase):
    def test_query_goes_to_own_branch_hr_and_payroll_admin_only(self):
        payslip = self._payslip(self.cycle_a, self.emp_a)
        response = self._raise(self.emp_a, payslip)
        self.assertEqual(response.status_code, 201, response.data)

        told = set(Notification.objects.filter(notification_type='payslip_query_raised').values_list('user_id', flat=True))
        self.assertIn(self.hr_a.pk, told)
        self.assertIn(self.admin.pk, told)
        self.assertNotIn(self.hr_b.pk, told)
        self.assertNotIn(self.emp_a.pk, told)
        payslip.refresh_from_db()
        self.assertEqual(payslip.status, EmployeePayslip.STATUS_QUERIED)
        self.assertTrue(AuditLog.objects.filter(action='payslip_query_raised').exists())

    def test_query_text_is_length_limited(self):
        payslip = self._payslip(self.cycle_a, self.emp_a)
        self.assertEqual(self._raise(self.emp_a, payslip, text='x' * 2001).status_code, 400)

    def test_cannot_query_after_the_window_closes(self):
        payslip = self._payslip(self.cycle_a, self.emp_a)
        EmployeePayslip.objects.filter(pk=payslip.pk).update(query_deadline=timezone.now() - datetime.timedelta(minutes=1))
        self.assertEqual(self._raise(self.emp_a, payslip).status_code, 400)

    def test_cannot_query_someone_elses_payslip(self):
        payslip = self._payslip(self.cycle_a, self.emp_a)
        self.assertEqual(self._raise(self.hr_a, payslip).status_code, 404)


class AnswerQueryTests(PayslipQueryTestBase):
    def setUp(self):
        super().setUp()
        self._raise(self.emp_a, self._payslip(self.cycle_a, self.emp_a))
        self._raise(self.emp_b, self._payslip(self.cycle_b, self.emp_b))
        self.query_a = PayslipQuery.objects.get(raised_by=self.emp_a)
        self.query_b = PayslipQuery.objects.get(raised_by=self.emp_b)

    def _listed(self, user, **params):
        self._login(user)
        response = self.client.get(reverse('payslip-query-list'), params)
        self.assertEqual(response.status_code, 200, response.data)
        return {row['id'] for row in response.data['data']['results']}

    def test_branch_hr_sees_only_their_branch(self):
        self.assertEqual(self._listed(self.hr_a), {str(self.query_a.pk)})

    def test_payroll_admin_sees_every_branch(self):
        self.assertEqual(self._listed(self.admin), {str(self.query_a.pk), str(self.query_b.pk)})

    def test_branch_hr_answers_their_branch_and_the_employee_is_told(self):
        response = self._answer(self.hr_a, self.query_a)
        self.assertEqual(response.status_code, 200, response.data)
        self.query_a.refresh_from_db()
        self.assertEqual(self.query_a.status, PayslipQuery.STATUS_RESOLVED)
        self.assertEqual(self.query_a.resolved_by_id, self.hr_a.pk)
        self.assertEqual(self.query_a.payslip.status, EmployeePayslip.STATUS_RESOLVED)
        self.assertTrue(Notification.objects.filter(user=self.emp_a, notification_type='payslip_query_answered').exists())
        self.assertTrue(AuditLog.objects.filter(action='payslip_query_resolved', object_id=str(self.query_a.pk)).exists())

    def test_branch_hr_cannot_answer_another_branch(self):
        self.assertEqual(self._answer(self.hr_a, self.query_b).status_code, 404)
        self.query_b.refresh_from_db()
        self.assertEqual(self.query_b.status, PayslipQuery.STATUS_OPEN)

    def test_an_employee_cannot_answer(self):
        self.assertEqual(self._answer(self.emp_b, self.query_a).status_code, 403)

    def test_nobody_answers_their_own_query(self):
        hr_payslip = self._payslip(self.cycle_a, self.hr_a)
        self._raise(self.hr_a, hr_payslip)
        own = PayslipQuery.objects.get(raised_by=self.hr_a)
        self.assertNotIn(str(own.pk), self._listed(self.hr_a))
        self.assertEqual(self._answer(self.hr_a, own).status_code, 404)
        self.assertEqual(self._answer(self.admin, own).status_code, 200)

    def test_cannot_answer_twice(self):
        self._answer(self.hr_a, self.query_a)
        self.assertEqual(self._answer(self.admin, self.query_a).status_code, 400)

    def test_employee_reads_their_own_query_and_the_answer(self):
        self._answer(self.hr_a, self.query_a, note='Corrected next month.')
        self._login(self.emp_a)
        rows = self.client.get(reverse('payslip-query-list'), {'mine': '1'}).data['data']['results']
        self.assertEqual([(row['status'], row['resolution_note']) for row in rows], [('resolved', 'Corrected next month.')])

    def test_company_wide_cycle_queries_are_for_company_admins_only(self):
        company_wide = self._cycle(None)
        self._raise(self.emp_a, self._payslip(company_wide, self.emp_a))
        query = PayslipQuery.objects.get(payslip__cycle=company_wide)
        self.assertNotIn(str(query.pk), self._listed(self.hr_a))
        self.assertIn(str(query.pk), self._listed(self.admin))
