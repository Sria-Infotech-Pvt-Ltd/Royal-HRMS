"""Engine parity tests: time zones, the attendance-window rule for outside time and production fixtures.

Reference: calculation_tests/functions/test/daily_attendance_calc.test.ts (``ref: <name>``).
"""
from datetime import datetime, timezone as utc_timezone

from django.test import SimpleTestCase

from .engine_test_support import (
    AFTER_D1, AFTER_D2, D1, D2, TZ, at, calc, check_in as IN, check_out as OUT, copy_of, day, initial_presence, make_event,
)
from .local_time import day_bounds, is_valid_date, local_date_of

E0, E1, E2 = '2026-12-04', '2026-12-08', '2026-12-09'
HOUR_MS = 3_600_000


def utc_ms(*parts):
    return int(datetime(*parts, tzinfo=utc_timezone.utc).timestamp()) * 1000


def calc2(events, as_of, dates=(E1, E2)):
    return calc(events, as_of, dates=list(dates))


class TimeZoneTests(SimpleTestCase):
    def test_outside_spanning_midnight_counted_on_neither_date(self):
        """ref: 'an outside interval that spans midnight is counted on NEITHER local date (it lies outside both attendance windows)'"""
        result = calc([IN(D1, '20:00'), OUT(D1, '22:00'), IN(D2, '01:00'), OUT(D2, '03:00')], AFTER_D2, dates=[D1, D2])
        self.assertEqual(day(result, D1).confirmed_break_seconds, 0)
        self.assertEqual(day(result, D2).confirmed_break_seconds, 0)
        self.assertEqual(day(result, D1).confirmed_presence_seconds, 2 * 3600)
        self.assertEqual(day(result, D2).confirmed_presence_seconds, 2 * 3600)

    def test_local_midnight_boundaries(self):
        """ref: 'local midnight boundaries: an event at 00:00 belongs to the new date; one second earlier to the old'"""
        just_before, midnight = at(D1, '23:59', 59), at(D2, '00:00')
        result = calc([make_event('CHECK_IN', just_before), make_event('CHECK_OUT', midnight)], AFTER_D2, dates=[D1, D2])
        self.assertEqual(local_date_of(just_before, TZ), D1)
        self.assertEqual(local_date_of(midnight, TZ), D2)
        self.assertEqual(day(result, D1).confirmed_presence_seconds, 1)
        self.assertEqual(day(result, D2).confirmed_presence_seconds, 0)
        self.assertEqual((day(result, D1).check_in_count, day(result, D2).check_out_count), (1, 1))

    def test_utc_vs_local_dates(self):
        """ref: 'UTC and local dates differ: 19:00 UTC on the 10th is 00:30 local on the 11th'"""
        self.assertEqual(local_date_of(utc_ms(2026, 3, 10, 19, 0), TZ), D2)
        self.assertEqual(local_date_of(utc_ms(2026, 3, 10, 18, 29), TZ), D1)

    def test_month_year_leap_boundaries(self):
        """ref: 'month, year and leap-day boundaries'"""
        self.assertEqual([is_valid_date(v) for v in ('2028-02-29', '2027-02-29', '2026-13-01', '2026-00-10')], [True, False, False, False])
        for first, second in (('2026-01-31', '2026-02-01'), ('2025-12-31', '2026-01-01'), ('2028-02-28', '2028-02-29'), ('2028-02-29', '2028-03-01')):
            result = calc([IN(first, '22:00'), OUT(second, '01:00')], at(second, '12:00') + 86_400_000, dates=[first, second])
            self.assertEqual(day(result, first).confirmed_presence_seconds, 7_200, first)
            self.assertEqual(day(result, second).confirmed_presence_seconds, 3_600, second)
            self.assertEqual(day(result, first).day_length_seconds, 86_400)
        start, end = day_bounds('2028-02-29', TZ)
        self.assertEqual(end - start, 86_400_000)

    def test_dst_zone_day_lengths(self):
        """ref: 'a DST zone: the day lengths are 23 and 25 hours and durations never exceed them'"""
        ny = 'America/New_York'
        start, end = day_bounds('2026-03-08', ny)
        self.assertEqual((end - start) / HOUR_MS, 23)
        start2, end2 = day_bounds('2026-11-01', ny)
        self.assertEqual((end2 - start2) / HOUR_MS, 25)
        events = [make_event('CHECK_IN', day_bounds('2026-03-08', ny)[0]), make_event('CHECK_OUT', day_bounds('2026-03-09', ny)[0])]
        s = day(calc(events, day_bounds('2026-03-10', ny)[0], timezone=ny, dates=['2026-03-08']), '2026-03-08')
        self.assertEqual(s.day_length_seconds, 23 * 3600)
        self.assertEqual(s.confirmed_presence_seconds, 23 * 3600)

    def test_kolkata_midnight_gap_not_counted(self):
        """ref: 'Asia/Kolkata day boundary: 23:59:59 and 00:00 local fall on different dates; a gap across them is not counted'"""
        events = [make_event('CHECK_IN', at(E1, '23:00')), make_event('CHECK_OUT', at(E1, '23:59', 59)),
                  make_event('CHECK_IN', at(E2, '00:00')), make_event('CHECK_OUT', at(E2, '01:00'))]
        result = calc2(events, at(E2, '12:00'))
        self.assertEqual((day(result, E1).confirmed_break_seconds, day(result, E2).confirmed_break_seconds), (0, 0))
        self.assertEqual(day(result, E1).confirmed_presence_seconds, 3_599)
        self.assertEqual(day(result, E2).confirmed_presence_seconds, 3_600)


class OutsideWindowTests(SimpleTestCase):
    def test_fixture_8_dec_second_precision(self):
        """ref: '8 Dec production fixture (second precision): office 32 101 s, outside 2 939 s, nothing from the nights'"""
        events = [
            OUT(E0, '17:30'),
            IN(E1, '07:52', detected_at_ms=at(E1, '07:52', 11) + 600), OUT(E1, '12:50', detected_at_ms=at(E1, '12:50', 43)),
            IN(E1, '13:39', detected_at_ms=at(E1, '13:39', 42)), OUT(E1, '17:36', detected_at_ms=at(E1, '17:36', 12)),
            IN(E2, '07:57', detected_at_ms=at(E2, '07:57', 17)),
        ]
        result = calc2(events, at(E2, '08:22', 30))
        a = day(result, E1)
        self.assertEqual(a.confirmed_presence_seconds, 32_101)
        self.assertEqual(a.confirmed_break_seconds, 2_939)
        self.assertEqual(a.unconfirmed_outside_seconds, 0)
        self.assertIsNone(a.open_outside)
        self.assertTrue(a.day_closed)
        self.assertEqual(a.status, 'COMPLETED_OBSERVED')
        presence = [(i.start_ms, i.end_ms) for i in result.intervals if i.kind == 'PRESENCE']
        self.assertEqual(presence, [(at(E1, '07:52', 11) + 600, at(E1, '12:50', 43)), (at(E1, '13:39', 42), at(E1, '17:36', 12))])

    def test_fixture_8_dec_minute_aligned(self):
        """ref: '8 Dec production fixture (minute aligned): office 8h55m = 32 100 s, outside 49 min = 2 940 s'"""
        result = calc2([IN(E1, '07:52'), OUT(E1, '12:50'), IN(E1, '13:39'), OUT(E1, '17:36')], at(E2, '09:00'))
        self.assertEqual(day(result, E1).confirmed_presence_seconds, 4 * 3600 + 58 * 60 + 3 * 3600 + 57 * 60)
        self.assertEqual(day(result, E1).confirmed_presence_seconds, 32_100)
        self.assertEqual(day(result, E1).confirmed_break_seconds, 2_940)

    def test_fixture_9_dec(self):
        """ref: '9 Dec production fixture: first check-in 07:57:17 -> completed outside 0, open presence about 25 min, no open outside'"""
        events = [IN(E1, '07:52'), OUT(E1, '17:36'), IN(E2, '07:57', detected_at_ms=at(E2, '07:57', 17))]
        s = day(calc2(events, at(E2, '08:22', 30)), E2)
        self.assertEqual((s.confirmed_break_seconds, s.unconfirmed_outside_seconds, s.confirmed_presence_seconds), (0, 0, 0))
        self.assertEqual(s.open_presence.elapsed_seconds_in_date, 25 * 60 + 13)
        self.assertIsNone(s.open_outside)
        self.assertEqual(s.presence.state, 'INSIDE')
        self.assertEqual(s.status, 'PROVISIONAL')
        self.assertEqual(s.first_check_in_ms, at(E2, '07:57', 17))

    def test_previous_day_gap_counted_on_neither_date(self):
        """ref: 'previous-day check-out to today first check-in: the gap is counted on neither date'"""
        result = calc2([IN(E1, '09:00'), OUT(E1, '17:00'), IN(E2, '09:00'), OUT(E2, '12:00')], at('2026-12-10', '12:00'))
        self.assertEqual((day(result, E1).confirmed_break_seconds, day(result, E2).confirmed_break_seconds), (0, 0))
        self.assertEqual((day(result, E1).confirmed_presence_seconds, day(result, E2).confirmed_presence_seconds), (8 * 3600, 3 * 3600))

    def test_single_visit_zero_outside(self):
        """ref: 'a single completed visit has zero outside time'"""
        s = day(calc([IN(D1, '09:00'), OUT(D1, '17:00')], AFTER_D1))
        self.assertEqual((s.confirmed_presence_seconds, s.confirmed_break_seconds, s.unconfirmed_outside_seconds), (28_800, 0, 0))

    def test_multiple_visits_outside_is_sum_of_gaps(self):
        """ref: 'multiple visits: outside is the sum of the gaps between them only'"""
        s = day(calc([IN(D1, '08:00'), OUT(D1, '10:00'), IN(D1, '10:30'), OUT(D1, '12:00'), IN(D1, '13:15'), OUT(D1, '15:00')], AFTER_D1))
        self.assertEqual(s.confirmed_break_seconds, (30 + 75) * 60)
        self.assertEqual(s.confirmed_presence_seconds, (120 + 90 + 105) * 60)

    def test_first_check_in_late_nothing_before_counts(self):
        """ref: 'first check-in late in the day: nothing before it counts'"""
        s = day(calc([IN(D1, '15:30'), OUT(D1, '16:00'), IN(D1, '16:20'), OUT(D1, '17:00')], AFTER_D1))
        self.assertEqual(s.confirmed_break_seconds, 20 * 60)
        self.assertEqual(day(calc([IN(D1, '15:30')], at(D1, '15:31'))).confirmed_break_seconds, 0)

    def test_no_attendance_no_outside(self):
        """ref: 'no attendance at all: zero outside and not a touched date, even when a previous day ended outside'"""
        result = calc2([IN(E0, '09:00'), OUT(E0, '17:00')], at('2026-12-10', '12:00'))
        for date in (E1, E2):
            s = day(result, date)
            self.assertEqual((s.confirmed_break_seconds, s.unconfirmed_outside_seconds, s.confirmed_presence_seconds), (0, 0, 0))
            self.assertEqual(s.status, 'NO_RECORDED_EVENTS')
        self.assertEqual(day(result, E1).open_outside.since_ms, at(E0, '17:00'))
        self.assertEqual(day(calc([], AFTER_D1)).confirmed_break_seconds, 0)

    def test_ongoing_inside_session(self):
        """ref: 'ongoing inside session: elapsed time stays in openPresence, completed totals are untouched'"""
        s = day(calc([IN(D1, '09:00'), OUT(D1, '11:00'), IN(D1, '11:30')], at(D1, '14:00')))
        self.assertEqual((s.confirmed_presence_seconds, s.confirmed_break_seconds), (7_200, 1_800))
        self.assertEqual(s.open_presence.elapsed_seconds_in_date, 9_000)
        self.assertIsNone(s.open_outside)

    def test_ongoing_outside_is_not_a_break(self):
        """ref: 'ongoing outside after a check-out: reported as openOutside, never as a completed break'"""
        s = day(calc([IN(D1, '09:00'), OUT(D1, '12:00')], at(D1, '15:00')))
        self.assertEqual(s.confirmed_break_seconds, 0)
        self.assertEqual(s.open_outside.elapsed_seconds_in_date, 3 * 3600)
        self.assertEqual(s.presence.state, 'OUTSIDE')
        t = day(calc([IN(D1, '09:00'), OUT(D1, '10:00'), IN(D1, '10:30'), OUT(D1, '12:00')], at(D1, '15:00')))
        self.assertEqual(t.confirmed_break_seconds, 1_800)
        self.assertEqual(t.open_outside.elapsed_seconds_in_date, 3 * 3600)

    def test_final_checkout_then_hours_outside(self):
        """ref: 'final check-out followed by hours outside: not a completed break, on that day or the next'"""
        result = calc2([IN(E1, '09:00'), OUT(E1, '12:00'), IN(E1, '13:00'), OUT(E1, '15:00')], at(E2, '20:00'))
        self.assertEqual(day(result, E1).confirmed_break_seconds, 3_600)
        self.assertEqual(day(result, E2).confirmed_break_seconds, 0)
        self.assertEqual(day(result, E2).open_outside.since_ms, at(E1, '15:00'))

    def test_initial_presence_starts_window(self):
        """ref: 'initial observed presence starts the window; outside after it is between attendance'"""
        s = day(calc([initial_presence(D1, '09:00'), OUT(D1, '10:00'), IN(D1, '11:00'), OUT(D1, '12:00')], AFTER_D1))
        self.assertEqual(s.observed_presence_seconds, 3_600)
        self.assertEqual(s.confirmed_presence_seconds, 3_600)
        self.assertEqual(s.confirmed_break_seconds + s.unconfirmed_outside_seconds, 3_600)

    def test_missing_and_repeated_transitions(self):
        """ref: 'missing and repeated transitions keep their review behaviour and never create outside time before/after attendance'"""
        missing_out = day(calc([IN(D1, '09:00'), IN(D1, '13:00'), OUT(D1, '17:00')], AFTER_D1))
        self.assertEqual(missing_out.confirmed_break_seconds, 0)
        self.assertIn('REPEATED_TRANSITIONS', missing_out.review_reasons)
        stray = day(calc([OUT(D1, '08:00'), IN(D1, '09:00'), OUT(D1, '10:00')], AFTER_D1))
        self.assertEqual((stray.confirmed_break_seconds, stray.unmatched_check_out_count), (0, 1))

    def test_out_of_order_delivery(self):
        """ref: 'offline / delayed / out-of-order delivery gives an identical result for any input order'"""
        events = [IN(E1, '07:52'), OUT(E1, '12:50'), IN(E1, '13:39'), OUT(E1, '17:36'), IN(E2, '07:57')]
        base = calc2(events, at(E2, '08:22'))
        shuffled = calc2([events[3], events[0], events[4], events[2], events[1]], at(E2, '08:22'))
        self.assertEqual(shuffled.summaries, base.summaries)
        self.assertEqual(day(shuffled, E1).confirmed_break_seconds, 2_940)
        without_late = calc2([events[0], events[1], events[3]], at(E2, '08:22'))
        self.assertEqual(day(without_late, E1).confirmed_break_seconds, 0)

    def test_overnight_sessions(self):
        """ref: 'legitimate overnight session...' and 'night shift with a break inside one date...'"""
        result = calc2([IN(E1, '22:00'), OUT(E2, '06:00')], at('2026-12-10', '12:00'))
        self.assertEqual((day(result, E1).confirmed_presence_seconds, day(result, E2).confirmed_presence_seconds), (2 * 3600, 6 * 3600))
        self.assertTrue(day(result, E2).carried_over_presence)
        self.assertEqual((day(result, E1).confirmed_break_seconds, day(result, E2).confirmed_break_seconds), (0, 0))
        night = calc2([IN(E1, '22:00'), OUT(E2, '02:00'), IN(E2, '02:30'), OUT(E2, '06:00')], at('2026-12-10', '12:00'))
        self.assertEqual((day(night, E1).confirmed_break_seconds, day(night, E2).confirmed_break_seconds), (0, 1_800))
        self.assertEqual(day(night, E2).confirmed_presence_seconds, int(2 * 3600 + 3.5 * 3600))
        open_day = day(calc2([IN(E1, '22:00')], at(E2, '03:00')), E2)
        self.assertEqual(open_day.confirmed_break_seconds, 0)
        self.assertTrue(open_day.open_presence.carried_over)

    def test_idempotency(self):
        """ref: 'idempotency: duplicate events and repeated calculation do not change the result'"""
        events = [IN(E1, '09:00'), OUT(E1, '12:00'), IN(E1, '13:00'), OUT(E1, '17:00')]
        first = calc2(events, at(E2, '12:00'))
        second = calc2([*events, copy_of(events[1]), copy_of(events[2])], at(E2, '12:00'))
        self.assertEqual(day(second, E1).confirmed_break_seconds, 3_600)
        self.assertEqual(day(second, E1).confirmed_presence_seconds, day(first, E1).confirmed_presence_seconds)
        self.assertEqual(calc2(events, at(E2, '12:00')).summaries, first.summaries)
