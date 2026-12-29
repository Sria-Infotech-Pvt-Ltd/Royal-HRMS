"""Smart Geo Attendance History: day, month and events. Synthetic people only; the real engine runs on real stored events."""
import uuid
from datetime import date, datetime, timedelta
from unittest import mock
from zoneinfo import ZoneInfo

from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.factories import make_user
from apps.accounts.models import User
from apps.attendance.models import AttendancePunch
from apps.auto_attendance.models import AutoAttendanceEvent, AutoDailyAuthorization, AutoRejectedEvent, EmployeeAutoEligibility
from apps.auto_attendance.services import aggregation
from apps.auto_attendance.services.aggregation_work import mark_dirty
from apps.auto_attendance.tests_aggregation import DayFixture
from apps.auto_attendance.tests_device_flow import BASE
from apps.auto_attendance.tests_support import CONFIGURED, make_branch

IST = ZoneInfo('Asia/Kolkata')
FORBIDDEN_KEYS = {'latitude', 'longitude', 'accuracy', 'accuracymeters', 'fingerprint', 'signature', 'token', 'devicetoken', 'publickey',
                  'attestation', 'contenthash', 'content_hash', 'geofenceversion', 'deviceid', 'device', 'validationflags', 'flags'}


def all_keys(value):
    if isinstance(value, dict):
        for key, item in value.items():
            yield str(key).lower()
            yield from all_keys(item)
    elif isinstance(value, list):
        for item in value:
            yield from all_keys(item)


class HistoryBase(DayFixture):
    def setUp(self):
        super().setUp()
        EmployeeAutoEligibility.objects.filter(employee=self.user).update(effective_from=timezone.now() - timedelta(days=400))
        self.day = timezone.localdate() - timedelta(days=3)
        self.own = APIClient()
        self.own.force_authenticate(self.user)

    def at_day(self, day, hour, minute=0):
        return datetime.combine(day, datetime.min.time().replace(hour=hour, minute=minute), tzinfo=IST)

    def put(self, kind, hour, minute=0, *, day=None, status='ACCEPTED', moment=None):
        moment = moment or self.at_day(day or self.day, hour, minute)
        return AutoAttendanceEvent.objects.create(
            id=uuid.uuid4(), employee=self.user, device=self.device, branch=self.branch, geofence_version=self.version,
            registration_generation=1, event_type=kind, source='GEOFENCE_TRANSITION', classification='BOUNDARY_TRANSITION',
            detected_at=moment, received_at=moment + timedelta(minutes=1), working_date=moment.astimezone(IST).date(),
            validation_status=status, validation_flags=[], location_check='NOT_AVAILABLE', content_hash='h' * 64,
            latitude=17.4, longitude=78.4, accuracy_meters=12.0,
        )

    def verify(self, hour=9, minute=0, day=None):
        day = day or self.day
        AutoDailyAuthorization.objects.create(
            employee=self.user, working_date=day, device=self.device, device_auth_version=1, authorization_epoch=1, branch=self.branch,
            geofence_version=self.version, verified_at=self.at_day(day, hour, minute), face_verified=True, identity_assurance='FACE_VERIFIED')
        mark_dirty(self.user.pk, day)

    def sequence(self, items, *, day=None):
        for kind, hour, minute in items:
            self.put(kind, hour, minute, day=day)

    def get_day(self, day=None, client=None):
        response = (client or self.own).get(BASE + f'history/day/?date={(day or self.day).isoformat()}')
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()['data']

    def worked_example(self, day=None):
        self.sequence([('CHECK_IN', 9, 0), ('CHECK_OUT', 13, 0), ('CHECK_IN', 13, 45), ('CHECK_OUT', 15, 30), ('CHECK_IN', 15, 45), ('CHECK_OUT', 18, 0)], day=day)
        self.verify(8, 55, day=day)


@CONFIGURED
class HistoryDayTests(HistoryBase):
    def test_single_arrival_and_departure(self):
        self.sequence([('CHECK_IN', 9, 0), ('CHECK_OUT', 17, 30)])
        self.verify(8, 55)
        data = self.get_day()
        summary = data['summary']
        self.assertEqual((summary['totalDurationMinutes'], summary['totalBreakMinutes'], summary['netWorkingMinutes'], summary['breakCount']), (510, 0, 510, 0))
        self.assertEqual((summary['status'], summary['verificationStatus'], data['isProvisional']), ('COMPLETED', 'VERIFIED', False))
        self.assertEqual(summary['firstCheckIn'], f'{self.day}T09:00:00+05:30')
        self.assertEqual(summary['lastCheckOut'], f'{self.day}T17:30:00+05:30')
        self.assertEqual(data['timezone'], 'Asia/Kolkata')
        self.assertEqual(data['branch'], {'id': str(self.branch.pk), 'name': self.branch.branch_name})
        self.assertEqual(data['breaks'], [])

    def test_one_break(self):
        self.sequence([('CHECK_IN', 9, 0), ('CHECK_OUT', 13, 0), ('CHECK_IN', 13, 30), ('CHECK_OUT', 17, 0)])
        self.verify(8, 55)
        data = self.get_day()
        self.assertEqual([(b['breakNumber'], b['durationMinutes'], b['status']) for b in data['breaks']], [(1, 30, 'COMPLETED')])
        self.assertEqual((data['summary']['totalDurationMinutes'], data['summary']['netWorkingMinutes']), (480, 480))  # the 30 minute break is inside the day, not deducted

    def test_an_eight_hour_day_includes_its_breaks(self):
        """9:00 to 17:00 with a 1 hour lunch outside is an 8 hour day, not 7: the break is part of the 8 hours."""
        self.sequence([('CHECK_IN', 9, 0), ('CHECK_OUT', 12, 30), ('CHECK_IN', 13, 30), ('CHECK_OUT', 17, 0)])
        self.verify(8, 55)
        summary = self.get_day()['summary']
        self.assertEqual((summary['netWorkingMinutes'], summary['totalBreakMinutes'], summary['presenceMinutes']), (480, 60, 420))
        self.assertTrue(summary['breaksIncludedInNet'])
        self.assertEqual(summary['netWorkingMinutes'], summary['totalDurationMinutes'])

    def test_the_owners_worked_example_with_multiple_breaks(self):
        self.worked_example()
        data = self.get_day()
        summary = data['summary']
        self.assertEqual(summary['firstCheckIn'], f'{self.day}T09:00:00+05:30')
        self.assertEqual(summary['lastCheckOut'], f'{self.day}T18:00:00+05:30')
        self.assertEqual((summary['totalDurationMinutes'], summary['totalBreakMinutes'], summary['netWorkingMinutes'], summary['breakCount']), (540, 60, 540, 2))   # breaks are INCLUDED in net
        self.assertEqual((summary['totalDurationSeconds'], summary['netWorkingSeconds']), (32400, 32400))
        self.assertEqual((summary['presenceMinutes'], summary['presenceSeconds'], summary['breaksIncludedInNet']), (480, 28800, True))
        self.assertEqual((summary['arrivalCount'], summary['departureCount']), (3, 3))
        self.assertEqual([(b['durationMinutes'], b['breakStart'][11:16], b['breakEnd'][11:16]) for b in data['breaks']], [(45, '13:00', '13:45'), (15, '15:30', '15:45')])
        self.assertEqual(summary['status'], 'COMPLETED')
        self.assertEqual(sum(b['durationMinutes'] for b in data['breaks']), summary['totalBreakMinutes'])

    def test_an_ongoing_break_is_provisional_and_not_deducted_twice(self):
        today = timezone.localdate()
        now = self.at_day(today, 15, 0)
        self.day = today
        self.sequence([('CHECK_IN', 9, 0), ('CHECK_OUT', 13, 0)])
        self.verify(8, 55)
        with mock.patch('django.utils.timezone.now', return_value=now):
            data = self.get_day(today)
        summary = data['summary']
        self.assertEqual((summary['status'], data['isProvisional'], summary['currentState']), ('ON_BREAK', True, 'OUTSIDE'))
        self.assertEqual((data['breaks'][0]['status'], data['breaks'][0]['breakEnd'], data['breaks'][0]['durationMinutes']), ('ONGOING', None, 120))
        self.assertEqual((summary['breakCount'], summary['totalBreakMinutes'], summary['netWorkingMinutes']), (0, 0, 240))  # the open break is listed, not summed
        self.assertEqual(summary['lastCheckOut'], f'{today}T13:00:00+05:30')

    def test_missing_arrival_is_incomplete_with_no_invented_hours(self):
        self.sequence([('CHECK_OUT', 17, 0)])
        self.verify(8, 55)
        data = self.get_day()
        summary = data['summary']
        self.assertEqual((summary['status'], summary['netWorkingMinutes'], summary['totalDurationMinutes'], summary['firstCheckIn']), ('INCOMPLETE', 0, 0, None))
        self.assertIn('MISSING_CHECK_IN', summary['issues'])
        self.assertTrue(data['hasData'])

    def test_missing_departure_still_inside_has_no_departure_and_is_provisional(self):
        today = timezone.localdate()
        self.day = today
        self.sequence([('CHECK_IN', 9, 0), ('CHECK_OUT', 12, 0), ('CHECK_IN', 13, 0)])
        self.verify(8, 55)
        with mock.patch('django.utils.timezone.now', return_value=self.at_day(today, 15, 0)):
            data = self.get_day(today)
        summary = data['summary']
        self.assertEqual((summary['status'], data['isProvisional'], summary['lastCheckOut']), ('IN_PROGRESS', True, None))
        self.assertEqual((summary['totalDurationMinutes'], summary['totalBreakMinutes'], summary['netWorkingMinutes'], summary['breakCount']), (360, 60, 360, 1))

    def test_a_finished_day_that_ends_inside_is_incomplete_and_has_no_departure(self):
        self.sequence([('CHECK_IN', 9, 0), ('CHECK_OUT', 12, 0), ('CHECK_IN', 13, 0)])
        self.verify(8, 55)
        summary = self.get_day()['summary']
        self.assertEqual((summary['status'], summary['lastCheckOut'], summary['continuesToNextDay']), ('INCOMPLETE', None, True))

    def test_duplicate_events_at_one_instant_count_once(self):
        first = self.put('CHECK_IN', 9, 0)
        second = self.put('CHECK_IN', 9, 0)
        self.put('CHECK_OUT', 17, 0)
        self.verify(8, 55)
        data = self.get_day()
        self.assertEqual(data['summary']['netWorkingMinutes'], 480)
        self.assertIn('DUPLICATE_OR_REPEATED_EVENTS', data['summary']['issues'])
        self.assertEqual((data['summary']['arrivalCount'], data['summary']['departureCount']), (2, 1))  # the stored events, as listed
        counted = {e['id']: e['countsInCalculation'] for e in data['events']}
        self.assertEqual(sorted(counted[str(e.pk)] for e in (first, second)), [False, True])

    def test_rejected_events_never_count_and_a_day_of_only_rejections_is_rejected(self):
        self.sequence([('CHECK_IN', 9, 0), ('CHECK_OUT', 17, 0)])
        self.verify(8, 55)
        moment = self.at_day(self.day, 12, 0)
        AutoRejectedEvent.objects.create(employee=self.user, event_id=uuid.uuid4(), code='LOCATION_MISMATCH', detected_at_ms=int(moment.timestamp() * 1000), last_seen_at=timezone.now())
        data = self.get_day()
        self.assertEqual((data['summary']['netWorkingMinutes'], data['summary']['rejectedEventCount'], len(data['events'])), (480, 1, 2))
        other_day = self.day - timedelta(days=1)
        AutoRejectedEvent.objects.create(employee=self.user, event_id=uuid.uuid4(), code='LOCATION_MISMATCH',
                                         detected_at_ms=int(self.at_day(other_day, 10).timestamp() * 1000), last_seen_at=timezone.now())
        empty = self.get_day(other_day)
        self.assertEqual((empty['summary']['status'], empty['hasData'], empty['events']), ('REJECTED', False, []))

    def test_flagged_events_need_verification_and_accepted_is_never_assumed_verified(self):
        self.put('CHECK_IN', 9, 0)
        self.put('CHECK_OUT', 17, 0, status='FLAGGED')
        data = self.get_day()
        self.assertEqual(data['summary']['status'], 'PENDING_VERIFICATION')
        self.assertEqual(data['summary']['verificationStatus'], 'UNVERIFIED')
        self.assertEqual([(e['eventStatus'], e['verificationStatus']) for e in data['events']], [('ACCEPTED', 'UNVERIFIED'), ('FLAGGED', 'UNVERIFIED')])

    def test_events_arriving_out_of_order_give_the_same_day(self):
        for kind, hour, minute in [('CHECK_OUT', 18, 0), ('CHECK_IN', 13, 45), ('CHECK_IN', 9, 0), ('CHECK_OUT', 15, 30), ('CHECK_OUT', 13, 0), ('CHECK_IN', 15, 45)]:
            self.put(kind, hour, minute)
        self.verify(8, 55)
        data = self.get_day()
        self.assertEqual((data['summary']['totalDurationMinutes'], data['summary']['totalBreakMinutes'], data['summary']['netWorkingMinutes']), (540, 60, 540))
        self.assertEqual([e['eventTimestamp'][11:16] for e in data['events']], ['09:00', '13:00', '13:45', '15:30', '15:45', '18:00'])

    def test_overnight_stay_is_split_at_local_midnight(self):
        next_day = self.day + timedelta(days=1)
        self.put('CHECK_IN', 22, 0)
        self.put('CHECK_OUT', 6, 0, day=next_day)
        self.verify(21, 55)
        self.verify(0, 5, day=next_day)
        first, second = self.get_day()['summary'], self.get_day(next_day)['summary']
        self.assertEqual((first['firstCheckIn'][11:16], first['lastCheckOut'], first['continuesToNextDay'], first['totalDurationMinutes']), ('22:00', None, True, 120))
        self.assertEqual((second['firstCheckIn'], second['lastCheckOut'][11:16], second['carriedOverFromPreviousDay'], second['totalDurationMinutes']), (None, '06:00', True, 360))
        self.assertEqual(first['status'], 'INCOMPLETE')

    def test_an_event_just_after_local_midnight_belongs_to_that_local_date_not_the_utc_date(self):
        self.put('CHECK_IN', 0, 30)  # 00:30 IST = 19:00 UTC of the day before
        self.put('CHECK_OUT', 9, 30)
        self.verify(0, 10)
        data = self.get_day()
        self.assertEqual(data['summary']['firstCheckIn'], f'{self.day}T00:30:00+05:30')
        self.assertEqual(data['summary']['netWorkingMinutes'], 540)
        self.assertEqual([e['eventTimestamp'] for e in data['events']][0], f'{self.day}T00:30:00+05:30')
        self.assertFalse(self.get_day(self.day - timedelta(days=1))['hasData'])

    def test_empty_history(self):
        data = self.get_day()
        self.assertEqual((data['hasData'], data['isProvisional'], data['summary']['status'], data['breaks'], data['events']), (False, False, 'NO_RECORDED_EVENTS', [], []))
        self.assertEqual((data['summary']['arrivalCount'], data['summary']['departureCount']), (0, 0))
        self.assertIn('official', data['officialAttendanceNotice'].lower())

    def test_official_punches_are_never_touched(self):
        before = AttendancePunch.objects.count()
        self.worked_example()
        self.get_day()
        self.own.get(BASE + f'history/month/?year={self.day.year}&month={self.day.month}')
        self.assertEqual(AttendancePunch.objects.count(), before)


@CONFIGURED
class HistoryEventsAndSafetyTests(HistoryBase):
    def test_events_endpoint_is_chronological_and_sanitized(self):
        self.worked_example()
        response = self.own.get(BASE + f'history/events/?date={self.day.isoformat()}')
        data = response.json()['data']
        self.assertEqual([e['eventType'] for e in data['events']], ['CHECK_IN', 'CHECK_OUT'] * 3)
        first = data['events'][0]
        self.assertEqual(set(first), {'id', 'eventType', 'eventTimestamp', 'eventSource', 'eventStatus', 'verificationStatus', 'branch', 'receivedAt', 'countsInCalculation'})
        self.assertEqual((first['eventSource'], first['eventStatus'], first['verificationStatus'], first['countsInCalculation']), ('GEOFENCE_TRANSITION', 'ACCEPTED', 'VERIFIED', True))
        self.assertEqual(first['receivedAt'], f'{self.day}T09:01:00+05:30')

    def test_no_coordinates_or_device_data_anywhere(self):
        self.worked_example()
        aggregation.drain()
        for path in (f'history/day/?date={self.day}', f'history/events/?date={self.day}', f'history/month/?year={self.day.year}&month={self.day.month}'):
            body = self.own.get(BASE + path).json()
            self.assertFalse(FORBIDDEN_KEYS & set(all_keys(body)), path)
            text = str(body).lower()
            for word in ('17.4', 'latitude', 'fingerprint', 'hhhhhh'):
                self.assertNotIn(word, text)

    def test_unauthenticated_and_bad_dates(self):
        anonymous = APIClient()
        for path in ('history/day/?date=2026-01-01', 'history/month/?year=2026&month=1', 'history/events/?date=2026-01-01'):
            self.assertEqual(anonymous.get(BASE + path).status_code, 401)
        tomorrow = (timezone.localdate() + timedelta(days=1)).isoformat()
        for path in ('history/day/', 'history/day/?date=23-12-2026', 'history/day/?date=2026-02-30', f'history/day/?date={tomorrow}', 'history/day/?date=2001-01-01',
                     'history/events/?date=x', 'history/month/', 'history/month/?year=2026&month=13', 'history/month/?year=abc&month=1',
                     f'history/month/?year={timezone.localdate().year + 1}&month=1', 'history/month/?year=2001&month=1'):
            response = self.own.get(BASE + path)
            self.assertEqual(response.status_code, 400, path)
            self.assertEqual(response.json()['data']['code'], 'INVALID_DATE', path)

    def test_an_employee_only_ever_sees_their_own_day(self):
        self.worked_example()
        other = make_user('other@example.com')
        client = APIClient()
        client.force_authenticate(other)
        data = client.get(BASE + f'history/day/?date={self.day}').json()['data']
        self.assertEqual((data['hasData'], data['events']), (False, []))
        self.assertEqual(client.get(BASE + f'history/month/?year={self.day.year}&month={self.day.month}').json()['data']['days'], [])
        # the employee id is never a request parameter: an attempt to pass one changes nothing
        data = client.get(BASE + f'history/day/?date={self.day}&employeeId={self.user.pk}').json()['data']
        self.assertFalse(data['hasData'])


@CONFIGURED
class HistoryAdminTests(HistoryBase):
    def setUp(self):
        super().setUp()
        self.worked_example()
        self.root = APIClient()
        admin = make_user('boss@example.com')
        User.objects.filter(pk=admin.pk).update(is_superuser=True)
        admin.refresh_from_db()
        self.root.force_authenticate(admin)
        self.plain = APIClient()
        self.plain.force_authenticate(make_user('plain@example.com'))

    def manager(self, branch, email):
        user = make_user(email)
        User.objects.filter(pk=user.pk).update(branch_fk=branch)
        user.refresh_from_db()
        client = APIClient()
        client.force_authenticate(user)
        return client

    def path(self, kind='day'):
        query = f'date={self.day}' if kind == 'day' else f'year={self.day.year}&month={self.day.month}'
        return BASE + f'admin/employees/{self.user.pk}/history/{kind}/?{query}'

    def test_admin_in_scope_sees_the_same_numbers(self):
        aggregation.drain()
        own_day = self.get_day()
        admin_day = self.root.get(self.path()).json()['data']
        self.assertEqual(admin_day['summary'], own_day['summary'])
        self.assertEqual(len(self.root.get(self.path('month')).json()['data']['days']), 1)

    def test_branch_manager_in_scope_sees_and_out_of_scope_gets_404(self):
        aggregation.drain()
        patch = mock.patch('apps.auto_attendance.services.scope._has_perm', side_effect=lambda user, perm: perm == 'auto_attendance.manage')
        with patch:
            inside = self.manager(self.branch, 'inside@example.com')
            outside = self.manager(make_branch('GEO02'), 'outside@example.com')
            self.assertEqual(inside.get(self.path()).json()['data']['summary']['netWorkingMinutes'], 540)
            self.assertEqual(len(inside.get(self.path('month')).json()['data']['days']), 1)
            self.assertEqual(outside.get(self.path()).status_code, 404)
            self.assertEqual(outside.get(self.path('month')).status_code, 404)

    def test_plain_employee_and_the_employee_themselves_are_refused_on_the_admin_route(self):
        self.assertEqual(self.plain.get(self.path()).status_code, 404)
        self.assertEqual(self.own.get(self.path()).status_code, 404)
        self.assertEqual(self.own.get(self.path('month')).status_code, 404)
        self.assertEqual(APIClient().get(self.path()).status_code, 401)


@CONFIGURED
class HistoryMonthTests(HistoryBase):
    def setUp(self):
        super().setUp()
        first = (timezone.localdate().replace(day=1) - timedelta(days=1)).replace(day=1)  # the previous month: every day is over
        self.month_days = [first + timedelta(days=n) for n in (3, 4, 5, 8)]
        self.year, self.mon = first.year, first.month

    def month(self):
        response = self.own.get(BASE + f'history/month/?year={self.year}&month={self.mon}')
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()['data']

    def build(self, days):
        for day in days:
            self.worked_example(day=day)
        aggregation.drain()

    def test_month_equals_the_day_endpoint_and_totals_add_up(self):
        self.build(self.month_days[:3])
        data = self.month()
        self.assertEqual((data['year'], data['month'], data['timezone']), (self.year, self.mon, 'Asia/Kolkata'))
        self.assertEqual([d['date'] for d in data['days']], [d.isoformat() for d in self.month_days[:3]])
        for item in data['days']:
            summary = self.get_day(date.fromisoformat(item['date']))['summary']
            for key in ('firstCheckIn', 'lastCheckOut', 'totalDurationMinutes', 'totalBreakMinutes', 'netWorkingMinutes', 'breakCount', 'arrivalCount', 'departureCount', 'status', 'verificationStatus'):
                self.assertEqual(item[key], summary[key], key)
            self.assertEqual((item['netWorkingMinutes'], item['totalBreakMinutes'], item['breakCount'], item['isProvisional']), (540, 60, 2, False))
            self.assertEqual((item['arrivalCount'], item['departureCount']), (3, 3))
        self.assertEqual(data['totals'], {'daysWithData': 3, 'totalNetWorkingMinutes': 1620, 'totalBreakMinutes': 180,
                                          'totalNetWorkingSeconds': 97200, 'totalBreakSeconds': 10800})

    def test_empty_month(self):
        data = self.month()
        self.assertEqual((data['days'], data['totals']['daysWithData'], data['totals']['totalNetWorkingMinutes']), ([], 0, 0))

    def test_month_query_count_does_not_grow_with_the_number_of_days(self):
        self.build(self.month_days[:1])
        self.month()  # warm caches (settings, rules)
        with CaptureQueriesContext(connection) as small:
            self.month()
        self.build(self.month_days[1:])
        self.assertEqual(len(self.month()['days']), 4)
        with CaptureQueriesContext(connection) as large:
            self.month()
        self.assertEqual(len(small), len(large))
        self.assertLessEqual(len(large), 4)

    def test_an_unclean_day_is_recalculated_so_it_still_matches_the_day_endpoint(self):
        self.put('CHECK_IN', 9, 0, day=self.month_days[0])
        self.put('CHECK_IN', 9, 0, day=self.month_days[0])
        self.put('CHECK_OUT', 17, 0, day=self.month_days[0])
        self.verify(8, 55, day=self.month_days[0])
        aggregation.drain()
        item = self.month()['days'][0]
        self.assertEqual(item['netWorkingMinutes'], self.get_day(self.month_days[0])['summary']['netWorkingMinutes'])
        self.assertIn('DUPLICATE_OR_REPEATED_EVENTS', item['issues'])


@CONFIGURED
class ReviewReasonsTests(HistoryBase):
    """`reviewReasons` is the engine's own list, passed through. B3 tests record today's rule for NO_DAILY_VERIFICATION; they do not change it."""

    def reasons(self, day=None):
        aggregation.drain()
        return self.get_day(day)['summary']['reviewReasons']

    def test_clean_verified_day_has_an_empty_list(self):
        self.worked_example()
        self.assertEqual(self.reasons(), [])

    def test_empty_day_has_an_empty_list(self):
        self.assertEqual(self.get_day()['summary']['reviewReasons'], [])

    def test_missing_daily_check_is_its_own_flag_not_a_review_reason_and_the_day_still_completes(self):
        self.sequence([('CHECK_IN', 9, 0), ('CHECK_OUT', 17, 0)])
        summary = self.get_day()['summary']
        self.assertTrue(summary['dailyVerificationMissing'])
        self.assertNotIn('NO_DAILY_VERIFICATION', self.reasons())
        self.assertFalse(summary['reviewRequired'])
        self.assertEqual(summary['status'], 'COMPLETED')
        self.assertEqual(summary['netWorkingMinutes'], 480)

    def test_verified_day_does_not_carry_the_flag(self):
        self.worked_example()
        self.assertFalse(self.get_day()['summary']['dailyVerificationMissing'])

    def test_a_real_problem_still_needs_verification_with_or_without_the_daily_check(self):
        self.put('CHECK_IN', 9, 0, status='FLAGGED')
        self.put('CHECK_OUT', 17, 0)
        summary = self.get_day()['summary']
        self.assertEqual(summary['status'], 'PENDING_VERIFICATION')
        self.assertTrue(summary['reviewRequired'])
        self.assertIn('FLAGGED_EVENTS', summary['reviewReasons'])
        self.assertTrue(summary['dailyVerificationMissing'])

    def test_two_arrivals_then_one_departure_does_not_claim_the_day_has_no_departure(self):
        """The 28 Dec production case: 09:17 in, 13:48 in, 17:12 out. The 09:17 arrival is not counted and has no departure; the day does end with one."""
        self.sequence([('CHECK_IN', 9, 17), ('CHECK_IN', 13, 48), ('CHECK_OUT', 17, 12)])
        summary = self.get_day()['summary']
        self.assertEqual(summary['netWorkingMinutes'], 204)          # 13:48 to 17:12 only
        self.assertEqual((summary['firstCheckIn'][11:16], summary['lastCheckOut'][11:16]), ('09:17', '17:12'))
        self.assertEqual((summary['arrivalCount'], summary['departureCount']), (2, 1))
        self.assertIn('ARRIVAL_WITHOUT_DEPARTURE', summary['issues'])
        self.assertNotIn('MISSING_CHECK_OUT', summary['issues'])
        self.assertIn('DUPLICATE_OR_REPEATED_EVENTS', summary['issues'])
        counted = {event['eventTimestamp'][11:16]: event['countsInCalculation'] for event in self.own.get(BASE + f'history/events/?date={self.day.isoformat()}').json()['data']['events']}
        self.assertEqual(counted, {'09:17': False, '13:48': True, '17:12': True})

    def test_a_day_whose_last_arrival_has_no_departure_still_says_so(self):
        self.sequence([('CHECK_IN', 9, 17), ('CHECK_IN', 13, 48)])
        issues = self.get_day()['summary']['issues']
        self.assertIn('MISSING_CHECK_OUT', issues)
        self.assertNotIn('ARRIVAL_WITHOUT_DEPARTURE', issues)

    def test_a_finished_day_with_a_missing_departure_is_incomplete_not_pending(self):
        self.sequence([('CHECK_IN', 9, 0)])
        self.assertEqual(self.get_day()['summary']['status'], 'INCOMPLETE')

    def test_multiple_reasons_are_all_listed(self):
        self.put('CHECK_IN', 9, 0)
        self.put('CHECK_IN', 9, 0, status='FLAGGED')
        self.put('CHECK_OUT', 17, 0)
        self.assertGreaterEqual(len(self.reasons()), 2)

    def test_an_official_web_punch_does_not_satisfy_the_smart_geo_daily_check(self):
        self.sequence([('CHECK_IN', 9, 0), ('CHECK_OUT', 17, 0)])
        AttendancePunch.objects.create(employee=self.user, punch_type='IN', punched_at=self.at_day(self.day, 8, 55), source='web', face_verified=True)
        self.assertTrue(self.get_day()['summary']['dailyVerificationMissing'])

    def test_a_day_still_in_progress_shows_in_progress_with_the_flag(self):
        today = timezone.localdate()
        self.put('CHECK_IN', 0, 5, day=today, moment=timezone.now() - timedelta(minutes=2))
        aggregation.drain()
        summary = self.get_day(today)['summary']
        self.assertEqual(summary['status'], 'IN_PROGRESS')
        self.assertTrue(summary['dailyVerificationMissing'])
        self.assertFalse(summary['reviewRequired'])

    def test_existing_summary_fields_are_unchanged(self):
        self.worked_example()
        summary = self.get_day()['summary']
        for key in ('status', 'netWorkingMinutes', 'arrivalCount', 'departureCount', 'issues'):
            self.assertIn(key, summary)

    def test_month_row_carries_the_same_list_as_the_day(self):
        self.sequence([('CHECK_IN', 9, 0), ('CHECK_OUT', 17, 0)])
        mark_dirty(self.user.pk, self.day)
        aggregation.drain()
        month = self.own.get(BASE + f'history/month/?year={self.day.year}&month={self.day.month}').json()['data']
        row = next(item for item in month['days'] if item['date'] == self.day.isoformat())
        self.assertEqual(row['reviewReasons'], self.get_day()['summary']['reviewReasons'])
        self.assertTrue(row['dailyVerificationMissing'])
        self.assertEqual(row['status'], 'COMPLETED')
