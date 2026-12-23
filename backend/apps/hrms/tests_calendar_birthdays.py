"""Team calendar: a month's birthdays (names and dates only) for any employee, and leaves that run across a month boundary."""
from __future__ import annotations

from datetime import date

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.factories import make_role, make_user
from apps.accounts.models import BirthdaySettings, EmployeeProfile
from apps.hrms.models import REQ_APPROVED, LeaveRequest

BIRTHDAYS = '/api/leave/calendar/birthdays/'
LEAVES = '/api/leave/calendar/'


class CalendarBirthdayTests(TestCase):
    def setUp(self):
        cache.clear()
        role = make_role('cal_bday_role', permission_codenames=[])
        self.me = make_user('cal-me@test.com', role=role, employee_id='C001', full_name='Me Myself')
        self.friend = make_user('cal-friend@test.com', role=role, employee_id='C002', full_name='Asha Rao')
        self.client = APIClient()
        self.client.force_authenticate(self.me)

    def _dob(self, user, year, month, day):
        profile, _ = EmployeeProfile.objects.get_or_create(user=user)
        profile.date_of_birth = date(year, month, day)
        profile.save(update_fields=['date_of_birth'])

    def test_lists_the_months_birthdays_as_this_years_dates_with_no_private_fields(self):
        self._dob(self.friend, 1990, 12, 30)
        self._dob(self.me, 1985, 11, 5)
        rows = self.client.get(BIRTHDAYS + '?year=2026&month=12').data['data']
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]['employee_id'], rows[0]['date']), ('C002', '2026-12-30'))
        self.assertEqual(set(rows[0]), {'employee_id', 'full_name', 'profile_photo_url', 'date'})

    def test_leap_day_birthday_falls_on_the_28th_in_other_years(self):
        self._dob(self.friend, 2000, 2, 29)
        self.assertEqual(self.client.get(BIRTHDAYS + '?year=2027&month=2').data['data'][0]['date'], '2027-02-28')

    def test_inactive_people_are_left_out(self):
        self._dob(self.friend, 1990, 12, 30)
        self.friend.is_active = False
        self.friend.save(update_fields=['is_active'])
        self.assertEqual(self.client.get(BIRTHDAYS + '?year=2026&month=12').data['data'], [])

    def test_switched_off_feature_lists_nothing(self):
        self._dob(self.friend, 1990, 12, 30)
        settings = BirthdaySettings.get()
        settings.is_enabled = False
        settings.save()
        self.assertEqual(self.client.get(BIRTHDAYS + '?year=2026&month=12').data['data'], [])

    def test_bad_month_is_refused(self):
        self.assertEqual(self.client.get(BIRTHDAYS + '?year=2026&month=13').status_code, 400)
        self.assertEqual(self.client.get(BIRTHDAYS + '?year=x&month=1').status_code, 400)

    def test_sign_in_is_required(self):
        self.assertIn(APIClient().get(BIRTHDAYS).status_code, (401, 403))


class CalendarLeaveAcrossMonthsTests(TestCase):
    def test_a_leave_that_started_last_month_shows_in_this_month(self):
        cache.clear()
        me = make_user('cal-leave@test.com', role=make_role('cal_leave_role', permission_codenames=[]), employee_id='C010')
        LeaveRequest.objects.create(employee=me, leave_type='casual', start_date=date(2026, 11, 28), end_date=date(2026, 12, 2),
                                    total_days=3, reason='x', status=REQ_APPROVED)
        client = APIClient()
        client.force_authenticate(me)
        self.assertEqual(len(client.get(LEAVES + '?year=2026&month=12').data['data']), 1)
        self.assertEqual(len(client.get(LEAVES + '?year=2026&month=11').data['data']), 1)
        self.assertEqual(len(client.get(LEAVES + '?year=2026&month=10').data['data']), 0)
