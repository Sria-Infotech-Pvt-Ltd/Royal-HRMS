"""
Pre-Payroll Reminder (test database only, invented data): discrepancies with dates,
exclusions (approved leave, holiday, weekly off, future dates, shifts in progress
incl. overnight), pending leave / WFH / attendance requests to the employee and
the current approver, one combined message for someone who is both, at most one
reminder per person per period per day (scheduled job and button), the schedule,
the button's access, and the settings (off by default).
"""
from __future__ import annotations

import datetime
from datetime import date
from decimal import Decimal as D
from unittest import mock

from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog, EmailTemplate
from apps.attendance.models import AttendanceCorrection, AttendanceRecord, EmployeeShiftAssignment, WorkingHoursPolicy
from apps.hrms.models import REQ_APPROVED, REQ_PENDING, LeaveRequest, WorkFromHomeRequest
from apps.payroll import services_prepay_reminder as reminder
from apps.payroll.models import PayrollCycle, PayrollSettings
from apps.payroll.services_attendance_gate import gate_status, snapshot
from apps.payroll.tests_client_payroll_parity import ParityFixture
from apps.payroll.tests_salary_components import _login

MAR = (date(2026, 3, 1), date(2026, 3, 31))


def at(day, hh, mm=0):
    return timezone.make_aware(datetime.datetime.combine(day, datetime.time(hh, mm)))


class PrepayFixture(ParityFixture):

    def setUp(self):
        super().setUp()
        self.mgr = self.it_employee('MGR')
        self.a = self.it_employee('EMP-A')
        self.b = self.it_employee('EMP-B')
        for e in (self.a, self.b):
            e.reporting_manager = self.mgr
            e.save(update_fields=['reporting_manager'])
        end = date(2026, 3, 27)
        # A: 10 Mar no record, 11 Mar punch-in only, 12 Mar approved leave, 13 Mar holiday (no record),
        #    16 Mar no record but a pending leave.
        self.attendance(self.a, MAR[0], end, skip=(date(2026, 3, 10), date(2026, 3, 13), date(2026, 3, 16)))
        AttendanceRecord.objects.filter(employee=self.a, date=date(2026, 3, 11)).update(
            first_punch_in=datetime.time(9, 30), last_punch_out=None)
        self.leave(self.a, date(2026, 3, 12), date(2026, 3, 12), leave_type='casual')
        self.holiday(date(2026, 3, 13))
        self.pending_leave = LeaveRequest.objects.create(
            employee=self.a, leave_type='casual', duration='full_day', start_date=date(2026, 3, 16),
            end_date=date(2026, 3, 16), total_days=D('1'), reason='test', status=REQ_PENDING, l1_approver=self.mgr)
        # B: complete attendance; a pending WFH and a pending attendance correction for the manager.
        self.attendance(self.b, MAR[0], end)
        self.wfh = WorkFromHomeRequest.objects.create(
            employee=self.b, start_date=date(2026, 3, 18), end_date=date(2026, 3, 19), reason='test',
            latitude=D('17.4'), longitude=D('78.4'), status=REQ_PENDING, l1_approver=self.mgr)
        self.correction = AttendanceCorrection.objects.create(
            employee=self.b, date=date(2026, 3, 20), punch_type='OUT', reason='forgot_to_punch',
            status=AttendanceCorrection.STATUS_PENDING, l1_approver=self.mgr)
        # Manager: one day without attendance of their own (5 Mar).
        self.attendance(self.mgr, MAR[0], end, skip=(date(2026, 3, 5),))
        self.cycle = self.period(*MAR, branch=self.it_branch, status=PayrollCycle.STATUS_ATTENDANCE_PENDING)

    def collect(self, now):
        with mock.patch('django.utils.timezone.now', return_value=now):
            return reminder.collect([self.cycle], now)

    def send(self, now, cycles=None, source='manual'):
        sent = []
        with mock.patch('django.utils.timezone.now', return_value=now), \
                mock.patch('apps.payroll.notifications._send_email',
                           side_effect=lambda u, t, ctx: sent.append((u.pk, t, ctx))), \
                self.captureOnCommitCallbacks(execute=True):
            result = reminder.send(cycles or [self.cycle], *MAR, source=source, now=now)
        return result, sent


class ContentTests(PrepayFixture):

    def test_employee_discrepancies_with_dates_and_exclusions(self):
        people = self.collect(at(date(2026, 3, 28), 10, 30))
        a = people[self.a.pk]
        # 12 (approved leave), 13 (holiday), Sundays, 16 (pending leave) and 28-31 (today / future) are left out.
        self.assertEqual(a['missing'], ['2026-03-10'])
        self.assertEqual(a['incomplete'], ['2026-03-11'])
        self.assertEqual(len(a['own']), 1)
        self.assertTrue(a['own'][0].startswith('Leave request ('))
        self.assertTrue(a['own'][0].endswith('16 Mar 2026 — awaiting approval'))
        self.assertEqual(a['approve'], [])

    def test_approver_gets_pending_leave_wfh_and_correction_combined_with_own_gap(self):
        mgr = self.collect(at(date(2026, 3, 28), 10, 30))[self.mgr.pk]
        self.assertEqual(mgr['missing'], ['2026-03-05'])
        self.assertEqual(len(mgr['approve']), 3)
        text = ' | '.join(mgr['approve'])
        for part in ('EMP-A: Leave request', '16 Mar 2026', 'EMP-B: Work from home request, 18 Mar 2026 – 19 Mar 2026',
                     'EMP-B: Attendance correction, 20 Mar 2026'):
            self.assertIn(part, text)
        b = self.collect(at(date(2026, 3, 28), 10, 30))[self.b.pk]
        self.assertEqual((b['missing'], b['incomplete'], len(b['own'])), ([], [], 2))

    def test_request_sent_back_is_the_employees_action(self):
        self.correction.status = AttendanceCorrection.STATUS_RESUBMIT
        self.correction.save(update_fields=['status'])
        people = self.collect(at(date(2026, 3, 28), 10, 30))
        self.assertIn('sent back to you', ' '.join(people[self.b.pk]['own']))
        self.assertEqual(len(people[self.mgr.pk]['approve']), 2)

    def test_decided_requests_and_people_with_nothing_are_left_out(self):
        LeaveRequest.objects.filter(pk=self.pending_leave.pk).update(status=REQ_APPROVED)
        WorkFromHomeRequest.objects.filter(pk=self.wfh.pk).update(status=REQ_APPROVED)
        AttendanceCorrection.objects.filter(pk=self.correction.pk).update(status=AttendanceCorrection.STATUS_APPROVED)
        AttendanceRecord.objects.create(employee=self.mgr, date=date(2026, 3, 5), status=AttendanceRecord.STATUS_PRESENT)
        people = self.collect(at(date(2026, 3, 28), 10, 30))
        self.assertNotIn(self.b.pk, people)
        self.assertNotIn(self.mgr.pk, people)
        # Approved leave on 16 Mar: no longer missing either.
        self.assertEqual(people[self.a.pk]['missing'], ['2026-03-10'])

    def test_overnight_shift_still_in_progress_is_not_a_missing_punch(self):
        night = WorkingHoursPolicy.objects.create(name='Night', policy_code='PNIGHT', start_time=datetime.time(22, 0),
                                                  end_time=datetime.time(6, 0))
        EmployeeShiftAssignment.objects.create(employee=self.b, policy=night, effective_from=date(2026, 3, 1))
        AttendanceRecord.objects.filter(employee=self.b, date=date(2026, 3, 27)).update(
            first_punch_in=datetime.time(22, 0), last_punch_out=None)
        from django.core.cache import cache
        cache.clear()
        early = self.collect(at(date(2026, 3, 28), 5, 0))[self.b.pk]       # shift ends 06:00 + grace
        self.assertEqual(early['incomplete'], [])
        later = self.collect(at(date(2026, 3, 28), 9, 0))[self.b.pk]
        self.assertEqual(later['incomplete'], ['2026-03-27'])


class SendTests(PrepayFixture):

    def test_one_message_per_person_with_dates_and_audit(self):
        result, sent = self.send(at(date(2026, 3, 28), 10, 30))
        self.assertEqual((result['recipients'], result['employees'], result['approvers'], result['already_reminded']),
                         (3, 3, 1, 0))
        self.assertEqual(sorted(s[0] for s in sent), sorted([self.a.pk, self.b.pk, self.mgr.pk]))
        mgr_ctx = next(ctx for pk, _t, ctx in sent if pk == self.mgr.pk)
        self.assertEqual({t for _p, t, _c in sent}, {reminder.TEMPLATE})
        self.assertIn('05 Mar 2026', mgr_ctx['details'])                       # own discrepancy
        self.assertIn('Requests waiting for your approval', mgr_ctx['details'])  # approver part, same email
        self.assertEqual(mgr_ctx['period'], '01 Mar 2026 – 31 Mar 2026')
        log = AuditLog.objects.get(action=reminder.ACTION_SENT)
        self.assertEqual((log.object_id, log.changes['source'], len(log.changes['recipients'])),
                         ('prepay:2026-03-31:2026-03-28', 'manual', 3))

    def test_no_duplicate_the_same_day_then_again_the_next_day(self):
        self.send(at(date(2026, 3, 28), 10, 30))
        again, sent = self.send(at(date(2026, 3, 28), 16, 0), source='scheduled')
        self.assertEqual((again['recipients'], again['already_reminded'], sent), (0, 3, []))
        next_day, sent = self.send(at(date(2026, 3, 29), 10, 30))
        self.assertEqual((next_day['recipients'], len(sent)), (3, 3))

    def test_new_person_the_same_day_is_still_reminded(self):
        self.send(at(date(2026, 3, 28), 10, 30))
        c = self.it_employee('EMP-C')
        self.attendance(c, MAR[0], date(2026, 3, 27), skip=(date(2026, 3, 2),))
        result, sent = self.send(at(date(2026, 3, 28), 11, 0))
        self.assertEqual(([s[0] for s in sent], result['already_reminded']), ([c.pk], 3))

    def test_html_in_names_is_escaped(self):
        self.b.full_name = '<b>EMP-B</b>'
        self.b.save(update_fields=['full_name'])
        _r, sent = self.send(at(date(2026, 3, 28), 10, 30))
        details = next(ctx for pk, _t, ctx in sent if pk == self.mgr.pk)['details']
        self.assertIn('&lt;b&gt;EMP-B&lt;/b&gt;', details)


class ScheduleTests(PrepayFixture):

    def setUp(self):
        super().setUp()
        self.cycle.delete()                          # not created yet: the period is still running
        PayrollSettings.objects.update(cycle_start_day=1, cycle_end_day=31)

    def _run(self, now):
        sent = []
        with mock.patch('django.utils.timezone.now', return_value=now), \
                mock.patch('apps.payroll.notifications._send_email',
                           side_effect=lambda u, t, ctx: sent.append(u.pk)), \
                self.captureOnCommitCallbacks(execute=True):
            result = reminder.run_scheduled(now)
        return result, sent

    def test_off_by_default(self):
        self.assertFalse(PayrollSettings.objects.first().prepay_reminder_enabled)
        self.assertEqual(self._run(at(date(2026, 3, 28), 10, 30)), ({'skipped': True}, []))

    def test_sends_on_the_due_day_after_the_time_once(self):
        PayrollSettings.objects.update(prepay_reminder_enabled=True, prepay_reminder_days_before=3,
                                       prepay_reminder_time=datetime.time(10, 0))
        self.assertEqual(self._run(at(date(2026, 3, 28), 9, 45))[0], {'skipped': True})     # before the time
        self.assertEqual(self._run(at(date(2026, 3, 27), 11, 0))[0], {'skipped': True})     # wrong day
        result, sent = self._run(at(date(2026, 3, 28), 10, 15))
        self.assertEqual(sorted(sent), sorted([self.a.pk, self.b.pk, self.mgr.pk]))
        again, sent = self._run(at(date(2026, 3, 28), 10, 30))
        self.assertEqual((again['recipients'], sent), (0, []))
        self.assertFalse(PayrollCycle.objects.exists())       # no cycle is created


class ButtonAndSettingsTests(PrepayFixture):

    def url(self, cycle=None):
        return reverse('payroll-send-reminder', args=[(cycle or self.cycle).pk])

    def test_hr_sends_from_the_payroll_run(self):
        with mock.patch('apps.payroll.notifications._send_email'), self.captureOnCommitCallbacks(execute=True):
            resp = self.api.post(self.url())
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertIn('Reminder sent to 3 employee(s) and 1 approver(s)', resp.data['message'])
        with mock.patch('apps.payroll.notifications._send_email'):
            resp = self.api.post(self.url())
        self.assertIn('already reminded today', resp.data['message'])

    def test_access_and_status(self):
        viewer = make_user('prepay.viewer@test.com', role=make_role('prepay_viewer', permission_codenames=['payroll.view']),
                           employee_id='PV1', branch=self.it_branch.branch_name)
        api = APIClient()
        _login(api, viewer.email)
        self.assertEqual(api.post(self.url()).status_code, 403)
        PayrollCycle.objects.filter(pk=self.cycle.pk).update(status=PayrollCycle.STATUS_PAYSLIPS_GENERATED)
        self.assertEqual(self.api.post(self.url()).status_code, 400)
        self.assertFalse(AuditLog.objects.filter(action=reminder.ACTION_SENT).exists())

    def test_gate_status_flag(self):
        self.cycle.refresh_from_db()
        self.assertTrue(gate_status(self.cycle, snapshot(self.cycle), self.hr)['can_send_reminder'])
        self.assertFalse(gate_status(self.cycle, snapshot(self.cycle), self.a)['can_send_reminder'])

    def test_settings_defaults_and_save(self):
        resp = self.api.get(reverse('payroll-settings'))
        data = resp.data['data'] if 'data' in resp.data else resp.data
        self.assertEqual((data['prepay_reminder_enabled'], data['prepay_reminder_days_before'],
                          data['prepay_reminder_time']), (False, 3, '10:00:00'))
        resp = self.api.put(reverse('payroll-settings'), {'prepay_reminder_enabled': True, 'prepay_reminder_days_before': 2,
                                                          'prepay_reminder_time': '09:30'}, format='json')
        self.assertEqual(resp.status_code, 200, resp.data)
        s = PayrollSettings.objects.first()
        self.assertEqual((s.prepay_reminder_enabled, s.prepay_reminder_days_before, s.prepay_reminder_time),
                         (True, 2, datetime.time(9, 30)))
        bad = self.api.put(reverse('payroll-settings'), {'prepay_reminder_days_before': 0}, format='json')
        self.assertEqual(bad.status_code, 400)

    def test_send_test_email_to_hr_only(self):
        PayrollSettings.objects.update(cycle_start_day=1, cycle_end_day=31)
        url = reverse('payroll-prepay-reminder-test')
        with mock.patch('django.utils.timezone.now', return_value=at(date(2026, 3, 28), 10, 30)), \
                mock.patch('apps.accounts.utils.send_template_email') as send:
            resp = self.api.post(url)
        self.assertEqual(resp.status_code, 200, resp.data)
        self.assertEqual(send.call_count, 1)                                  # nobody else
        self.assertEqual(send.call_args.kwargs.get('recipient_email', send.call_args.args[0] if send.call_args.args else None),
                         self.hr.email)
        ctx = send.call_args.args[2] if len(send.call_args.args) > 2 else send.call_args.kwargs['context']
        self.assertIn('Test email', ctx['details'])
        self.assertIn('3 employee(s) to remind', ctx['details'])
        self.assertEqual(ctx['period'], '01 Mar 2026 – 31 Mar 2026 (test)')
        # Not a reminder: the daily limit is untouched, the test is audited.
        self.assertFalse(AuditLog.objects.filter(action=reminder.ACTION_SENT).exists())
        self.assertTrue(AuditLog.objects.filter(action='payroll_prepay_reminder_test', user=self.hr).exists())

    def test_send_test_reports_mail_errors_and_needs_access(self):
        url = reverse('payroll-prepay-reminder-test')
        with mock.patch('apps.accounts.utils.send_template_email', side_effect=OSError('SMTP connection refused')):
            resp = self.api.post(url)
        self.assertEqual(resp.status_code, 400)
        self.assertIn('SMTP connection refused', resp.data['message'])
        viewer = make_user('prepay.viewer2@test.com', role=make_role('prepay_viewer2', permission_codenames=['payroll.view']),
                           employee_id='PV2', branch=self.it_branch.branch_name)
        api = APIClient()
        _login(api, viewer.email)
        self.assertEqual(api.post(url).status_code, 403)

    def test_email_template_is_seeded(self):
        tpl = EmailTemplate.objects.get(name=reminder.TEMPLATE)
        self.assertTrue(tpl.is_active)
        subject, body = tpl.render({'name': 'X', 'period': 'P', 'summary': 'S', 'details': '<ul></ul>'})
        self.assertEqual(subject, 'Action needed before payroll — P')
        self.assertIn('<ul></ul>', body)
