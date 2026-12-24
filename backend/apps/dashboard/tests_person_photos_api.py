"""Every dashboard / calendar / access list that draws a round picture of a person sends `profile_photo_url`:
a link for people with a photo, null for people without, and the number of queries does not grow with the number of rows."""
from __future__ import annotations

from datetime import timedelta

from django.core.cache import cache
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.factories import make_user
from apps.accounts.models import EmployeeProfile, User
from apps.announcements.models import Announcement
from apps.announcements.services_publish import publish_announcement
from apps.hrms.models import LeaveRequest, REQ_APPROVED

_seq = [0]


def _person(**extra) -> User:
    _seq[0] += 1
    extra.setdefault('employee_id', f'PHO{_seq[0]:04d}')
    extra.setdefault('full_name', f'Photo Person {_seq[0]}')
    user = make_user(f'photo.person{_seq[0]}@example.com', **extra)
    User.objects.filter(pk=user.pk).update(onboarding_status='complete')
    user.refresh_from_db()
    return user


def _give_photo(user: User) -> None:
    User.objects.filter(pk=user.pk).update(profile_photo=f'profile_photos/{user.employee_id}.png')


class PhotoApiTestCase(TestCase):
    def setUp(self):
        cache.clear()
        self.admin = _person(is_superuser=True)
        self.client = APIClient()
        self.client.force_authenticate(self.admin)

    def fetch(self, url):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200, response.content[:300])
        return response.json()['data']

    def query_count(self, url) -> int:
        with CaptureQueriesContext(connection) as queries:
            self.fetch(url)
        return len(queries)

    def assert_photo_split(self, rows, with_photo: str, without_photo: str, key='employee_id'):
        by_code = {row[key]: row for row in rows}
        self.assertIn('profile_photo_url', by_code[with_photo])
        self.assertIn(f'{with_photo}.png', by_code[with_photo]['profile_photo_url'])
        self.assertIsNone(by_code[without_photo]['profile_photo_url'])


class BirthdayPhotoTests(PhotoApiTestCase):
    def _birthday(self, user, days_ahead=0):
        day = timezone.localdate() + timedelta(days=days_ahead)
        EmployeeProfile.objects.update_or_create(user=user, defaults={'date_of_birth': day.replace(year=1990)})

    def test_hr_today_and_upcoming_birthdays_carry_the_photo(self):
        pic, plain = _person(), _person()
        _give_photo(pic)
        self._birthday(pic)
        self._birthday(plain)
        self.assert_photo_split(self.fetch('/api/dashboard/hr/birthdays/today/'), pic.employee_id, plain.employee_id)
        up_pic, up_plain = _person(), _person()
        _give_photo(up_pic)
        self._birthday(up_pic, 2)
        self._birthday(up_plain, 2)
        self.assert_photo_split(self.fetch('/api/dashboard/hr/birthdays/upcoming/'), up_pic.employee_id, up_plain.employee_id)

    def test_employee_celebration_list_carries_the_photo(self):
        pic, plain = _person(), _person()
        _give_photo(pic)
        self._birthday(pic)
        self._birthday(plain)
        rows = self.fetch('/api/dashboard/employee/birthdays/today/')['birthdays']
        self.assert_photo_split(rows, pic.employee_id, plain.employee_id)

    def test_birthday_queries_do_not_grow_with_rows(self):
        for _ in range(2):
            person = _person()
            _give_photo(person)
            self._birthday(person)
        self.fetch('/api/dashboard/hr/birthdays/today/')
        few = self.query_count('/api/dashboard/hr/birthdays/today/')
        for _ in range(6):
            person = _person()
            _give_photo(person)
            self._birthday(person)
        cache.clear()
        self.fetch('/api/dashboard/hr/birthdays/today/')
        self.assertEqual(self.query_count('/api/dashboard/hr/birthdays/today/'), few)

    def test_hr_birthday_widget_endpoint_carries_the_photo(self):
        pic, plain = _person(), _person()
        _give_photo(pic)
        self._birthday(pic)
        self._birthday(plain)
        rows = self.fetch('/api/birthdays/')['today']
        self.assert_photo_split(rows, pic.employee_id, plain.employee_id)


class LifecyclePhotoTests(PhotoApiTestCase):
    def test_hr_and_admin_lifecycle_carry_the_photo(self):
        recent = timezone.localdate() - timedelta(days=3)
        pic, plain = _person(date_of_joining=recent), _person(date_of_joining=recent)
        _give_photo(pic)
        for url in ('/api/dashboard/hr/employee-lifecycle/', '/api/dashboard/system-admin/employee-lifecycle/'):
            cache.clear()
            rows = self.fetch(url)['new_joiners']['employees']
            self.assert_photo_split(rows, pic.employee_id, plain.employee_id)


class ManagerDashboardPhotoTests(PhotoApiTestCase):
    def test_team_attendance_and_leaves_carry_the_photo_without_per_row_queries(self):
        manager = _person()
        self.client.force_authenticate(manager)
        team = [_person(reporting_manager=manager) for _ in range(2)]
        _give_photo(team[0])
        for member in team:
            day = timezone.localdate() + timedelta(days=3)
            LeaveRequest.objects.create(employee=member, leave_type='casual', start_date=day, end_date=day, total_days=1,
                                        reason='x', status=REQ_APPROVED)
        data = self.fetch('/api/dashboard/manager/')
        self.assert_photo_split(data['team_attendance'], team[0].employee_id, team[1].employee_id)
        self.assert_photo_split(data['upcoming_leaves'], team[0].employee_id, team[1].employee_id)
        cache.clear()
        few = self.query_count('/api/dashboard/manager/')
        for _ in range(5):
            member = _person(reporting_manager=manager)
            _give_photo(member)
        cache.clear()
        self.assertEqual(self.query_count('/api/dashboard/manager/'), few)


class LeaveCalendarPhotoTests(PhotoApiTestCase):
    def test_calendar_events_carry_the_photo_without_extra_queries(self):
        day = timezone.localdate()
        people = [_person() for _ in range(2)]
        _give_photo(people[0])
        for person in people:
            LeaveRequest.objects.create(employee=person, leave_type='casual', start_date=day, end_date=day, total_days=1,
                                        reason='x', status=REQ_APPROVED)
        url = f'/api/leave/calendar/?year={day.year}'
        self.assert_photo_split(self.fetch(url), people[0].employee_id, people[1].employee_id, key='employee_code')
        few = self.query_count(url)
        for _ in range(5):
            person = _person()
            _give_photo(person)
            LeaveRequest.objects.create(employee=person, leave_type='casual', start_date=day, end_date=day, total_days=1,
                                        reason='x', status=REQ_APPROVED)
        self.assertEqual(self.query_count(url), few)


class AccessListPhotoTests(PhotoApiTestCase):
    def test_access_list_rows_carry_the_photo(self):
        pic, plain = _person(), _person()
        _give_photo(pic)
        rows = self.fetch('/api/settings/employee-access/?page_size=100')['results']
        self.assert_photo_split(rows, pic.employee_id, plain.employee_id)


class ApprovalRulesPhotoTests(PhotoApiTestCase):
    def test_eligible_approvers_and_named_people_carry_the_photo(self):
        _give_photo(self.admin)
        rules = self.fetch('/api/settings/approval-rules/')
        self.assertTrue(rules)
        eligible = [person for rule in rules for person in rule['eligible_approvers']]
        mine = [person for person in eligible if person['employee_id'] == self.admin.employee_id]
        self.assertTrue(mine)
        self.assertIn('.png', mine[0]['profile_photo_url'])
        self.assertIn('l1_approver_photo_url', rules[0])


class AnnouncementPhotoTests(PhotoApiTestCase):
    def test_author_photo_is_sent_and_costs_no_extra_query_per_announcement(self):
        _give_photo(self.admin)
        plain_author = _person()

        def post(author, title):
            announcement = Announcement.objects.create(title=title, body='b', category='general', visibility='all', posted_by=author)
            publish_announcement(announcement.id, actor=author)

        post(self.admin, 'With photo')
        post(plain_author, 'Without photo')
        rows = self.fetch('/api/announcements/')
        rows = rows['results'] if isinstance(rows, dict) else rows
        by_title = {row['title']: row for row in rows}
        self.assertIn('.png', by_title['With photo']['posted_by_photo_url'])
        self.assertIsNone(by_title['Without photo']['posted_by_photo_url'])
        few = self.query_count('/api/announcements/')
        for index in range(5):
            post(_person(), f'More {index}')
        self.assertEqual(self.query_count('/api/announcements/'), few)
