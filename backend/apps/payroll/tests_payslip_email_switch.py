"""
Payslip emails switched off (settings.PAYSLIP_EMAIL_ENABLED), the temporary business decision.

Dispatch must still publish the payslips, send the in-app notice, open the query window and let HR go on to Mark as Paid, while no
payslip email is sent, queued, rendered or replayed by any route: dispatch, "Resend emails", a job queued earlier, Email Logs.
Each such payslip shows as skipped (never as emailed, with no email time), stays skipped once emails are switched back on, and
every other email keeps working. Dispatch also happens once per cycle however often it is asked for, and a failure part-way
publishes nothing. With emails on, dispatch emails each PDF exactly as before.
"""
from __future__ import annotations

import datetime
from unittest import mock

from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog, EmailLog
from apps.accounts.services_email_resend import resend_blocked_reason
from apps.notifications.models import Notification
from apps.payroll.models import EmployeePayslip, PayrollCycle
from apps.payroll.notifications import _period, email_dispatched_payslips
from apps.payroll.services_payslip_email import EMAILS_SWITCHED_OFF
from apps.payroll.tests_payslip_queries import PayslipQueryTestBase, _run_inline


def emails_off():
    return override_settings(PAYSLIP_EMAIL_ENABLED=False)


def emails_on():
    return override_settings(PAYSLIP_EMAIL_ENABLED=True)


class SwitchTestBase(PayslipQueryTestBase):
    def setUp(self):
        super().setUp()
        self.ready = self._cycle(self.branch_a, status=PayrollCycle.STATUS_PAYSLIPS_GENERATED)
        self.slip_a = self._payslip(self.ready, self.emp_a, status=EmployeePayslip.STATUS_DRAFT)
        self.slip_hr = self._payslip(self.ready, self.hr_a, status=EmployeePayslip.STATUS_DRAFT)

    def _dispatch(self, user=None):
        """POST dispatch as `user` (the payroll admin by default) with the mail function mocked; returns (response, send)."""
        self._login(user or self.admin)
        with mock.patch('apps.payroll.notifications._after_commit_in_background', side_effect=_run_inline), \
                mock.patch('apps.accounts.utils.send_template_email') as send:
            response = self.client.post(reverse('payslip-dispatch', args=[self.ready.pk]))
        return response, send

    def _list(self, cycle=None):
        self._login(self.admin)
        response = self.client.get(reverse('cycle-payslip-list', args=[(cycle or self.ready).pk]))
        self.assertEqual(response.status_code, 200, response.data)
        data = response.data['data']
        return {row['employee_id_code']: row for row in data['results']}, data


class DispatchWithEmailsOffTests(SwitchTestBase):
    @emails_off()
    def test_dispatch_completes_the_internal_workflow_without_any_email(self):
        self._login(self.admin)
        # The real mail function runs: only the mail-server connection is replaced, to prove it is never opened.
        with mock.patch('apps.payroll.notifications._after_commit_in_background', side_effect=_run_inline) as queued, \
                mock.patch('apps.accounts.utils._get_smtp_connection') as smtp, \
                mock.patch('apps.payroll.services_payslip_pdf.payslip_pdf_file') as pdf:
            response = self.client.post(reverse('payslip-dispatch', args=[self.ready.pk]))
        self.assertEqual(response.status_code, 200, response.data)
        self.assertFalse(response.data['data']['emails_sent'])
        self.assertIn('Email notifications are temporarily disabled', response.data['message'])
        queued.assert_not_called()   # no email job queued
        smtp.assert_not_called()     # no mail server contacted
        pdf.assert_not_called()      # no PDF rendered for an email
        # Nothing was even tried for these employees. (Filtered: other tests' background email threads commit rows of their own.)
        self.assertFalse(EmailLog.objects.filter(
            template_name='payslip_dispatched', recipient_email__in=[self.emp_a.email, self.hr_a.email],
        ).exists())

        self.ready.refresh_from_db()
        self.assertEqual(self.ready.status, PayrollCycle.STATUS_QUERY_WINDOW_OPEN)
        for slip in (self.slip_a, self.slip_hr):
            slip.refresh_from_db()
            self.assertEqual(slip.status, EmployeePayslip.STATUS_SENT)
            self.assertEqual(slip.query_deadline, self.ready.query_window_closes_at)
            self.assertEqual(slip.email_skipped_at, slip.sent_at)
        # Employees still get the in-app notice, and the audit trail says the emails were skipped, not that they failed.
        told = set(Notification.objects.filter(notification_type='payslip_ready').values_list('user_id', flat=True))
        self.assertEqual(told, {self.emp_a.pk, self.hr_a.pk})
        entry = AuditLog.objects.get(action='payslips_dispatched')
        self.assertEqual((entry.changes['emailed_with_pdf_attached'], entry.changes['email_skipped']), (False, True))

    @emails_off()
    def test_the_step_shows_each_email_as_skipped_with_no_email_time_after_every_refresh(self):
        self._dispatch()
        for _refresh in range(2):
            rows, data = self._list()
            for code in ('PQA001', 'PQHRA'):
                self.assertEqual((rows[code]['status'], rows[code]['email_status']), ('sent', 'skipped'))
                self.assertIsNone(rows[code]['email_attempted_at'])
            self.assertEqual((data['email_summary']['skipped'], data['email_summary']['sent']), (2, 0))
            self.assertFalse(data['payslip_emails_enabled'])

    @emails_off()
    def test_a_failure_part_way_publishes_nothing_so_the_step_cannot_move_on(self):
        self._login(self.admin)
        with mock.patch('apps.payroll.services_payslip_dispatch.notify_payslips_dispatched', side_effect=RuntimeError('boom')):
            response = self.client.post(reverse('payslip-dispatch', args=[self.ready.pk]))
        self.assertEqual(response.status_code, 500)   # config/exceptions.py answers an unexpected error with a 500
        self.ready.refresh_from_db()
        self.assertEqual(self.ready.status, PayrollCycle.STATUS_PAYSLIPS_GENERATED)
        self.assertEqual(set(self.ready.payslips.values_list('status', flat=True)), {EmployeePayslip.STATUS_DRAFT})
        self.assertFalse(AuditLog.objects.filter(action='payslips_dispatched').exists())

    @emails_off()
    def test_the_payroll_committee_gate_and_permissions_still_apply(self):
        reason = 'The payroll committee has not approved this payroll yet. Payslips can be dispatched once it is approved.'
        with mock.patch('apps.payroll.services_payslip_dispatch.dispatch_block_reason', return_value=reason):
            blocked, _ = self._dispatch()
        self.assertEqual((blocked.status_code, blocked.data['message']), (409, reason))
        denied, _ = self._dispatch(user=self.emp_a)
        self.assertEqual(denied.status_code, 403)
        self.ready.refresh_from_db()
        self.assertEqual(self.ready.status, PayrollCycle.STATUS_PAYSLIPS_GENERATED)

    @emails_off()
    def test_the_query_window_still_guards_the_salary_transfer_and_mark_as_paid(self):
        self._dispatch()
        self._login(self.admin)
        confirm = self.client.post(reverse('salary-transfer-confirm', kwargs={'cycle_pk': self.ready.pk}))
        self.assertEqual(confirm.status_code, 400, confirm.data)
        self.assertIn('query window', confirm.data['message'])
        paid = self.client.post(reverse('payroll-mark-paid', kwargs={'pk': self.ready.pk}))
        self.assertEqual(paid.status_code, 400, paid.data)
        self.ready.refresh_from_db()
        self.assertEqual(self.ready.status, PayrollCycle.STATUS_QUERY_WINDOW_OPEN)


class DispatchOnceTests(SwitchTestBase):
    @emails_on()
    def test_emails_on_sends_each_pdf_as_before_and_a_second_dispatch_changes_nothing(self):
        first, send = self._dispatch()
        self.assertEqual(first.status_code, 200, first.data)
        self.assertTrue(first.data['data']['emails_sent'])
        self.assertEqual({call.kwargs['recipient_email'] for call in send.call_args_list}, {self.emp_a.email, self.hr_a.email})
        for call in send.call_args_list:
            [(_name, content, mime)] = call.kwargs['extra_attachments']
            self.assertEqual(mime, 'application/pdf')
            self.assertTrue(content.startswith(b'%PDF'))
        self.assertFalse(self.ready.payslips.filter(email_skipped_at__isnull=False).exists())

        second, send_again = self._dispatch()
        self.assertEqual(second.status_code, 409, second.data)
        self.assertIn('already been dispatched', second.data['message'])
        send_again.assert_not_called()
        self.assertEqual(Notification.objects.filter(notification_type='payslip_ready').count(), 2)
        self.assertEqual(AuditLog.objects.filter(action='payslips_dispatched').count(), 1)


class NoRouteSendsASkippedEmailTests(SwitchTestBase):
    def _failed_email_on_cycle_a(self) -> EmployeePayslip:
        """A payslip dispatched two hours ago, with emails on, whose email the mail server refused."""
        payslip = self._payslip(self.cycle_a, self.emp_a)
        EmployeePayslip.objects.filter(pk=payslip.pk).update(sent_at=timezone.now() - datetime.timedelta(hours=2))
        EmailLog.objects.create(
            recipient_email=self.emp_a.email, template_name='payslip_dispatched', module='payroll',
            status=EmailLog.STATUS_FAILED, error_message='refused', context={'period': _period(self.cycle_a)},
        )
        return payslip

    @emails_off()
    def test_resend_emails_is_refused_while_payslip_emails_are_off(self):
        self._failed_email_on_cycle_a()
        self._login(self.admin)
        with mock.patch('apps.payroll.notifications._after_commit_in_background', side_effect=_run_inline) as queued, \
                mock.patch('apps.accounts.utils.send_template_email') as send:
            response = self.client.post(reverse('payslip-resend-emails', args=[self.cycle_a.pk]))
        self.assertEqual((response.status_code, response.data['message']), (409, EMAILS_SWITCHED_OFF))
        queued.assert_not_called()
        send.assert_not_called()
        self.assertFalse(AuditLog.objects.filter(action='payslip_emails_resent').exists())

    def test_an_email_job_queued_before_the_switch_went_off_sends_nothing(self):
        payslip = self._failed_email_on_cycle_a()
        with emails_off(), mock.patch('apps.accounts.utils.send_template_email') as send, \
                mock.patch('apps.payroll.services_payslip_pdf.payslip_pdf_file') as pdf:
            email_dispatched_payslips([payslip.pk])
        send.assert_not_called()
        pdf.assert_not_called()

    def test_switching_emails_back_on_never_mails_the_skipped_payslips(self):
        with emails_off():
            self._dispatch()
        with emails_on():
            self._login(self.admin)
            with mock.patch('apps.payroll.notifications._after_commit_in_background', side_effect=_run_inline), \
                    mock.patch('apps.accounts.utils.send_template_email') as send:
                resend = self.client.post(reverse('payslip-resend-emails', args=[self.ready.pk]))
                email_dispatched_payslips([self.slip_a.pk, self.slip_hr.pk])   # even a direct call
            self.assertEqual(resend.status_code, 400, resend.data)   # nothing to resend
            send.assert_not_called()
            rows, data = self._list()
            self.assertEqual({row['email_status'] for row in rows.values()}, {'skipped'})
            self.assertTrue(data['payslip_emails_enabled'])

    def test_email_logs_cannot_replay_a_payslip_email_while_payslip_emails_are_off(self):
        log = EmailLog.objects.create(
            recipient_email=self.emp_a.email, template_name='payslip_dispatched', module='payroll',
            status=EmailLog.STATUS_FAILED, subject='Your payslip', body_html='<p>Your payslip is ready.</p>',
        )
        log_admin = make_user('ps-log-admin@test.com', role=make_role('ps_log_admin', permission_codenames=['email_logs.resend']),
                              employee_id='PSLOG1')
        self._login(log_admin)
        with emails_off(), mock.patch('apps.accounts.utils._get_smtp_connection') as smtp:
            response = self.client.post(reverse('email-log-resend', args=[log.pk]))
        self.assertEqual((response.status_code, response.data['message']), (409, EMAILS_SWITCHED_OFF))
        smtp.assert_not_called()
        self.assertFalse(EmailLog.objects.filter(resend_of=log).exists())   # no replay was attempted or logged
        with emails_on():
            self.assertIsNone(resend_blocked_reason('payslip_dispatched', False))   # a plain replay again, as before


class OtherEmailsUnaffectedTests(SwitchTestBase):
    @emails_off()
    def test_other_emails_keep_working_while_payslip_emails_are_off(self):
        self.assertIsNone(resend_blocked_reason('leave_approved', False))
        self.assertIsNone(resend_blocked_reason('onboarding_invite', True))
        # A payslip query still emails the people who answer it.
        payslip = self._payslip(self.cycle_a, self.emp_a)
        self._login(self.emp_a)
        with mock.patch('apps.payroll.notifications._send_email') as send_email:
            response = self.client.post(
                reverse('payslip-query-list'), {'payslip': str(payslip.pk), 'description': 'Please check my HRA.'}, format='json',
            )
        self.assertEqual(response.status_code, 201, response.data)
        self.assertIn('payslip_query_raised', {call.args[1] for call in send_email.call_args_list})
