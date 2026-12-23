"""Attendance Team Day View lists/detail send `profile_photo_url` (link or null) next to each person, in a fixed number of queries."""
import datetime

from django.test import RequestFactory, TestCase
from rest_framework.test import APIClient

from apps.accounts.factories import make_user
from apps.accounts.models import User
from apps.attendance.models import AttendanceRecord
from apps.attendance.photo_fields import add_photo_urls

WEEKLY_OFF_URL = '/api/attendance/weekly-off-assignments/'


def person(email, code, photo=None):
    user = make_user(email, employee_id=code, branch='PH-Branch')
    if photo:
        User.objects.filter(pk=user.pk).update(profile_photo=photo)
        user.refresh_from_db()
    return user


class AddPhotoUrlsTests(TestCase):
    def setUp(self):
        self.request = RequestFactory().get('/', HTTP_HOST='testserver')
        self.pictured = person('row_a@test.com', 'RP001', 'profile_photos/rp001.png')
        self.plain = person('row_b@test.com', 'RP002')

    def test_photo_link_for_people_who_have_one_and_null_for_the_rest(self):
        rows = add_photo_urls([{'employee_id': 'RP001'}, {'employee_id': 'RP002'}, {'employee_id': 'NOPE'}, {'employee_id': ''}], self.request)
        self.assertIn('rp001.png', rows[0]['profile_photo_url'])
        self.assertEqual([row['profile_photo_url'] for row in rows[1:]], [None, None, None])

    def test_query_count_does_not_grow_with_the_number_of_rows(self):
        with self.assertNumQueries(2):
            add_photo_urls([{'employee_id': 'RP001'}], self.request)
        with self.assertNumQueries(2):
            add_photo_urls([{'employee_id': 'RP001'}, {'employee_id': 'RP002'}] * 10, self.request)

    def test_no_rows_means_no_queries(self):
        with self.assertNumQueries(0):
            self.assertEqual(add_photo_urls([], self.request), [])


class AttendanceEndpointPhotoTests(TestCase):
    def setUp(self):
        self.boss = make_user('row_boss@test.com', employee_id='RPBOSS', branch='PH-Branch')
        User.objects.filter(pk=self.boss.pk).update(is_superuser=True)
        self.boss.refresh_from_db()
        self.client = APIClient()
        self.client.force_authenticate(self.boss)
        self.pictured = person('row_c@test.com', 'RP003', 'profile_photos/rp003.png')
        self.plain = person('row_d@test.com', 'RP004')

    def test_weekly_off_assignment_rows_carry_the_link_or_null(self):
        response = self.client.get(WEEKLY_OFF_URL, {'page_size': 50})
        self.assertEqual(response.status_code, 200)
        rows = {row['employee_id']: row for row in response.json()['data']['results']}
        self.assertIn('rp003.png', rows['RP003']['profile_photo_url'])
        self.assertIsNone(rows['RP004']['profile_photo_url'])

    def test_weekly_off_photo_queries_do_not_grow_with_rows(self):
        def count(extra):
            for index in range(extra):
                person(f'row_x{extra}_{index}@test.com', f'RX{extra}{index}')
            from django.db import connection
            from django.test.utils import CaptureQueriesContext
            with CaptureQueriesContext(connection) as queries:
                self.assertEqual(self.client.get(WEEKLY_OFF_URL, {'page_size': 50}).status_code, 200)
            return len(queries)
        self.assertEqual(count(1), count(8))

    def test_attendance_detail_carries_the_link_or_null(self):
        today = datetime.date.today()
        for user, expected in ((self.pictured, 'rp003.png'), (self.plain, None)):
            record = AttendanceRecord.objects.create(employee=user, date=today)
            response = self.client.get(f'/api/attendance/records/{record.pk}/', {'date': today.isoformat()})
            self.assertEqual(response.status_code, 200, response.content)
            link = response.json()['data']['profile_photo_url']
            if expected:
                self.assertIn(expected, link)
            else:
                self.assertIsNone(link)
