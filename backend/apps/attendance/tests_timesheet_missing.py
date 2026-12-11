"""Everyone fills a timesheet: the Monday "overdue" reminder for last week, and the manager's "not submitted yet" list.
Notification delivery is replaced by a recorder, as in tests_timesheet_notify."""
from __future__ import annotations

import datetime
from unittest import mock

from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.attendance.models_timesheet import Timesheet
from apps.attendance.services_timesheet_missing import missing_queryset, missing_rows
from apps.attendance.services_timesheet_reminders import overdue_key, send_overdue_reminders
from apps.attendance.tests_timesheet_support import MONDAY, TimesheetTestBase
from apps.notifications.models import Notification

NEXT_MONDAY = MONDAY + datetime.timedelta(days=7)
URL = '/api/attendance/timesheets/team/missing/'


class OverdueReminderTests(TimesheetTestBase):
    def setUp(self):
        super().setUp()
        patcher = mock.patch('apps.notifications.tasks.send_lifecycle_email_task.apply_async')
        patcher.start()
        self.addCleanup(patcher.stop)

    def got(self):
        return set(Notification.objects.filter(notification_type='timesheet_reminder', reference_id=overdue_key(MONDAY)).values_list('user__email', flat=True))

    def test_monday_reminds_everyone_who_never_handed_in_last_week_and_nobody_who_did(self):
        done = make_user('ts_m_done@test.com', employee_id='TSE030', branch='TS-Branch')
        Timesheet.objects.create(employee=done, week_start=MONDAY, status='submitted')
        draft = make_user('ts_m_draft@test.com', employee_id='TSE031', branch='TS-Branch')
        Timesheet.objects.create(employee=draft, week_start=MONDAY, status='draft')
        send_overdue_reminders(as_of=NEXT_MONDAY)
        got = self.got()
        self.assertIn(self.employee.email, got)       # never started
        self.assertIn(draft.email, got)               # only a draft
        self.assertNotIn(done.email, got)

    def test_running_it_again_never_reminds_anyone_twice(self):
        send_overdue_reminders(as_of=NEXT_MONDAY)
        again = send_overdue_reminders(as_of=NEXT_MONDAY)
        self.assertEqual(again['attempted'], 0)
        self.assertEqual(Notification.objects.filter(user=self.employee, reference_id=overdue_key(MONDAY)).count(), 1)

    def test_it_is_scheduled_for_monday(self):
        from django.conf import settings
        entry = settings.CELERY_BEAT_SCHEDULE['timesheet-overdue-reminder']
        self.assertEqual(entry['task'], 'apps.attendance.tasks.send_timesheet_overdue_reminders')
        self.assertEqual({str(d) for d in entry['schedule'].day_of_week}, {'1'})


class MissingListTests(TimesheetTestBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.reader = make_user('ts_x_rep@test.com', make_role('ts_x_rep', permission_codenames=['timesheet.report'], can_manage_team=True),
                               employee_id='TSX001', branch='TS-Branch')
        cls.manager_role_user = make_user('ts_x_mgr@test.com', make_role('ts_x_mgr', permission_codenames=['timesheet.approve'], can_manage_team=True),
                                          employee_id='TSX002', branch='TS-Branch')
        cls.report = make_user('ts_x_r1@test.com', employee_id='TSX010', branch='TS-Branch', reporting_manager=cls.manager_role_user)
        cls.stranger = make_user('ts_x_r2@test.com', employee_id='TSX011', branch='Elsewhere')

    def ask(self, user, week=MONDAY):
        client = APIClient()
        client.force_authenticate(user)
        return client.get(URL, {'week': week.isoformat()})

    def test_a_manager_sees_only_their_own_people_who_have_not_submitted(self):
        names = {row['employee']['employee_id'] for row in self.ask(self.manager_role_user).json()['data']['results']}
        self.assertIn('TSX010', names)
        self.assertNotIn('TSX011', names)                    # outside the manager's scope
        self.assertNotIn('TSX002', names)                    # never themselves

    def test_someone_who_submitted_drops_off_the_list(self):
        Timesheet.objects.create(employee=self.report, week_start=MONDAY, status='submitted')
        names = {row['employee']['employee_id'] for row in self.ask(self.manager_role_user).json()['data']['results']}
        self.assertNotIn('TSX010', names)

    def test_rows_say_whether_they_never_started_or_have_a_draft_and_whether_it_is_overdue(self):
        Timesheet.objects.create(employee=self.report, week_start=MONDAY, status='draft')
        rows = missing_rows([self.report, self.stranger], MONDAY, as_of=NEXT_MONDAY)
        self.assertEqual([row['state'] for row in rows], ['draft', 'not_started'])
        self.assertTrue(all(row['is_overdue'] for row in rows))
        self.assertFalse(missing_rows([self.report], MONDAY, as_of=MONDAY)[0]['is_overdue'])

    def test_an_ordinary_employee_is_refused(self):
        self.assertEqual(self.ask(self.employee).status_code, 403)

    def test_a_signed_out_caller_is_refused(self):
        self.assertIn(APIClient().get(URL).status_code, (401, 403))

    def test_the_queryset_is_empty_for_someone_without_the_permission(self):
        self.assertEqual(missing_queryset(self.employee, MONDAY).count(), 0)
