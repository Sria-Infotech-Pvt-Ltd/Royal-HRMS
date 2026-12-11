"""
Payslip emails on the Payslips step.

Dispatch marks the payslips sent at once and emails them afterwards, so the step reads each email's result from the email
log: sent, refused by the mail server (with its reason), still going out, or never tried. "Resend emails" sends the PDF again
to everyone whose email did not go out, and never mails anyone twice.
"""
from __future__ import annotations

import datetime
from unittest import mock

from django.urls import reverse
from django.utils import timezone

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog, EmailLog
from apps.payroll.models import EmployeePayslip
from apps.payroll.notifications import _period, email_dispatched_payslips
from apps.payroll.services_payslip_email import SENDING_GRACE
from apps.payroll.tests_payslip_queries import PayslipQueryTestBase, _run_inline

REFUSED = 'Connection unexpectedly closed'


class PayslipEmailTestBase(PayslipQueryTestBase):
    def setUp(self):
        super().setUp()
        employee_role = make_role('pe_employee', permission_codenames=['payroll.view_own'])
        self.emp_c = make_user('pe-emp-c@test.com', role=employee_role, branch=self.branch_a.branch_name, employee_id='PEC001')
        self.emp_d = make_user('pe-emp-d@test.com', role=employee_role, branch=self.branch_a.branch_name, employee_id='PED001')
        long_ago = timezone.now() - SENDING_GRACE - datetime.timedelta(minutes=5)
        self.emailed = self._dispatched(self.emp_a, long_ago)
        self.refused = self._dispatched(self.hr_a, long_ago)
        self.never_tried = self._dispatched(self.emp_c, long_ago)
        self.going_out = self._dispatched(self.emp_d, timezone.now())
        self._log(self.emp_a, EmailLog.STATUS_SENT)
        self._log(self.hr_a, EmailLog.STATUS_FAILED, REFUSED)

    def _dispatched(self, employee, sent_at) -> EmployeePayslip:
        payslip = self._payslip(self.cycle_a, employee)
        EmployeePayslip.objects.filter(pk=payslip.pk).update(sent_at=sent_at)
        payslip.refresh_from_db()
        return payslip

    def _log(self, employee, status, error='', period=None):
        EmailLog.objects.create(
            recipient_email=employee.email, template_name='payslip_dispatched', module='payroll', status=status,
            error_message=error, context={'period': period or _period(self.cycle_a)},
        )

    def _list(self):
        self._login(self.admin)
        response = self.client.get(reverse('cycle-payslip-list', args=[self.cycle_a.pk]))
        self.assertEqual(response.status_code, 200, response.data)
        data = response.data['data']
        return {row['employee_id_code']: row for row in data['results']}, data['email_summary']

    def _resend(self, user=None, run=_run_inline):
        self._login(user or self.admin)
        with mock.patch('apps.payroll.notifications._after_commit_in_background', side_effect=run), \
                mock.patch('apps.accounts.utils.send_template_email') as send:
            response = self.client.post(reverse('payslip-resend-emails', args=[self.cycle_a.pk]))
        return response, send


class EmailStatusTests(PayslipEmailTestBase):
    def test_each_payslip_shows_whether_its_email_went_out_and_the_cycle_counts_them(self):
        draft = self._payslip(self.cycle_a, self.emp_b, status=EmployeePayslip.STATUS_DRAFT)
        rows, summary = self._list()

        self.assertEqual(rows['PQA001']['email_status'], 'sent')
        self.assertEqual((rows['PQHRA']['email_status'], rows['PQHRA']['email_error']), ('failed', REFUSED))
        self.assertEqual(rows['PEC001']['email_status'], 'not_sent')
        self.assertEqual(rows['PED001']['email_status'], 'sending')
        self.assertIsNone(rows[draft.employee.employee_id]['email_status'])
        self.assertEqual(summary, {
            'sent': 1, 'failed': 1, 'sending': 1, 'not_sent': 1, 'no_email': 0, 'skipped': 0, 'latest_error': REFUSED,
        })

    def test_an_email_for_another_pay_period_does_not_count(self):
        self._log(self.emp_c, EmailLog.STATUS_SENT, period='01-01-2026 – 31-01-2026')
        rows, _ = self._list()
        self.assertEqual(rows['PEC001']['email_status'], 'not_sent')


class ResendTests(PayslipEmailTestBase):
    def test_resend_mails_the_pdf_again_only_to_those_whose_email_did_not_go_out(self):
        response, send = self._resend()
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['data']['count'], 2)

        emailed = {call.kwargs['recipient_email']: call.kwargs for call in send.call_args_list}
        self.assertEqual(set(emailed), {self.hr_a.email, self.emp_c.email})
        for kwargs in emailed.values():
            self.assertEqual(kwargs['template_name'], 'payslip_dispatched')
            [(_, content, mime)] = kwargs['extra_attachments']
            self.assertEqual(mime, 'application/pdf')
            self.assertTrue(content.startswith(b'%PDF'))
        entry = AuditLog.objects.get(action='payslip_emails_resent')
        self.assertEqual(entry.changes['payslip_count'], 2)

    def test_resent_payslips_show_as_going_out_until_their_new_attempt_lands(self):
        response, _ = self._resend(run=lambda work: None)   # queued, not sent yet
        self.assertEqual(response.status_code, 200, response.data)
        rows, summary = self._list()
        self.assertEqual((rows['PQHRA']['email_status'], rows['PEC001']['email_status']), ('sending', 'sending'))
        self.assertEqual(summary['failed'] + summary['not_sent'], 0)
        second_click, send = self._resend(run=lambda work: None)
        self.assertEqual(second_click.status_code, 400)   # nothing is queued twice
        send.assert_not_called()

        self._log(self.hr_a, EmailLog.STATUS_SENT)
        rows, _ = self._list()
        self.assertEqual(rows['PQHRA']['email_status'], 'sent')

    def test_nothing_to_resend_is_refused(self):
        self._log(self.hr_a, EmailLog.STATUS_SENT)
        self._log(self.emp_c, EmailLog.STATUS_SENT)
        response, send = self._resend()
        self.assertEqual(response.status_code, 400, response.data)
        send.assert_not_called()

    def test_only_payroll_editors_of_the_cycles_branch_may_resend(self):
        response, send = self._resend(user=self.emp_a)
        self.assertEqual(response.status_code, 403)

        branch_role = make_role('pe_branch_payroll', permission_codenames=['payroll.view', 'payroll.edit'])
        other_branch = make_user('pe-hr-b@test.com', role=branch_role, branch=self.branch_b.branch_name, employee_id='PEHRB')
        response, send = self._resend(user=other_branch)
        self.assertEqual(response.status_code, 404)
        send.assert_not_called()

    def test_a_payslip_whose_email_went_out_is_never_mailed_twice(self):
        with mock.patch('apps.accounts.utils.send_template_email') as send:
            email_dispatched_payslips([self.emailed.pk, self.refused.pk])
        self.assertEqual([call.kwargs['recipient_email'] for call in send.call_args_list], [self.hr_a.email])
