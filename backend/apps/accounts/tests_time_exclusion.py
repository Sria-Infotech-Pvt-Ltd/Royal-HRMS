"""
Employees excluded from Time Management: who may switch it on and off, and that attendance, Face ID, leave and their reminders leave them
out while everything else (sign-in, directory, headcount, payroll) stays as it was.
"""
from __future__ import annotations

import datetime
from decimal import Decimal
from unittest import mock
from zoneinfo import ZoneInfo

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.audit_descriptions import describe_audit_event
from apps.accounts.factories import make_role, make_user
from apps.accounts.models import AuditLog, TimeManagementExclusion, User
from apps.accounts.services_headcount import current_workforce
from apps.accounts.services_lifecycle_status import (
    ACTION_EXPENSE, ACTION_LEAVE, ACTION_PUNCH, ACTION_WFH, attendance_date_problem, attendance_eligible_q, block_message,
)
from apps.accounts.services_time_exclusion import EXCLUDED_MESSAGE, excluded_periods, is_time_excluded, is_within, set_exclusion
from apps.attendance.models import AttendancePunch, AttendanceRecord
from apps.hrms.models import LeaveBalance, LeavePolicy, LeaveRequest
from apps.hrms.tasks import reset_annual_leave_balances

BRANCH, OTHER_BRANCH = 'Exclusion Branch', 'Another Exclusion Branch'
HR_RIGHTS = ['employees.view', 'employees.edit', 'attendance.create', 'attendance.view', 'leave.view', 'leave.record', 'leave.approve']
REASON = 'Works on client time only'


def api(user: User | None) -> APIClient:
    client = APIClient()
    if user is not None:
        client.force_authenticate(user=user)
    return client


class _Exclusion(TestCase):
    def setUp(self):
        cache.clear()
        self.today = timezone.localdate()
        self.hr = self.person('hr', 'TX-HR', HR_RIGHTS)
        self.employee = self.person('employee', 'TX-1')
        self.colleague = self.person('colleague', 'TX-2')

    def person(self, name: str, code: str, rights: list[str] | None = None, branch: str = BRANCH) -> User:
        role = make_role(f'tx_{name}', permission_codenames=rights) if rights else None
        return make_user(
            f'tx-{name}@example.com', branch=branch, employee_id=code, full_name=f'{name.title()} Person',
            date_of_joining=datetime.date(2024, 1, 1), onboarding_status=User.ONBOARDING_COMPLETE,
            employment_status=User.EMPLOYMENT_STATUS_CONFIRMED, **({'role': role} if role else {}),
        )

    def url(self, employee: User | None = None) -> str:
        return reverse('employee-time-exclusion', args=[(employee or self.employee).employee_id])

    def switch(self, user: User | None, is_excluded: bool = True, reason: str = REASON, employee: User | None = None):
        with self.captureOnCommitCallbacks(execute=True):
            return api(user).put(self.url(employee), {'is_excluded': is_excluded, 'reason': reason}, format='json')

    def exclude(self, since: datetime.date | None = None, employee: User | None = None) -> User:
        person = employee or self.employee
        TimeManagementExclusion.objects.create(employee=person, reason=REASON, starts_on=since or self.today, started_by=self.hr)
        return User.objects.get(pk=person.pk)


class SettingTests(_Exclusion):
    def test_hr_switches_it_on_and_off_and_both_are_recorded(self):
        response = self.switch(self.hr)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(
            {key: response.data['data'][key] for key in ('is_excluded', 'since', 'reason', 'changed_by', 'can_change')},
            {'is_excluded': True, 'since': self.today.isoformat(), 'reason': REASON, 'changed_by': 'Hr Person', 'can_change': True},
        )
        started = AuditLog.objects.get(action='time_exclusion_started', object_id=str(self.employee.pk))
        self.assertEqual((started.user, started.changes['reason'], started.changes['time_management']), (self.hr, REASON, {'from': 'Included', 'to': 'Excluded'}))
        self.assertIn('Time Management', describe_audit_event('HR', started.action, started.changes))

        self.assertFalse(self.switch(self.hr, False, 'Back in the office').data['data']['is_excluded'])
        self.assertFalse(is_time_excluded(self.employee))
        self.assertTrue(AuditLog.objects.filter(action='time_exclusion_ended', object_id=str(self.employee.pk)).exists())
        self.assertEqual(TimeManagementExclusion.objects.filter(employee=self.employee).count(), 1)   # the history stays

    def test_saving_the_same_state_twice_changes_nothing(self):
        self.switch(self.hr)
        self.assertEqual(self.switch(self.hr).status_code, 200)
        self.assertEqual(AuditLog.objects.filter(action='time_exclusion_started').count(), 1)

    def test_a_reason_is_needed(self):
        for reason in ('', '   ', 'abc', 'x' * 301):
            with self.subTest(reason=reason[:5]):
                self.assertEqual(self.switch(self.hr, reason=reason).status_code, 400)
        self.assertFalse(is_time_excluded(self.employee))

    def test_who_may_not_change_it(self):
        editor = self.person('editor', 'TX-ED', ['employees.view', 'employees.edit'])
        timekeeper = self.person('timekeeper', 'TX-TK', ['employees.view', 'attendance.create'])
        far_hr = self.person('farhr', 'TX-FH', HR_RIGHTS, branch=OTHER_BRANCH)
        for user, expected in ((None, 401), (self.employee, 403), (editor, 403), (timekeeper, 403), (far_hr, 404)):
            with self.subTest(user=user and user.employee_id):
                self.assertEqual(self.switch(user).status_code, expected)
        self.assertEqual(self.switch(self.hr, employee=self.hr).status_code, 403)   # never for oneself
        self.assertFalse(TimeManagementExclusion.objects.exists())

    def test_who_may_see_it(self):
        viewer = self.person('viewer', 'TX-V', ['employees.view'])
        far_viewer = self.person('farviewer', 'TX-FV', ['employees.view'], branch=OTHER_BRANCH)
        self.assertFalse(api(viewer).get(self.url()).data['data']['can_change'])
        for user, expected in ((None, 401), (self.colleague, 403), (far_viewer, 404)):
            self.assertEqual(api(user).get(self.url()).status_code, expected)

    def test_without_the_table_nobody_is_left_out_and_the_setting_says_what_it_waits_for(self):
        self.exclude()
        with mock.patch('apps.accounts.services_time_exclusion.has_table', return_value=False), \
                mock.patch('apps.accounts.views_time_exclusion.has_table', return_value=False):
            self.assertFalse(is_time_excluded(self.employee))
            self.assertTrue(User.objects.filter(attendance_eligible_q(), pk=self.employee.pk).exists())
            shown = api(self.hr).get(self.url()).data['data']
            self.assertEqual((shown['is_ready'], shown['can_change']), (False, False))
            self.assertIn('database update', shown['waiting_message'])
            self.assertEqual(self.switch(self.hr).status_code, 409)

    def test_the_employee_sees_it_on_their_own_profile(self):
        self.assertFalse(api(self.employee).get('/api/employees/me/').data['data']['is_time_excluded'])
        self.assertTrue(api(self.exclude()).get('/api/employees/me/').data['data']['is_time_excluded'])


class AttendanceTests(_Exclusion):
    def test_not_expected_at_work_and_not_absent(self):
        person = self.exclude()
        self.assertFalse(User.objects.filter(attendance_eligible_q(), pk=person.pk).exists())
        self.assertTrue(User.objects.filter(attendance_eligible_q(), pk=self.colleague.pk).exists())
        self.assertTrue(User.objects.filter(attendance_eligible_q(self.today - datetime.timedelta(days=1)), pk=person.pk).exists())
        self.assertIsNotNone(attendance_date_problem(person, self.today))
        self.assertIsNone(attendance_date_problem(person, self.today - datetime.timedelta(days=1)))

    def test_no_punch_leave_or_work_from_home_but_other_requests_stay_open(self):
        person = self.exclude()
        for action in (ACTION_PUNCH, ACTION_LEAVE, ACTION_WFH):
            self.assertEqual(block_message(person, action), EXCLUDED_MESSAGE)
        self.assertIsNone(block_message(person, ACTION_EXPENSE))
        response = api(person).post(reverse('attendance-punch'), {'punch_type': 'IN', 'attendance_mode': 'office'}, format='json')
        self.assertEqual((response.status_code, response.data['message']), (400, EXCLUDED_MESSAGE))
        self.assertFalse(AttendancePunch.objects.filter(employee=person).exists())

    def test_no_face_id_is_asked_of_them(self):
        from apps.attendance.services_face_policy import exempt_q, is_exempt

        self.assertFalse(is_exempt(self.employee))
        self.assertTrue(is_exempt(self.exclude()))
        self.assertEqual(set(User.objects.filter(exempt_q(), branch=BRANCH)), {self.employee})

    def test_no_clock_in_reminder(self):
        from apps.attendance.models import PunchRulesPolicy
        from apps.attendance.services_clockin_reminder import send_clock_in_reminders

        PunchRulesPolicy.objects.filter(is_default=True).update(clock_in_reminder_enabled=True, clock_in_reminder_time=datetime.time(10, 0))
        self.exclude()
        now = datetime.datetime.combine(self.today, datetime.time(10, 5), tzinfo=ZoneInfo('Asia/Kolkata'))
        processor = 'apps.attendance.services_attendance.AttendanceProcessorService'
        with mock.patch(f'{processor}._is_weekly_off', return_value=False), mock.patch(f'{processor}._is_holiday', return_value=False), \
                mock.patch('apps.attendance.services_attendance._get_settings', return_value=None), \
                mock.patch('apps.accounts.utils.send_template_email') as send:
            send_clock_in_reminders(now=now)
        written_to = {call.kwargs['recipient_email'] for call in send.call_args_list}
        self.assertIn(self.colleague.email, written_to)
        self.assertNotIn(self.employee.email, written_to)

    def test_smart_geo_leaves_them_out(self):
        from apps.auto_attendance.services.eligibility import is_currently_eligible, set_eligibility
        from apps.auto_attendance.services.errors import AutoApiError

        with self.assertRaises(AutoApiError) as refused:
            set_eligibility(self.exclude(), is_enabled=True, branch=None, changed_by=self.hr, reason='Try')
        self.assertEqual(refused.exception.code, 'TIME_EXCLUDED')
        self.assertFalse(is_currently_eligible(self.employee))

    def test_the_attendance_page_counts_only_people_whose_time_is_tracked(self):
        from apps.attendance.services_hr import get_dashboard_stats

        def total() -> int:
            cache.clear()
            stats = get_dashboard_stats(self.today, '', '', employee_ids=[self.employee.pk, self.colleague.pk])
            return stats['stat_cards']['total_employees']

        self.assertEqual(total(), 2)
        self.exclude()
        self.assertEqual(total(), 1)


class LeaveTests(_Exclusion):
    def setUp(self):
        super().setUp()
        self.year = self.today.year
        LeavePolicy.objects.update_or_create(leave_type='casual', defaults={'annual_days': Decimal('12'), 'is_active': True})

    def credited(self, person: User, year: int | None = None) -> bool:
        return LeaveBalance.objects.filter(employee=person, leave_type='casual', year=year or self.year).exists()

    def test_no_yearly_credit_and_no_balance_shown(self):
        LeaveBalance.objects.create(employee=self.employee, leave_type='sick', year=self.year, total_days=Decimal('5'))
        person = self.exclude()
        reset_annual_leave_balances()
        self.assertEqual((self.credited(person), self.credited(self.colleague)), (False, True))
        self.assertEqual(api(person).get('/api/leave/balance/').data['data'], [])
        self.assertTrue(LeaveBalance.objects.filter(employee=person, leave_type='sick').exists())   # what was there is kept

    def test_the_credit_missed_over_a_new_year_is_given_when_they_are_included_again(self):
        self.exclude(since=datetime.date(self.year - 1, 11, 1))
        self.assertFalse(self.credited(self.employee))
        self.assertEqual(self.switch(self.hr, False, 'Back in the office').status_code, 200)
        self.assertTrue(self.credited(self.employee))

    def test_hr_cannot_record_or_import_leave_for_them(self):
        self.exclude()
        body = {'employee_id': 'TX-1', 'leave_type': 'casual', 'start_date': self.today.isoformat(), 'end_date': self.today.isoformat(), 'reason': 'Rest'}
        response = api(self.hr).post('/api/leave/requests/record/', body, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('excluded from Time Management', response.data['message'])
        self.assertFalse(LeaveRequest.objects.exists())

        rows = f'Employee ID,Leave Type,Financial Year,Allocated\nTX-1,casual,{self.year},12\nTX-2,casual,{self.year},12\n'
        upload = SimpleUploadedFile('balances.csv', rows.encode(), content_type='text/csv')
        result = api(self.hr).post(reverse('leave-balance-import'), {'file': upload}, format='multipart')
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual((result.data['data']['balances_created'], result.data['data']['failed']), (1, 1))
        self.assertIn('excluded from Time Management', result.data['data']['errors'][0]['reason'])
        self.assertEqual((self.credited(self.employee), self.credited(self.colleague)), (False, True))


class EverythingElseTests(_Exclusion):
    def test_still_a_normal_employee(self):
        person = self.exclude()
        self.assertTrue(person.is_available)
        self.assertIn(person, current_workforce(BRANCH))
        rows = api(self.hr).get('/api/employees/', {'page_size': 100}).data['data']['results']
        self.assertIn('TX-1', {row['employee_id'] for row in rows})
        self.assertEqual(api(person).get('/api/employees/me/').status_code, 200)

    def test_a_day_outside_time_management_is_paid_in_full(self):
        from apps.payroll.services_slip_days import _absence_shares

        settings = mock.Mock(daily_wages_fraction_for_half_day=Decimal('0.5'), unmarked_day_rule='absent')
        days = [self.today - datetime.timedelta(days=back) for back in (2, 1, 0)]
        AttendanceRecord.objects.create(employee=self.employee, date=days[0], status=AttendanceRecord.STATUS_ABSENT)
        self.assertEqual(set(_absence_shares(self.employee, days, settings)), set(days))
        self.exclude(since=days[1])
        self.assertEqual(set(_absence_shares(self.employee, days, settings)), {days[0]})   # absent before the exclusion stays absent

    def test_periods_of_many_people_with_one_query(self):
        self.exclude(since=self.today - datetime.timedelta(days=3))
        with self.assertNumQueries(1):
            periods = excluded_periods([self.employee.pk, self.colleague.pk], self.today, self.today)
        self.assertEqual(set(periods), {self.employee.pk})
        self.assertTrue(is_within(periods[self.employee.pk], self.today))
        self.assertFalse(is_within(periods[self.employee.pk], self.today - datetime.timedelta(days=4)))

    def test_on_and_off_on_one_day_covers_no_day(self):
        set_exclusion(self.hr, self.employee, True, REASON, None)
        set_exclusion(self.hr, self.employee, False, 'Switched on by mistake', None)
        self.assertFalse(is_time_excluded(self.employee))
        self.assertFalse(is_time_excluded(self.employee, self.today - datetime.timedelta(days=1)))
