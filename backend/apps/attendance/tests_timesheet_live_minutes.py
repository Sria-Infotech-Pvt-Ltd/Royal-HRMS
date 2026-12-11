import datetime
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase

from apps.attendance.services_timesheet_week import worked_minutes

DAY = datetime.date(2026, 12, 11)


def record(total=0, first=None, last=None):
    return SimpleNamespace(total_working_minutes=total, first_punch_in=first, last_punch_out=last)


class WorkedMinutesTests(SimpleTestCase):
    def _at(self, hour, minute):
        return mock.patch('django.utils.timezone.localtime', return_value=datetime.datetime(2026, 12, 11, hour, minute))

    def test_still_clocked_in_today_shows_time_since_punch_in(self):
        with self._at(9, 53):
            self.assertEqual(worked_minutes(record(first=datetime.time(7, 53)), DAY, DAY), 120)

    def test_the_company_break_comes_off_the_running_figure(self):
        with self._at(9, 53):
            self.assertEqual(worked_minutes(record(first=datetime.time(7, 53)), DAY, DAY, lunch=60), 60)

    def test_final_total_wins_once_recorded(self):
        with self._at(18, 0):
            self.assertEqual(worked_minutes(record(total=480, first=datetime.time(9, 0)), DAY, DAY), 480)

    def test_punched_out_or_other_day_or_no_record_is_not_estimated(self):
        with self._at(18, 0):
            self.assertEqual(worked_minutes(record(first=datetime.time(9, 0), last=datetime.time(10, 0)), DAY, DAY), 0)
            self.assertEqual(worked_minutes(record(first=datetime.time(9, 0)), DAY - datetime.timedelta(days=1), DAY), 0)
            self.assertEqual(worked_minutes(None, DAY, DAY), 0)
