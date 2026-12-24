"""Timesheet tasks (several tasks under one project in a day) and Submit Week.

Tasks: a project may appear more than once in a day, one row per distinct task
(case-insensitive); a single row needs no task, so the old request shape keeps working.
Submit Week: every draft / returned day with hours in Monday–Sunday is checked first;
if any day fails nothing is submitted. Each submitted day gets the same approvers,
audit entry and notification as a single-day submit.
"""
from __future__ import annotations

import datetime

from django.contrib.auth import get_user_model
from django.urls import reverse

from apps.accounts.models import AuditLog
from apps.hrms.models import Timesheet, TimesheetEntry
from apps.hrms.tests_projects import MONDAY, THU, WED
from apps.hrms.tests_timesheet_approval_rules import TimesheetRuleBase
from apps.notifications.models import Notification

TUE = MONDAY + datetime.timedelta(days=1)


class TasksAndWeekBase(TimesheetRuleBase):
    def setUp(self):
        super().setUp()
        self.rh = self.project('Royal HRMS')
        self.assign(self.rh, self.emp, self.emp2)

    def put(self, day, rows, user=None, reason='Extra work for the release'):
        user = user or self.emp
        return self.api(user).put(reverse('timesheet-day'), {
            'date': day.isoformat(), 'additional_reason': reason, 'discrepancy_reason': 'Worked at the client site',
            'entries': [{'project': str(p.pk), 'hours': h, 'description': d, **({'task': t} if t is not None else {})}
                        for p, t, h, d in rows]}, format='json')

    def week(self, day=WED, user=None):
        return self.api(user or self.emp).post(reverse('timesheet-week-submit'), {'date': day.isoformat()},
                                               format='json')

    def day8(self, day):
        r = self.put(day, [(self.cb, None, '8', 'Work done')])
        self.assertEqual(r.status_code, 200, r.data)
        return Timesheet.objects.get(pk=r.data['data']['id'])


class TaskTests(TasksAndWeekBase):
    def test_request_without_task_works_as_before(self):
        r = self.put(WED, [(self.cb, None, '5', 'Screens'), (self.rh, None, '3', 'API')])
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(sorted(e['task'] for e in r.data['data']['entries']), ['', ''])
        self.assertEqual(r.data['data']['total_minutes'], 480)

    def test_several_tasks_under_one_project_save_total_and_submit(self):
        r = self.put(WED, [(self.rh, 'Employee Onboarding', '2', 'Joining flow'),
                           (self.rh, 'Payroll Development', '2', 'Payslip'),
                           (self.cb, 'API Development', '4', 'Endpoints')])
        self.assertEqual(r.status_code, 200, r.data)
        ts = Timesheet.objects.get(pk=r.data['data']['id'])
        self.assertEqual(ts.total_minutes, 480)
        self.assertEqual(TimesheetEntry.objects.filter(timesheet=ts, project=self.rh).count(), 2)
        self.assertEqual(self.act(self.emp, ts.pk, 'submit').status_code, 200)
        log = AuditLog.objects.get(object_id=str(ts.pk), action='timesheet_submitted')
        self.assertEqual(sorted(e['task'] for e in log.changes['entries']),
                         ['API Development', 'Employee Onboarding', 'Payroll Development'])
        self.assertEqual(self.act(self.mgr, ts.pk, 'approve').data['data']['status'], 'approved')
        detail = self.api(self.hr).get(reverse('project-detail', args=[self.rh.pk])).data['data']
        self.assertEqual(detail['approved_hours'], '4.00')                      # 2 h + 2 h across the two tasks

    def test_duplicate_or_unnamed_tasks_are_rejected(self):
        r = self.put(WED, [(self.rh, 'Payroll', '2', 'a'), (self.rh, ' payroll ', '2', 'b')])
        self.assertEqual(r.status_code, 400)
        self.assertIn('listed twice', r.data['message'])
        r = self.put(WED, [(self.rh, 'Payroll', '2', 'a'), (self.rh, '', '2', 'b')])
        self.assertEqual(r.status_code, 400)
        self.assertIn('name the task', r.data['message'])
        r = self.put(WED, [(self.rh, 'x' * 151, '2', 'a')])
        self.assertEqual(r.status_code, 400)
        self.assertFalse(Timesheet.objects.filter(employee=self.emp, work_date=WED).exists())

    def test_daily_24_hour_limit_still_applies_across_tasks(self):
        r = self.put(WED, [(self.rh, 'A', '13', 'a'), (self.rh, 'B', '12', 'b')])
        self.assertEqual(r.status_code, 400)
        self.assertIn('more than 24', r.data['message'])

    def test_submit_requires_a_description_per_task(self):
        r = self.put(WED, [(self.rh, 'A', '4', 'done'), (self.rh, 'B', '4', '')])
        ts = Timesheet.objects.get(pk=r.data['data']['id'])
        r = self.act(self.emp, ts.pk, 'submit')
        self.assertEqual(r.status_code, 400)
        self.assertIn('(B)', r.data['message'])


class SubmitWeekTests(TasksAndWeekBase):
    def test_all_valid_days_are_submitted_with_audit_and_notifications(self):
        days = [self.day8(d) for d in (MONDAY, TUE, WED)]
        r = self.week()
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(len(r.data['data']['submitted']), 3)
        for ts in days:
            ts.refresh_from_db()
            self.assertEqual((ts.status, ts.approver_id, ts.approval_level), ('submitted', self.mgr.pk, 1))
            self.assertEqual(AuditLog.objects.filter(object_id=str(ts.pk), action='timesheet_submitted').count(), 1)
            self.assertEqual(Notification.objects.filter(user=self.mgr, reference_id=str(ts.pk),
                                                         notification_type='timesheet_submitted').count(), 1)
        self.assertEqual(self.act(self.mgr, days[0].pk, 'approve').data['data']['status'], 'approved')

    def test_one_invalid_day_submits_nothing(self):
        good = [self.day8(d) for d in (MONDAY, TUE)]
        bad = Timesheet.objects.get(pk=self.put(WED, [(self.cb, None, '8', '')]).data['data']['id'])  # no description
        r = self.week()
        self.assertEqual(r.status_code, 400)
        self.assertEqual([d['date'] for d in r.data['data']['days']], [WED.isoformat()])
        for ts in good + [bad]:
            ts.refresh_from_db()
            self.assertEqual((ts.status, ts.approver_id, ts.submitted_at), ('draft', None, None))
        self.assertFalse(AuditLog.objects.filter(module='projects', action='timesheet_submitted').exists())
        self.assertFalse(Notification.objects.filter(notification_type='timesheet_submitted').exists())

    def test_returned_day_is_resubmitted_and_a_second_click_does_not_duplicate(self):
        ts = self.day8(MONDAY)
        self.act(self.emp, ts.pk, 'submit')
        self.act(self.mgr, ts.pk, 'return', 'Split the hours by task')
        self.put(MONDAY, [(self.cb, 'A', '4', 'a'), (self.cb, 'B', '4', 'b')])
        self.day8(TUE)
        r = self.week()
        self.assertEqual(r.status_code, 200, r.data)
        self.assertTrue(AuditLog.objects.filter(object_id=str(ts.pk), action='timesheet_resubmitted').exists())
        again = self.week()
        self.assertEqual(again.status_code, 400)
        self.assertIn('Nothing to submit', again.data['message'])
        self.assertEqual(AuditLog.objects.filter(module='projects',
                                                 action__in=('timesheet_submitted', 'timesheet_resubmitted')).count(), 3)

    def test_already_pending_days_keep_their_approvers(self):
        pending = self.day8(MONDAY)
        self.act(self.emp, pending.pk, 'submit')
        get_user_model().objects.filter(pk=self.emp.pk).update(reporting_manager=self.ba_north)
        self.day8(TUE)
        self.assertEqual(self.week().status_code, 200)
        pending.refresh_from_db()
        self.assertEqual((pending.approver_id, pending.status), (self.mgr.pk, 'submitted'))
        self.assertEqual(Timesheet.objects.get(employee=self.emp, work_date=TUE).approver_id, self.ba_north.pk)

    def test_l2_rule_applies_to_every_day_of_the_week(self):
        self.rule(l2_role=self.ba_role, l2_user=self.ba_north)
        self.day8(MONDAY)
        self.day8(THU)
        self.assertEqual(self.week().status_code, 200)
        for ts in Timesheet.objects.filter(employee=self.emp):
            self.assertEqual((ts.approver_id, ts.l2_approver_id, ts.approval_level),
                             (self.mgr.pk, self.ba_north.pk, 1))

    def test_other_weeks_and_other_employees_are_untouched(self):
        own = self.day8(WED)
        later = self.day8(MONDAY + datetime.timedelta(days=7))                       # the following (past) week
        other = Timesheet.objects.get(pk=self.put(WED, [(self.cb, None, '8', 'x')], user=self.emp2).data['data']['id'])
        self.assertEqual(self.week().status_code, 200)
        for ts in (own, later, other):
            ts.refresh_from_db()
        self.assertEqual((own.status, later.status, other.status), ('submitted', 'draft', 'draft'))
