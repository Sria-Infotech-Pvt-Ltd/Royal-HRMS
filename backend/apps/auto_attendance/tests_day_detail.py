"""The one-day view: first in, last out, every period inside and outside, times in and out. Synthetic people only."""
from rest_framework.test import APIClient

from apps.accounts.factories import make_user
from apps.accounts.models import User
from apps.auto_attendance.services import aggregation, day_detail
from apps.auto_attendance.tests_aggregation import DayFixture
from apps.auto_attendance.tests_device_flow import BASE
from apps.auto_attendance.tests_support import CONFIGURED


@CONFIGURED
class DayDetailServiceTests(DayFixture):
    def test_worked_example_gives_times_counts_and_periods(self):
        self.build_example()
        detail = day_detail.build(self.user, self.day)
        self.assertTrue(detail['hasData'])
        self.assertEqual((detail['timesIn'], detail['timesOut']), (3, 3))
        self.assertEqual(detail['firstInAt'], self.at(8, 50))
        self.assertEqual(detail['lastOutAt'], self.at(18, 0))
        self.assertEqual([p['kind'] for p in detail['periods']], ['INSIDE', 'OUTSIDE', 'INSIDE', 'OUTSIDE', 'INSIDE'])
        self.assertEqual([p['startAt'] for p in detail['periods']], [self.at(8, 50), self.at(11, 0), self.at(11, 15), self.at(13, 0), self.at(14, 0)])
        self.assertEqual(detail['periods'][1]['seconds'], 15 * 60)
        self.assertEqual(detail['totals']['outsideSeconds'], 4500)
        self.assertIn('official', detail['officialAttendanceNotice'].lower())

    def test_it_agrees_with_the_stored_summary(self):
        self.build_example()
        aggregation.drain()
        from apps.auto_attendance.models import AutoDailySummary

        summary = AutoDailySummary.objects.get()
        detail = day_detail.build(self.user, self.day)
        self.assertEqual(detail['totals']['confirmedSeconds'], summary.confirmed_seconds)
        self.assertEqual(detail['totals']['outsideSeconds'], summary.outside_seconds)

    def test_a_day_with_no_events_has_no_data_and_is_not_an_absence(self):
        detail = day_detail.build(self.user, self.day)
        self.assertFalse(detail['hasData'])
        self.assertEqual((detail['timesIn'], detail['timesOut'], detail['periods']), (0, 0, []))

    def test_no_coordinates_are_ever_returned(self):
        self.build_example()
        text = str(day_detail.build(self.user, self.day)).lower()
        for word in ('latitude', 'longitude', 'accuracy'):
            self.assertNotIn(word, text)


@CONFIGURED
class DayDetailApiTests(DayFixture):
    def setUp(self):
        super().setUp()
        self.build_example()
        self.admin = make_user('boss@example.com')
        User.objects.filter(pk=self.admin.pk).update(is_superuser=True)
        self.admin.refresh_from_db()
        self.other = make_user('other@example.com')
        self.own, self.root, self.stranger = APIClient(), APIClient(), APIClient()
        self.own.force_authenticate(self.user)
        self.root.force_authenticate(self.admin)
        self.stranger.force_authenticate(self.other)

    def test_employee_sees_their_own_day(self):
        response = self.own.get(BASE + f'day/?date={self.day.isoformat()}')
        self.assertEqual(response.status_code, 200)
        data = response.json()['data']
        self.assertEqual((data['timesIn'], data['timesOut']), (3, 3))

    def test_another_employee_gets_only_their_own_empty_day(self):
        data = self.stranger.get(BASE + f'day/?date={self.day.isoformat()}').json()['data']
        self.assertFalse(data['hasData'])

    def test_a_bad_date_is_refused(self):
        self.assertEqual(self.own.get(BASE + 'day/?date=21-12-2026').status_code, 400)
        self.assertEqual(self.own.get(BASE + 'day/').status_code, 400)

    def test_admin_sees_any_employee_day_and_ordinary_staff_cannot(self):
        path = BASE + f'admin/employees/{self.user.pk}/day/?date={self.day.isoformat()}'
        self.assertEqual(self.root.get(path).json()['data']['timesOut'], 3)
        self.assertEqual(self.stranger.get(path).status_code, 404)
        self.assertEqual(self.own.get(path).status_code, 404)  # the employee uses day/, not the admin path

    def test_unauthenticated_is_refused(self):
        self.assertIn(APIClient().get(BASE + f'day/?date={self.day.isoformat()}').status_code, (401, 403))
